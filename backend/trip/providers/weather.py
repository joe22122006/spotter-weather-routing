"""Hourly forecasts from Open-Meteo, many points per request.

Points are snapped to a 0.1 degree grid (about 7 miles), close to the
resolution of the forecast models, so nearby checkpoints share one lookup.
"""
from datetime import datetime, timezone

from django.conf import settings
from django.core.cache import cache

from .http import ProviderError, RateLimited, get_json

GRID_DEG = 0.1
# One HTTP request per plan. Open-Meteo takes up to 1000 locations per request;
# a new request starts only if the URL would get too long for its servers.
MAX_LOCATIONS = 1000
MAX_URL_CHARS = 6000
# Open-Meteo weighs a request by its number of locations, and Render's free servers
# share one outbound address and one 600-per-minute limit, so one plan stays small.
CHECKPOINT_BUDGET = 60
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
    fn = lambda lat, lon: grid_key(lat, lon, deg)  # noqa: E731
    fn.deg = deg
    return fn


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


class BrowserWeatherNeeded(RateLimited):
    """Open-Meteo refused this server; the browser can fetch these requests itself."""

    def __init__(self, requests):
        super().__init__("Open-Meteo rate limit reached for this server")
        self.requests = requests


def _params(keys, start_epoch, end_epoch):
    return {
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
    }


def _fetch_batch(keys, start_epoch, end_epoch):
    data = get_json(settings.WEATHER_URL, retries=2, params=_params(keys, start_epoch, end_epoch))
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


def _covers(series, start_epoch, end_epoch):
    return series.t0 <= start_epoch and series.t0 + (len(series.wind) - 1) * 3600 >= end_epoch


def parse_provided(entries, wanted):
    """{grid_key: Series} from forecasts the browser fetched, kept only for keys this plan needs.

    They serve this one plan and never go into the shared cache, since they come from the client.
    """
    out = {}
    if not isinstance(entries, list) or len(entries) > 2000:
        raise ProviderError("Weather sent by the browser was not usable")
    for e in entries:
        try:
            k = (round(float(e["key"][0]), 3), round(float(e["key"][1]), 3))
            if k in wanted and k not in out:
                h = e["data"]["hourly"]
                if not isinstance(h, dict) or len(h.get("time", [])) > 400:
                    raise ValueError
                s = _parse_one(e["data"])
                s.t0 = int(s.t0)
                out[k] = s
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            raise ProviderError("Weather sent by the browser was not usable") from exc
    return out


def fetch(keys, start_epoch, end_epoch, provided=None):
    """{grid_key: Series} for every unique key.

    Each grid point is cached on its own and reused by any later plan whose window
    it covers (another load, interval or route through the same area). All missing
    points go to Open-Meteo in one request (split only for URL length), one after
    another, each cached as soon as it lands.
    """
    keys = list(dict.fromkeys(keys))
    out, missing = {}, []
    for k in keys:
        if provided and k in provided:
            out[k] = provided[k]
            continue
        hit = cache.get(f"wx:{k[0]}:{k[1]}")
        if hit is not None and _covers(hit, start_epoch, end_epoch):
            out[k] = hit
        else:
            missing.append(k)
    if missing and end_epoch >= start_epoch:
        def one(batch):
            result = _fetch_batch(batch, start_epoch, end_epoch)
            for k, series in result.items():
                cache.set(f"wx:{k[0]}:{k[1]}", series, CACHE_SECONDS)
            return result

        todo = batches(missing)
        for i, batch in enumerate(todo):
            try:
                out.update(one(batch))
            except RateLimited as exc:
                raise BrowserWeatherNeeded([
                    {"url": settings.WEATHER_URL, "keys": [list(k) for k in b],
                     "params": _params(b, start_epoch, end_epoch)} for b in todo[i:]
                ]) from exc
    return out


def batches(keys, max_locations=MAX_LOCATIONS, max_chars=MAX_URL_CHARS):
    """Split keys into as few requests as Open-Meteo's location and URL limits allow."""
    out, cur, chars = [], [], 0
    for k in keys:
        n = len(f"{k[0]:.3f},{k[1]:.3f},")
        if cur and (len(cur) >= max_locations or chars + n > max_chars):
            out.append(cur)
            cur, chars = [], 0
        cur.append(k)
        chars += n
    if cur:
        out.append(cur)
    return out
