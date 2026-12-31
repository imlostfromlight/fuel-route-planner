"""Rebuild data/us_places.csv.gz from GeoNames. Only needed to refresh the data."""

import csv
import gzip
import io
import zipfile

from django.conf import settings
from django.core.management.base import BaseCommand

from planner.services.geocoding import STATE_CODES, normalise

# Townships are included because New England and Midwest addresses use their names.
TOWNSHIPS = {"ADM3", "ADM4"}
ABANDONED = {"PPLH", "PPLQ", "PPLW"}


class Command(BaseCommand):
    help = "Build the place-name file from https://download.geonames.org/export/dump/US.zip"

    def add_arguments(self, parser):
        parser.add_argument("us_zip")

    def handle(self, us_zip, **options):
        places, aliases = {}, []
        with zipfile.ZipFile(us_zip) as archive, archive.open("US.txt") as raw:
            for line in io.TextIOWrapper(raw, encoding="utf-8"):
                f = line.rstrip("\n").split("\t")
                name, alternates, feature, code, state = f[1], f[3], f[6], f[7], f[10]
                if state not in STATE_CODES or code in ABANDONED:
                    continue
                if feature != "P" and code not in TOWNSHIPS:
                    continue
                lat, lon, population = round(float(f[4]), 4), round(float(f[5]), 4), int(f[14] or 0)
                self._add(places, name, state, lat, lon, population)
                for alias in alternates.split(","):
                    if alias.isascii() and len(alias) > 3:
                        aliases.append((alias, name, state, lat, lon, population))

        # An alias never competes with a place that really has that name.
        real_keys = {(key, state) for key, state, *_ in places}
        for alias, name, *rest in aliases:
            if normalise(alias) and (normalise(alias), rest[0]) not in real_keys:
                self._add(places, name, *rest, key=normalise(alias))

        target = settings.BASE_DIR / "data" / "us_places.csv.gz"
        with gzip.open(target, "wt", encoding="utf-8", newline="") as out:
            writer = csv.writer(out)
            writer.writerow(["key", "name", "state", "latitude", "longitude", "population"])
            for (key, state, *_), (name, lat, lon, population) in sorted(places.items()):
                writer.writerow([key, name, state, lat, lon, population])
        self.stdout.write(self.style.SUCCESS(f"Wrote {len(places)} places to {target}"))

    @staticmethod
    def _add(places, name, state, lat, lon, population, key=None):
        """Keep one entry per name and ~7 mile cell: the most populated."""
        cell = (key or normalise(name), state, round(lat * 10), round(lon * 10))
        if cell[0] and (cell not in places or places[cell][3] < population):
            places[cell] = (name, lat, lon, population)
