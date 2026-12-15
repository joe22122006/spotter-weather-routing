"""Hourly forecasts from Open-Meteo, many points per request.

Points are snapped to a 0.1 degree grid (about 7 miles), close to the
resolution of the forecast models, so nearby checkpoints share one lookup.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from django.conf import settings
from django.core.cache import cache

from .http import ProviderError, get_json

GRID_DEG = 0.1
BATCH = 100
# Open-Meteo's free tier counts every location as one call (600 per minute),
# so one plan asks for at most about this many locations.
CHECKPOINT_BUDGET = 250
HOURLY = "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall,temperature_2m"
CACHE_SECONDS = 30 * 60
MAX_FORECAST_HOURS = 16 * 24 - 2


def grid_key(lat, lon, deg=GRID_DEG):
    return round(round(lat / deg) * deg, 3), round(round(lon / deg) * deg, 3)


def key_fn_for(points, budget=CHECKPOINT_BUDGET):
    """Finest grid (0.1 deg and up) that keeps the unique locations within budget."""
    for deg in (0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5):
        if len({grid_key(lat, lon, deg) for lat, lon in points}) <= budget:
            break
    return lambda lat, lon: grid_key(lat, lon, deg)


def _iso_hour(epoch):
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:00")


class Series:
    """Hourly values for one grid point, starting at epoch t0."""

    def __init__(self, t0, wind, gust, rain, snow, temp):
        self.t0, self.wind, self.gust, self.rain, self.snow, self.temp = t0, wind, gust, rain, snow, temp

    def index(self, epoch):
        i = int(round((epoch - self.t0) / 3600))
        return i if 0 <= i < len(self.wind) else None

    def at(self, epoch):
        i = self.index(epoch)
        if i is None:
            return None
        return {
            "wind_mph": self.wind[i],
            "gust_mph": self.gust[i],
            "rain_in_hr": self.rain[i],
            "snow_in_hr": self.snow[i],
            "temp_f": self.temp[i],
        }


def _num(values, i):
    v = values[i] if values and i < len(values) else None
    return None if v is None else float(v)


def _parse_one(item):
    h = item["hourly"]
    times = h["time"]
    n = len(times)
    rain = [None if _num(h.get("rain"), i) is None and _num(h.get("showers"), i) is None
            else (_num(h.get("rain"), i) or 0.0) + (_num(h.get("showers"), i) or 0.0) for i in range(n)]
    return Series(
        t0=times[0] if n else 0,
        wind=[_num(h.get("wind_speed_10m"), i) for i in range(n)],
        gust=[_num(h.get("wind_gusts_10m"), i) for i in range(n)],
        rain=rain,
        snow=[_num(h.get("snowfall"), i) for i in range(n)],
        temp=[_num(h.get("temperature_2m"), i) for i in range(n)],
    )


def _fetch_batch(keys, start_epoch, end_epoch):
    data = get_json(settings.WEATHER_URL, {
        "latitude": ",".join(f"{k[0]:.3f}" for k in keys),
        "longitude": ",".join(f"{k[1]:.3f}" for k in keys),
        "hourly": HOURLY,
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "temperature_unit": "fahrenheit",
        "timezone": "GMT",
        "timeformat": "unixtime",
        "start_hour": _iso_hour(start_epoch),
        "end_hour": _iso_hour(end_epoch),
    })
    items = data if isinstance(data, list) else [data]
    if len(items) != len(keys):
        raise ProviderError("Weather service returned a different number of locations")
    return {k: _parse_one(item) for k, item in zip(keys, items)}


def window(departure_epoch, hours_needed, now_epoch):
    """Hour-aligned [start, end] epochs, clipped to the forecast range."""
    start = int(departure_epoch // 3600 * 3600)
    end = start + int(hours_needed) * 3600
    limit = int(now_epoch // 3600 * 3600) + MAX_FORECAST_HOURS * 3600
    return start, min(end, limit)


def fetch(keys, start_epoch, end_epoch):
    """{grid_key: Series} for every key. Cached per key and window."""
    keys = list(dict.fromkeys(keys))
    out, missing = {}, []
    for k in keys:
        hit = cache.get(f"wx:{k[0]}:{k[1]}:{start_epoch}:{end_epoch}")
        if hit is not None:
            out[k] = hit
        else:
            missing.append(k)
    if missing and end_epoch >= start_epoch:
        batches = [missing[i:i + BATCH] for i in range(0, len(missing), BATCH)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            for result in pool.map(lambda b: _fetch_batch(b, start_epoch, end_epoch), batches):
                for k, series in result.items():
                    cache.set(f"wx:{k[0]}:{k[1]}:{start_epoch}:{end_epoch}", series, CACHE_SECONDS)
                    out[k] = series
    return out
