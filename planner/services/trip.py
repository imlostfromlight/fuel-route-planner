"""Combines geocoding, routing and refuelling into one trip plan."""

from decimal import Decimal

import numpy as np
from django.conf import settings

from planner.exceptions import TripNotFeasible
from planner.services.geocoding import geocode
from planner.services.optimizer import plan_refuels
from planner.services.routing import get_route
from planner.services.stations import stations_along

MAX_MAP_POINTS = 3000


def plan_trip(start, finish, initial_range=None, min_saving=None):
    max_range, mpg = settings.VEHICLE_RANGE_MILES, settings.VEHICLE_MPG
    initial_range = max_range if initial_range is None else initial_range
    min_saving = settings.MIN_SAVING_PER_STOP if min_saving is None else min_saving

    origin, destination = geocode(start), geocode(finish)
    route = get_route(origin, destination)
    stations = stations_along(route)
    refuels = plan_refuels(
        [s.mile for s in stations],
        [s.price for s in stations],
        route.distance_miles,
        max_range,
        initial_range,
        min_saving * mpg,  # dollars -> price * miles
    )
    if refuels is None:
        raise TripNotFeasible(
            "No fuel station is within reach on part of this route "
            f"(starting range {initial_range:g} miles, full tank {max_range} miles)."
        )

    stops = [
        _describe_stop(number, stations[index], fuel_miles / mpg)
        for number, (index, fuel_miles) in enumerate(refuels, start=1)
    ]
    gallons_bought = sum(fuel_miles for _, fuel_miles in refuels) / mpg
    return {
        "start": _describe_location(origin),
        "finish": _describe_location(destination),
        "summary": {
            "distance_miles": round(route.distance_miles, 1),
            "duration_hours": round(route.duration_seconds / 3600, 1),
            "fuel_stops": len(stops),
            "total_fuel_cost": sum((s["cost"] for s in stops), Decimal("0.00")),
            "currency": "USD",
            "gallons_used": round(route.distance_miles / mpg, 2),
            "gallons_purchased": round(gallons_bought, 2),
        },
        "assumptions": {
            "max_range_miles": max_range,
            "miles_per_gallon": mpg,
            "initial_range_miles": initial_range,
            "min_saving_per_stop": min_saving,
        },
        "fuel_stops": stops,
        "route": _route_geojson(route),
    }


def _describe_location(location):
    return {
        "name": location.label,
        "latitude": location.latitude,
        "longitude": location.longitude,
    }


def _describe_stop(number, stop, gallons):
    station = stop.station
    return {
        "stop": number,
        "station_id": station.opis_id,
        "name": station.name,
        "address": station.address,
        "city": station.city,
        "state": station.state,
        "latitude": station.latitude,
        "longitude": station.longitude,
        "mile": round(stop.mile, 1),
        "miles_from_route": round(stop.detour, 1),
        "price_per_gallon": station.price,
        "gallons": round(gallons, 2),
        "cost": (Decimal(gallons) * station.price).quantize(Decimal("0.01")),
    }


def _route_geojson(route):
    """The route as a GeoJSON LineString, thinned so the response stays small."""
    step = route.distance_miles / MAX_MAP_POINTS
    buckets = (route.miles / step).astype(int) if step else np.zeros(len(route.miles), int)
    keep = np.unique(buckets, return_index=True)[1]
    points = [*route.points[keep], route.points[-1]]
    return {
        "type": "LineString",
        "coordinates": [[round(float(lon), 5), round(float(lat), 5)] for lat, lon in points],
    }
