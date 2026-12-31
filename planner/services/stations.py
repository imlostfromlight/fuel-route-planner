"""Find the fuel stations that lie along a route."""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from django.conf import settings

from planner.models import FuelStation
from planner.services.geo import EARTH_RADIUS_MILES, unit_vectors

SAMPLE_MILES = 1.0


@dataclass(frozen=True)
class RouteStation:
    station: FuelStation
    mile: float  # distance driven when the station is reached
    detour: float  # straight-line distance from the route
    price: float


@lru_cache(maxsize=1)
def _load_stations():
    """All stations plus their unit vectors, kept in memory for the process lifetime."""
    stations = list(FuelStation.objects.all())
    points = np.array([(s.latitude, s.longitude) for s in stations]).reshape(-1, 2)
    return stations, unit_vectors(points)


def nearest_station(latitude, longitude):
    """The station closest to a point, or None if no stations are loaded."""
    stations, vectors = _load_stations()
    if not stations:
        return None
    point = unit_vectors(np.array([(latitude, longitude)]))[0]
    return stations[int((vectors @ point).argmax())]


def stations_along(route):
    """Stations within the corridor, ordered by position along the route."""
    stations, vectors = _load_stations()
    if not stations:
        return []

    # Sample the route evenly: long straight segments have no points of their own.
    count = max(2, int(route.distance_miles / SAMPLE_MILES) + 1)
    miles = np.linspace(0, route.distance_miles, count)
    samples = unit_vectors(
        np.column_stack([np.interp(miles, route.miles, route.points[:, i]) for i in (0, 1)])
    )

    # The dot product of unit vectors is the cosine of the angle between them, so a
    # single matrix product compares every station with every sample.
    cosines = vectors @ samples.T
    nearest = cosines.argmax(axis=1)
    best = cosines[np.arange(len(stations)), nearest]
    distances = EARTH_RADIUS_MILES * np.arccos(np.clip(best, -1, 1))

    found = [
        RouteStation(
            stations[i], float(miles[nearest[i]]), float(distances[i]), float(stations[i].price)
        )
        for i in np.flatnonzero(distances <= settings.STATION_CORRIDOR_MILES)
    ]
    return sorted(found, key=lambda s: (s.mile, s.price))
