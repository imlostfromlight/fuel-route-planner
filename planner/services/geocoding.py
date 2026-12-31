"""Turn user input into coordinates, offline whenever possible."""

import re
import unicodedata
from dataclasses import dataclass

from django.conf import settings
from django.core.cache import cache

from planner.exceptions import LocationNotFound
from planner.models import Place
from planner.services.http import get_json

STATES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
    "colorado": "CO", "connecticut": "CT", "delaware": "DE", "district of columbia": "DC",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID", "illinois": "IL",
    "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA",
    "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI",
    "minnesota": "MN", "mississippi": "MS", "missouri": "MO", "montana": "MT",
    "nebraska": "NE", "nevada": "NV", "new hampshire": "NH", "new jersey": "NJ",
    "new mexico": "NM", "new york": "NY", "north carolina": "NC", "north dakota": "ND",
    "ohio": "OH", "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA",
    "rhode island": "RI", "south carolina": "SC", "south dakota": "SD", "tennessee": "TN",
    "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA",
    "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
}  # fmt: skip
STATE_CODES = frozenset(STATES.values())

_ABBREVIATIONS = {
    "st": "saint", "ste": "sainte", "mt": "mount", "ft": "fort",
    "n": "north", "s": "south", "e": "east", "w": "west",
}  # fmt: skip
_COORDINATES = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
_COUNTRY_SUFFIX = re.compile(r",?\s*\b(usa|us|u\.s\.a\.?|united states(?: of america)?)\s*$", re.I)
_REGION_CODE = re.compile(r",\s*([A-Za-z]{2})$")
_NEARBY_DEGREES = 0.25  # about 15 miles


@dataclass(frozen=True)
class Location:
    label: str
    latitude: float
    longitude: float


def normalise(name):
    """'St. Louis' -> 'saintlouis', 'Cañon City' -> 'canoncity'."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    words = re.sub(r"[^a-z0-9]+", " ", text.replace("'", "")).split()
    return "".join(_ABBREVIATIONS.get(word, word) for word in words)


def geocode(text):
    """Accepts 'lat,lon', 'City, ST', 'City, State', 'City', a ZIP code or an address."""
    if match := _COORDINATES.match(text):
        return _from_coordinates(float(match[1]), float(match[2]))
    # "Toronto, ON" can be refused without an external call.
    region = _REGION_CODE.search(text)
    if region and region[1].upper() not in STATE_CODES | {"US"}:
        raise LocationNotFound(f"'{text}' is not within the USA.")
    return _from_gazetteer(text) or _from_nominatim(text)


def _from_coordinates(latitude, longitude):
    nearby = Place.objects.filter(
        latitude__range=(latitude - _NEARBY_DEGREES, latitude + _NEARBY_DEGREES),
        longitude__range=(longitude - _NEARBY_DEGREES, longitude + _NEARBY_DEGREES),
    )
    nearest = min(
        nearby,
        key=lambda p: (p.latitude - latitude) ** 2 + (p.longitude - longitude) ** 2,
        default=None,
    )
    if nearest is None:
        raise LocationNotFound(f"'{latitude},{longitude}' is not within the USA.")
    return Location(f"near {nearest}", latitude, longitude)


def _split_state(text):
    """'Austin, Texas' / 'Austin TX' -> ('Austin', 'TX'); no state -> (text, None)."""
    if "," in text:
        city, _, state = (part.strip() for part in text.rpartition(","))
    else:
        city, _, state = text.rpartition(" ")
        if state.upper() not in STATE_CODES:
            return text, None
    code = STATES.get(state.lower(), state.upper())
    return (city, code) if city and code in STATE_CODES else (text, None)


def _from_gazetteer(text):
    city, state = _split_state(_COUNTRY_SUFFIX.sub("", text).strip())
    if "," in city:  # more than "City, ST", e.g. a street address
        return None
    matches = Place.objects.filter(key=normalise(city))
    if state:
        matches = matches.filter(state=state)
    place = matches.order_by("-population").first()
    return place and Location(str(place), place.latitude, place.longitude)


def _from_nominatim(text):
    cache_key = f"geocode:{normalise(text)}"
    location = cache.get(cache_key)
    if location is None:
        results = get_json(
            f"{settings.NOMINATIM_URL}/search",
            {"q": text, "format": "jsonv2", "addressdetails": 1, "limit": 1},
        )
        # Search the whole world, then check the country. A search limited to the US
        # answers "Toronto, Canada" with a street in Little Canada, Minnesota.
        hit = results[0] if isinstance(results, list) and results else {}
        if hit.get("address", {}).get("country_code") != "us":
            raise LocationNotFound(f"Could not find '{text}' in the USA.")
        location = Location(hit["display_name"], float(hit["lat"]), float(hit["lon"]))
        cache.set(cache_key, location)
    return location
