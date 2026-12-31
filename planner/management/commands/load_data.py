"""Load places and fuel prices into the database, giving every station coordinates."""

import csv
import gzip
from collections import defaultdict
from math import log10
from statistics import median

import zipcodes
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from planner.models import FuelStation, Place
from planner.services.geo import haversine_miles
from planner.services.geocoding import STATE_CODES, normalise

DATA_DIR = settings.BASE_DIR / "data"


class Command(BaseCommand):
    help = "Load places, ZIP codes and fuel prices (safe to re-run)"

    @transaction.atomic
    def handle(self, **options):
        with gzip.open(DATA_DIR / "us_places.csv.gz", "rt", encoding="utf-8") as f:
            places = [
                Place(
                    key=row["key"],
                    name=row["name"],
                    state=row["state"],
                    latitude=float(row["latitude"]),
                    longitude=float(row["longitude"]),
                    population=int(row["population"]),
                )
                for row in csv.DictReader(f)
            ]
        Place.objects.all().delete()
        Place.objects.bulk_create(places + zip_places(), batch_size=5000)

        with open(DATA_DIR / "fuel-prices.csv", encoding="utf-8-sig", newline="") as f:
            rows = [{k: v.strip() for k, v in row.items()} for row in csv.DictReader(f)]
        stations, unmatched = build_stations(rows, places)
        FuelStation.objects.all().delete()
        FuelStation.objects.bulk_create(stations, batch_size=1000)

        self.stdout.write(
            self.style.SUCCESS(f"Loaded {len(places)} places and {len(stations)} US stations.")
        )
        if unmatched:
            self.stdout.write(f"No coordinates found for: {', '.join(sorted(unmatched))}")


def zip_places():
    """ZIP codes as places whose key is the code, so geocoding finds them like a city."""
    return [
        Place(
            key=z["zip_code"],
            name=z["city"],
            state=z["state"],
            latitude=float(z["lat"]),
            longitude=float(z["long"]),
        )
        for z in zipcodes.list_all()
        # Military and some special codes have no position (0, 0).
        if z["state"] in STATE_CODES and float(z["lat"] or 0)
    ]


def build_stations(rows, places):
    """One station per OPIS ID, located by city. Returns (stations, unmatched cities)."""
    by_name = defaultdict(list)
    for place in places:
        by_name[place.key, place.state].append(place)

    rows = [row for row in rows if row["State"] in STATE_CODES]  # the file includes Canada
    candidates = {
        (row["City"], row["State"]): by_name[normalise(row["City"]), row["State"]] for row in rows
    }
    rack_centres = _rack_centres(rows, candidates)

    rows_by_id = defaultdict(list)
    for row in rows:
        rows_by_id[row["OPIS Truckstop ID"]].append(row)

    stations, unmatched = [], set()
    for opis_id, group in rows_by_id.items():
        row = group[0]
        options = candidates[row["City"], row["State"]]
        if not options:
            unmatched.add(f"{row['City']}, {row['State']}")
            continue
        place = _choose_place(options, rack_centres.get(row["Rack ID"]))
        stations.append(
            FuelStation(
                opis_id=int(opis_id),
                name=row["Truckstop Name"],
                address=row["Address"],
                city=row["City"],
                state=row["State"],
                # Some IDs are listed several times with different prices and nothing
                # says which is current, so use the middle one.
                price=round(median(float(r["Retail Price"]) for r in group), 4),
                latitude=place.latitude,
                longitude=place.longitude,
            )
        )
    return stations, unmatched


def _rack_centres(rows, candidates):
    """Median position of each rack (wholesale terminal), from unambiguous cities only."""
    points = defaultdict(list)
    for row in rows:
        options = candidates[row["City"], row["State"]]
        if len(options) == 1:
            points[row["Rack ID"]].append((options[0].latitude, options[0].longitude))
    return {rack: tuple(map(median, zip(*pts))) for rack, pts in points.items()}


def _choose_place(options, rack_centre):
    """Pick between same-named towns in a state: large and close to the rack wins.

    Stations are supplied from a nearby rack (median 30 miles). A tenfold difference in
    population is worth 20 miles.
    """

    def score(place):
        size = 20 * log10(place.population + 1)
        if rack_centre is None:
            return size
        return size - haversine_miles((place.latitude, place.longitude), rack_centre)

    return max(options, key=score)
