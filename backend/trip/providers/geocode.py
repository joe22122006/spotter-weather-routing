"""Place search with a primary provider and backups (all OpenStreetMap-based, no keys).

Order:
  1. Photon (komoot)   - suggestions and resolving
  2. Open-Meteo        - suggestions and resolving (city/town names)
  3. Nominatim (OSM)   - resolving a finished place name only; its usage policy
                         forbids type-ahead, allows at most 1 request/s and asks for caching.

A provider that fails is skipped for a short cool-down so typing doesn't wait on it
again and again. Successful answers are cached for a day.
"""
import hashlib
import logging
import re
import threading
import time

from django.conf import settings
from django.core.cache import cache

from .http import ProviderError, get_json

log = logging.getLogger(__name__)

LATLON = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
HIT_TTL = 24 * 3600
MISS_TTL = 10 * 60
COOLDOWN = 60

US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
    "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}


class GeocodeUnavailable(ProviderError):
    """Every geocoding provider failed or is cooling down."""


class PlaceNotFound(ProviderError):
    """Providers answered, but none knows the place."""


def _join(*parts):
    seen, out = set(), []
    for p in parts:
        if p and p not in seen:
            seen.add(p)
            out.append(p)
    return ", ".join(out)


# --- providers -------------------------------------------------------------

def _photon(query, limit):
    # Bias results toward the continental US (Spotter's market).
    data = get_json(settings.GEOCODE_URL,
                    {"q": query, "limit": limit, "lang": "en", "lat": 39.8, "lon": -98.6},
                    timeout=settings.GEOCODE_TIMEOUT)
    out = []
    for f in data.get("features", []):
        lon, lat = f["geometry"]["coordinates"][:2]
        p = f.get("properties", {})
        label = _join(p.get("name") or p.get("street"), p.get("city"), p.get("state"),
                      (p.get("countrycode") or "").upper())
        out.append({"label": label, "lat": lat, "lon": lon})
    return out


def _matches(row, qualifier):
    q = qualifier.strip().lower()
    if not q:
        return True
    state = US_STATES.get(q.upper()) if len(q) == 2 else None
    admin1 = (row.get("admin1") or "").lower()
    if state:
        return admin1 == state.lower() or (row.get("country_code") or "").lower() == q
    return any(v.lower().startswith(q) for v in (admin1, row.get("country") or "") if v)


def _open_meteo(query, limit):
    name, _, qualifier = query.partition(",")
    name = name.strip()
    if len(name) < 2:
        return []
    data = get_json(settings.GEOCODE_FALLBACK_URL,
                    {"name": name, "count": 20 if qualifier.strip() else limit,
                     "language": "en", "format": "json"},
                    timeout=settings.GEOCODE_TIMEOUT)
    rows = [r for r in data.get("results") or [] if _matches(r, qualifier)]
    return [{"label": _join(r.get("name"), r.get("admin1"), (r.get("country_code") or "").upper()),
             "lat": r["latitude"], "lon": r["longitude"]} for r in rows[:limit]]


_nominatim_lock = threading.Lock()
_nominatim_last = [0.0]


def _nominatim(query, limit):
    with _nominatim_lock:  # one call at a time, spaced out, per the OSM usage policy
        wait = _nominatim_last[0] + settings.NOMINATIM_MIN_INTERVAL - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            data = get_json(settings.NOMINATIM_URL,
                            {"q": query, "format": "jsonv2", "limit": limit, "accept-language": "en"},
                            timeout=settings.GEOCODE_TIMEOUT)
        finally:
            _nominatim_last[0] = time.monotonic()
    out = []
    for r in data if isinstance(data, list) else []:
        label = _join(*[p.strip() for p in (r.get("display_name") or "").split(",")[:3]])
        out.append({"label": label or query, "lat": float(r["lat"]), "lon": float(r["lon"])})
    return out


SUGGEST = (("photon", _photon), ("open-meteo", _open_meteo))
RESOLVE = SUGGEST + (("nominatim", _nominatim),)


# --- chain -----------------------------------------------------------------

def _run(chain, query, limit):
    """Try providers in order. Returns (results, answered); answered is False if all failed."""
    answered = False
    for name, fn in chain:
        if cache.get(f"geo:down:{name}"):
            continue
        try:
            results = fn(query, limit)
        except (ProviderError, KeyError, TypeError, ValueError) as exc:
            log.warning("geocoder %s failed for %r: %s", name, query, exc)
            cache.set(f"geo:down:{name}", True, COOLDOWN)
            continue
        answered = True
        if results:
            return results, True
    return [], answered


def _coords(query):
    m = LATLON.match(query)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return {"label": f"{lat:.5f}, {lon:.5f}", "lat": lat, "lon": lon}
    return None


def _norm(query):
    return hashlib.sha1(" ".join(query.lower().split()).encode()).hexdigest()


UNAVAILABLE = "Place search is unavailable right now. Try again in a minute."


def search(query, limit=5):
    """Suggestions while typing. Never uses Nominatim."""
    query = query.strip()
    point = _coords(query)
    if point:
        return [point]
    if len(query) < 2:
        return []
    key = f"geo:s:{limit}:{_norm(query)}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    results, answered = _run(SUGGEST, query, limit)
    if not answered:
        raise GeocodeUnavailable(UNAVAILABLE)
    cache.set(key, results, HIT_TTL if results else MISS_TTL)
    return results


def resolve(query):
    """One best match for a finished place name, using every provider if needed."""
    query = query.strip()
    point = _coords(query)
    if point:
        return point
    key = f"geo:r:{_norm(query)}"
    cached = cache.get(key)
    if cached is None:
        results, answered = _run(RESOLVE, query, 1)
        if not answered:
            raise GeocodeUnavailable(UNAVAILABLE)
        cached = results[0] if results else False
        cache.set(key, cached, HIT_TTL if results else MISS_TTL)
    if not cached:
        raise PlaceNotFound(f"Couldn't find '{query}'. Try a city and state, like 'Chicago, IL'.")
    return cached
