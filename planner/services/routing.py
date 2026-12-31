"""Driving route from OSRM: exactly one HTTP call per new start/finish pair."""

from dataclasses import dataclass

import numpy as np
from django.conf import settings
from django.core.cache import cache

from planner.exceptions import NoRouteFound, UpstreamError
from planner.services.geo import haversine_miles
from planner.services.http import get_json

METERS_PER_MILE = 1609.344


@dataclass(frozen=True)
class Route:
    points: np.ndarray  # shape (n, 2): latitude, longitude
    miles: np.ndarray  # shape (n,): distance driven at each point
    duration_seconds: float

    @property
    def distance_miles(self):
        return float(self.miles[-1])


def get_route(start, finish):
    coordinates = ";".join(f"{p.longitude:.5f},{p.latitude:.5f}" for p in (start, finish))
    cache_key = f"route:{coordinates}"
    route = cache.get(cache_key)
    if route is None:
        route = _fetch_route(coordinates)
        cache.set(cache_key, route)
    return route


def _fetch_route(coordinates):
    data = get_json(
        f"{settings.OSRM_URL}/route/v1/driving/{coordinates}",
        {"overview": "full", "geometries": "polyline"},
    )
    if data.get("code") in ("NoRoute", "NoSegment"):
        raise NoRouteFound("There is no driving route between these locations.")
    if data.get("code") != "Ok":
        raise UpstreamError("Routing service returned an unexpected response.")

    best = data["routes"][0]
    points = np.array(decode_polyline(best["geometry"]))
    steps = haversine_miles(points[:-1], points[1:])
    miles = np.concatenate([[0.0], np.cumsum(steps)])
    # Straight segments are slightly shorter than the road, so scale to OSRM's distance.
    distance = best["distance"] / METERS_PER_MILE
    if miles[-1] > 0:
        miles *= distance / miles[-1]
    return Route(points, miles, best["duration"])


def decode_polyline(encoded):
    """Decode Google's polyline format (precision 5) to [(lat, lon), ...]."""
    values = []
    value = shift = 0
    for char in encoded:
        chunk = ord(char) - 63
        value |= (chunk & 0x1F) << shift
        shift += 5
        if chunk < 0x20:  # last chunk of this number
            values.append(~(value >> 1) if value & 1 else value >> 1)
            value = shift = 0
    deltas = np.array(values).reshape(-1, 2)
    return np.cumsum(deltas, axis=0) / 1e5
