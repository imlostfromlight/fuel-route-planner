from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase

from planner.exceptions import UpstreamError
from planner.models import FuelStation, Place
from planner.services import stations
from planner.services.routing import decode_polyline

METERS_PER_MILE = 1609.344


def encode_polyline(points):
    out, previous = "", (0, 0)
    for point in points:
        scaled = tuple(round(v * 1e5) for v in point)
        for delta in (scaled[0] - previous[0], scaled[1] - previous[1]):
            value = ~(delta << 1) if delta < 0 else delta << 1
            while value >= 0x20:
                out += chr((0x20 | (value & 0x1F)) + 63)
                value >>= 5
            out += chr(value + 63)
        previous = scaled
    return out


def osrm_route(points, miles):
    return {
        "code": "Ok",
        "routes": [
            {
                "geometry": encode_polyline(points),
                "distance": miles * METERS_PER_MILE,
                "duration": 36000,
            }
        ],
    }


# A straight road along the 40th parallel, 1000 miles from west to east.
ROAD = osrm_route([(40, -100), (40, -90), (40, -80)], 1000)

US_ADDRESS = {
    "display_name": "Main St", "lat": "40", "lon": "-100", "address": {"country_code": "us"},
}  # fmt: skip


class RouteApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Place.objects.bulk_create(
            [
                Place(key="westville", name="Westville", state="NE", latitude=40, longitude=-100),
                Place(key="eastville", name="Eastville", state="OH", latitude=40, longitude=-80),
                Place(key="69001", name="Westville", state="NE", latitude=40, longitude=-100),
            ]
        )
        for opis_id, latitude, longitude, price in [
            (1, 40.0, -92.0, "3.0000"),  # mile 400
            (2, 40.0, -88.0, "4.0000"),  # mile 600
            (3, 41.0, -90.0, "1.0000"),  # cheap, but 69 miles off the road
        ]:
            FuelStation.objects.create(
                opis_id=opis_id, name=f"S{opis_id}", address="", city="X", state="IL",
                price=price, latitude=latitude, longitude=longitude,
            )  # fmt: skip

    def setUp(self):
        cache.clear()
        stations._load_stations.cache_clear()
        self.addCleanup(stations._load_stations.cache_clear)
        routing = patch("planner.services.routing.get_json", return_value=ROAD)
        nominatim = patch("planner.services.geocoding.get_json", return_value=[])
        self.routing, self.nominatim = routing.start(), nominatim.start()
        self.addCleanup(patch.stopall)

    def get(self, path="/api/route/", **params):
        return self.client.get(path, {"start": "Westville, NE", "finish": "Eastville, OH"} | params)

    def test_returns_stops_and_total_cost(self):
        response = self.get()
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual([s["station_id"] for s in data["fuel_stops"]], [1, 2])
        # 1000 miles = 100 gallons, 50 of them already in the tank.
        self.assertAlmostEqual(data["summary"]["gallons_purchased"], 50, places=1)
        # Fill up at mile 400 (40 gal x $3), top up at mile 600 (10 gal x $4).
        self.assertAlmostEqual(float(data["summary"]["cost_at_stops"]), 160, delta=1)
        # The starting 50 gallons count at the price nearest to the start, $3.
        self.assertAlmostEqual(float(data["starting_fuel"]["cost"]), 150, delta=1)
        self.assertAlmostEqual(float(data["summary"]["total_fuel_cost"]), 310, delta=1)
        self.assertEqual(data["route"]["type"], "LineString")
        self.assertEqual(data["route"]["coordinates"][0], [-100, 40])
        self.assertEqual(data["route"]["coordinates"][-1], [-80, 40])

    def test_one_external_call_then_none(self):
        self.get()
        self.get()
        self.get("/map/")
        self.assertEqual(self.routing.call_count, 1)
        self.assertEqual(self.nominatim.call_count, 0)

    def test_total_equals_sum_of_parts(self):
        data = self.get().json()
        parts = [data["starting_fuel"], *data["fuel_stops"]]
        total = sum(round(float(part["cost"]) * 100) for part in parts)
        self.assertEqual(total, round(float(data["summary"]["total_fuel_cost"]) * 100))

    def test_only_the_starting_fuel_used_is_charged(self):
        self.routing.return_value = osrm_route([(40, -100), (40, -96)], 200)
        data = self.get().json()
        self.assertEqual(data["fuel_stops"], [])
        self.assertEqual(float(data["summary"]["total_fuel_cost"]), 60)  # 20 gal x $3

    def test_different_options_are_not_served_from_the_same_cache_entry(self):
        full = self.get().json()
        half = self.get(initial_range=450).json()
        self.assertNotEqual(full["summary"], half["summary"])
        self.assertEqual(self.routing.call_count, 1)

    def test_zip_code_needs_no_external_geocoder(self):
        self.assertEqual(self.get(start="69001").json()["start"]["name"], "Westville, NE")
        self.assertEqual(self.nominatim.call_count, 0)

    def test_foreign_place_is_refused(self):
        self.nominatim.return_value = [
            {"display_name": "Toronto", "lat": "43.6", "lon": "-79.4",
             "address": {"country_code": "ca"}}
        ]  # fmt: skip
        self.assertEqual(self.get(start="Toronto, Canada").status_code, 400)

    def test_street_address_falls_back_to_nominatim(self):
        self.nominatim.return_value = [US_ADDRESS]
        response = self.get(start="1 Main Street, Westville, NE 12345")
        self.assertEqual(response.json()["start"]["name"], "Main St")
        self.assertEqual(self.nominatim.call_count, 1)

    def test_coordinates_are_accepted(self):
        self.assertEqual(self.get(start="40.0,-100.0").json()["start"]["name"], "near Westville, NE")

    def test_invalid_input(self):
        for params in (
            {"start": ""},
            {"start": "Nowhere, NE"},
            {"start": "Toronto, ON"},
            {"start": "51.5,-0.12"},  # London
            {"initial_range": 501},
            {"initial_range": "nan"},
        ):
            with self.subTest(params):
                self.assertEqual(self.get(**params).status_code, 400)
        self.assertEqual(self.routing.call_count, 0)

    def test_no_driving_route(self):
        self.routing.return_value = {"code": "NoRoute"}
        self.assertEqual(self.get().status_code, 422)

    def test_stations_out_of_reach(self):
        self.assertEqual(self.get(initial_range=100).status_code, 422)

    def test_routing_service_down(self):
        self.routing.side_effect = UpstreamError("down")
        self.assertEqual(self.get().status_code, 502)
        self.assertEqual(self.get("/map/").status_code, 502)

    def test_same_start_and_finish(self):
        self.routing.return_value = osrm_route([(40, -100), (40, -100)], 0)
        data = self.get(finish="Westville, NE").json()
        self.assertEqual(data["fuel_stops"], [])

    def test_map_escapes_user_input(self):
        self.nominatim.return_value = [US_ADDRESS | {"display_name": "</script><b>x</b>"}]
        response = self.get("/map/", start="1 Main Street, Westville, NE 12345")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "<b>x</b>")

    def test_home_page_makes_no_external_call(self):
        response = self.client.get("/")
        self.assertContains(response, 'name="start"')
        self.assertEqual(self.routing.call_count, 0)

    def test_page_shows_errors_and_keeps_the_input(self):
        response = self.get("/map/", start="Toronto, ON")
        self.assertContains(response, "is not within the USA", status_code=400)
        self.assertContains(response, 'value="Toronto, ON"', status_code=400)
        self.assertContains(self.get("/map/", finish=""), "finish: ", status_code=400)

    def test_decodes_reference_polyline(self):
        # The example from Google's format documentation.
        points = decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@").tolist()
        self.assertEqual(points, [[38.5, -120.2], [40.7, -120.95], [43.252, -126.453]])
