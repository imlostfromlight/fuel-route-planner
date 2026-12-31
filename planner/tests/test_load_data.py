from django.test import SimpleTestCase

from planner.management.commands.load_data import build_stations, zip_places
from planner.models import Place


def row(opis_id, city, state, price, rack="1"):
    return {
        "OPIS Truckstop ID": opis_id,
        "Truckstop Name": f"STOP {opis_id}",
        "Address": "I-1",
        "City": city,
        "State": state,
        "Rack ID": rack,
        "Retail Price": price,
    }


def place(key, state, latitude, longitude, population=0):
    return Place(
        key=key, name=key, state=state, latitude=latitude, longitude=longitude,
        population=population,
    )  # fmt: skip


class ZipPlacesTests(SimpleTestCase):
    def test_zip_codes_have_real_positions(self):
        places = {p.key: p for p in zip_places()}
        self.assertEqual(str(places["60601"]), "Chicago, IL")
        self.assertAlmostEqual(places["60601"].latitude, 41.89, delta=0.05)
        self.assertAlmostEqual(places["60601"].longitude, -87.62, delta=0.05)
        self.assertNotIn("09001", places)  # military


class BuildStationsTests(SimpleTestCase):
    def test_duplicate_ids_use_the_median_price(self):
        rows = [row("1", "Austin", "TX", p) for p in ("3.10", "3.50", "3.20")]
        stations, unmatched = build_stations(rows, [place("austin", "TX", 30.3, -97.7)])
        self.assertEqual([s.price for s in stations], [3.2])
        self.assertFalse(unmatched)

    def test_canada_is_ignored_and_unknown_cities_reported(self):
        rows = [row("1", "Toronto", "ON", "3"), row("2", "Atlantis", "TX", "3")]
        self.assertEqual(build_stations(rows, []), ([], {"Atlantis, TX"}))

    def test_same_named_town_near_the_rack_wins(self):
        rows = [row("1", "Lexington", "KY", "3"), row("2", "Morehead", "KY", "3")]
        places = [
            place("lexington", "KY", 38.05, -84.50, 300000),
            place("morehead", "KY", 38.18, -83.43, 7045),
            place("morehead", "KY", 37.27, -87.18, 7622),  # Morehead, Muhlenberg County
        ]
        stations, _ = build_stations(rows, places)
        self.assertEqual(stations[1].longitude, -83.43)
