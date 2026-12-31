# Fuel Route Planner

A Django API that plans a drive between two places in the USA and finds the most
cost-effective places to refuel, using the supplied fuel price list.

Django 6.1, Django REST Framework, NumPy, SQLite. Routing by [OSRM](https://project-osrm.org/)
(free, no API key).

## Run it

Needs Python 3.12 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py load_data       # about 15 seconds, once
python manage.py runserver
```

Then open http://127.0.0.1:8000/ for the website, or call the API below.

Tests: `python manage.py test`

## API

`GET /api/route/?start=New York, NY&finish=Los Angeles, CA`

| Parameter | Required | Meaning |
|---|---|---|
| `start`, `finish` | yes | `City, ST`, a street address, or `lat,lon` |
| `initial_range` | no | Miles of fuel in the tank at the start, 0-500 (default 500) |
| `min_saving` | no | Dollars a stop must save to be worth making (default 5; 0 gives the absolute minimum cost) |

```jsonc
{
  "map_url": "http://127.0.0.1:8000/map/?start=...",   // interactive map, open in a browser
  "start": {...}, "finish": {...},
  "summary": {
    "distance_miles": 2793.9, "duration_hours": 49.7, "fuel_stops": 7,
    "total_fuel_cost": 699.89, "currency": "USD",
    "gallons_used": 279.39, "gallons_purchased": 229.39
  },
  "assumptions": {...},
  "fuel_stops": [
    { "stop": 1, "name": "SHEETZ #639", "city": "Youngstown", "state": "OH", "mile": 390.1,
      "price_per_gallon": 3.059, "gallons": 5.62, "cost": 17.19, ... }
  ],
  "route": { "type": "LineString", "coordinates": [...] }   // GeoJSON
}
```

Errors: `400` invalid or non-US location, `422` no driving route or no station within reach,
`502` map service unavailable. `postman_collection.json` has ready-made requests.

## How it works

1. **Geocode offline.** City names are looked up in a local GeoNames table. Only street
   addresses go to an external geocoder (Nominatim).
2. **Route.** One OSRM call returns the full route. It is cached for 24 hours.
3. **Match stations.** One NumPy matrix product compares all 6,620 stations with a point on
   every mile of the route and keeps those within 10 miles.
4. **Optimise.** A greedy algorithm finds the minimum cost: at each station, buy just enough to
   reach the next one that is no more expensive, or fill up if none is in range. The tests check
   it against brute force. Stops that save less than `min_saving` are then dropped.

| Trip | External calls |
|---|---|
| City or coordinates | 1 |
| Street address | +1 for each address |
| Repeated trip, or opening its map | 0 |

## Decisions and assumptions

- **The tank is full at the start**, and `total_fuel_cost` is the money spent at stations on the
  way. A trip under 500 miles therefore costs $0 by default. Use `initial_range=0` to pay for all
  the fuel.
- **Fewer stops over cents.** The absolute minimum for New York to Los Angeles is $693.80 with
  17 stops. The default plan costs $699.89 with 7.
- **Stations are located by city**, because the price list has no coordinates. Expect an error of
  a few miles; the cost of leaving the route is not included.
- **Same-named towns in one state** are resolved by population and distance to the station's
  `Rack ID` group, which is regional.
- **Conflicting prices:** some station IDs are listed several times with different prices. The
  median is used.
- **Canadian stations are ignored.** Four US towns could not be located, so their stations are
  skipped.

OSRM's public server is for light use. Set `OSRM_URL` to use your own instance in production, and
replace the in-process cache with Redis. Restart the server after running `load_data` again.

## Data

- `data/fuel-prices.csv`: the supplied price list, unmodified.
- `data/us_places.csv.gz`: derived from [GeoNames](https://www.geonames.org/) (CC BY 4.0). Rebuild
  with `python manage.py build_gazetteer US.zip`.
- Map data © OpenStreetMap contributors.
