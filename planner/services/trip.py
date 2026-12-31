"""Combines geocoding, routing and refuelling into one trip plan."""

from decimal import Decimal
from hashlib import sha256

import numpy as np
from django.conf import settings
from django.core.cache import cache

from planner.exceptions import TripNotFeasible
from planner.services.geocoding import geocode
from planner.services.optimizer import plan_refuels
from planner.services.routing import get_route
from planner.services.stations import nearest_station, stations_along

MAX_MAP_POINTS = 3000


def plan_trip(start, finish, initial_range=None, min_saving=None):
    max_range, mpg = settings.VEHICLE_RANGE_MILES, settings.VEHICLE_MPG
    initial_range = max_range if initial_range is None else initial_range
    min_saving = settings.MIN_SAVING_PER_STOP if min_saving is None else min_saving

    query = "\n".join([start, finish, str(float(initial_range)), str(float(min_saving))])
    cache_key = f"plan:{sha256(query.encode()).hexdigest()}"
    plan = cache.get(cache_key)
    if plan is None:
        plan = _build_plan(start, finish, initial_range, min_saving, max_range, mpg)
        cache.set(cache_key, plan)
    return plan


def _build_plan(start, finish, initial_range, min_saving, max_range, mpg):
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
    cost_at_stops = sum((s["cost"] for s in stops), Decimal("0.00"))
    starting_fuel = _describe_starting_fuel(origin, route.distance_miles / mpg - gallons_bought)
    return {
        "start": _describe_location(origin),
        "finish": _describe_location(destination),
        "summary": {
            "distance_miles": round(route.distance_miles, 1),
            "duration_hours": round(route.duration_seconds / 3600, 1),
            "fuel_stops": len(stops),
            "total_fuel_cost": starting_fuel["cost"] + cost_at_stops,
            "cost_at_stops": cost_at_stops,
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
        "starting_fuel": starting_fuel,
        "fuel_stops": stops,
        "route": _route_geojson(route),
    }


def _describe_location(location):
    return {
        "name": location.label,
        "latitude": location.latitude,
        "longitude": location.longitude,
    }


def _describe_starting_fuel(origin, gallons):
    """The part of the initial tank used on this trip, at the price nearest to the start."""
    station = nearest_station(origin.latitude, origin.longitude)
    price = station.price if station else Decimal(0)
    gallons = max(gallons, 0.0)
    return {
        "gallons": round(gallons, 2),
        "price_per_gallon": price,
        "cost": _dollars(gallons, price),
    }


def _dollars(gallons, price):
    return (Decimal(gallons) * price).quantize(Decimal("0.01"))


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
        "cost": _dollars(gallons, station.price),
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
