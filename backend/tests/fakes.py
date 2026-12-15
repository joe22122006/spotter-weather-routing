"""Fake OSRM and Open-Meteo responses for tests."""
import json
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

METERS_PER_MILE = 1609.344


def line(a, b, n=200):
    return [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1)]


def osrm_route(coords, mph=60.0, summary="I 55"):
    from trip.geo import haversine_mi
    miles = [haversine_mi(*p, *q) for p, q in zip(coords, coords[1:])]
    return {
        "distance": sum(miles) * METERS_PER_MILE,
        "duration": sum(miles) / mph * 3600,
        "geometry": {"coordinates": [[lon, lat] for lat, lon in coords]},
        "legs": [{
            "summary": summary,
            "annotation": {
                "distance": [m * METERS_PER_MILE for m in miles],
                "duration": [m / mph * 3600 for m in miles],
            },
        }],
    }


def osrm_body(*routes):
    return json.dumps({"code": "Ok", "routes": list(routes)})


def calm(lat, lon, t):
    return dict(wind=5.0, gust=10.0, rain=0.0, snow=0.0, temp=40.0)


def open_meteo_callback(weather_fn=calm, calls=None):
    """responses callback answering any multi-location Open-Meteo request."""

    def cb(request):
        q = parse_qs(urlparse(request.url).query)
        lats = [float(x) for x in q["latitude"][0].split(",")]
        lons = [float(x) for x in q["longitude"][0].split(",")]
        fmt = "%Y-%m-%dT%H:%M"
        start = int(datetime.strptime(q["start_hour"][0], fmt).replace(tzinfo=timezone.utc).timestamp())
        end = int(datetime.strptime(q["end_hour"][0], fmt).replace(tzinfo=timezone.utc).timestamp())
        times = list(range(start, end + 1, 3600))
        if calls is not None:
            calls.append(len(lats))
        items = []
        for lat, lon in zip(lats, lons):
            rows = [weather_fn(lat, lon, t) for t in times]
            items.append({"latitude": lat, "longitude": lon, "hourly": {
                "time": times,
                "wind_speed_10m": [r["wind"] for r in rows],
                "wind_gusts_10m": [r["gust"] for r in rows],
                "rain": [r["rain"] for r in rows],
                "showers": [0.0 for _ in rows],
                "snowfall": [r["snow"] for r in rows],
                "temperature_2m": [r["temp"] for r in rows],
            }})
        body = items if len(items) > 1 else items[0]
        return 200, {}, json.dumps(body)

    return cb
