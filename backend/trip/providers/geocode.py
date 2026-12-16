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
                    {"q": _expand(query), "limit": 10, "lang": "en", "lat": 39.8, "lon": -98.6},
                    timeout=settings.GEOCODE_TIMEOUT)
    rows = []
    for f in data.get("features", []):
        lon, lat = f["geometry"]["coordinates"][:2]
        p = f.get("properties", {})
        cc = (p.get("countrycode") or "").upper()
        name = p.get("name") or p.get("street")
        rows.append({"label": _join(name, p.get("city"), p.get("state"), cc), "lat": lat, "lon": lon,
                     "_name": name, "_state": p.get("state"), "_country": p.get("country"), "_cc": cc})
    return _pick(rows, query, limit)


COUNTRY_ALIASES = {"us": "us", "usa": "us", "u.s.": "us", "u.s.a.": "us", "united states": "us",
                   "united states of america": "us"}


def _split(query):
    """'Houston, TX' -> ('Houston', ['tx']). Empty qualifiers (still typing) are dropped."""
    parts = [p.strip() for p in query.split(",")]
    return parts[0], [p.lower() for p in parts[1:] if p.strip()]


def _expand(query):
    """Spell out US state codes so text search engines understand them: 'Houston, TX' -> 'Houston, Texas'."""
    city, quals = _split(query)
    words = [US_STATES.get(q.upper(), q) if len(q) == 2 else q for q in quals]
    return ", ".join([city] + words) if words else city


def _fits(q, state, country, cc):
    """Does one qualifier ('tx', 'texas', 'us', 'canada') describe this state or country?"""
    state, country, cc = (state or "").lower(), (country or "").lower(), (cc or "").lower()
    if len(q) == 2 and q.upper() in US_STATES:
        if state == US_STATES[q.upper()].lower():
            return True
    if COUNTRY_ALIASES.get(q, q) == cc:
        return True
    return any(v and v.startswith(q) for v in (state, country))


def _pick(rows, query, limit):
    """Keep rows whose state/country fit every qualifier; exact city names first."""
    city, quals = _split(query)
    rows = [r for r in rows if all(_fits(q, r["_state"], r["_country"], r["_cc"]) for q in quals)]
    rows.sort(key=lambda r: (r["_name"] or "").lower() != city.lower())
    return [{"label": r["label"], "lat": r["lat"], "lon": r["lon"]} for r in rows[:limit]]


def _open_meteo(query, limit):
    name, _ = _split(query)
    if len(name) < 2:
        return []
    data = get_json(settings.GEOCODE_FALLBACK_URL,
                    {"name": name, "count": 20, "language": "en", "format": "json"},
                    timeout=settings.GEOCODE_TIMEOUT)
    rows = [{"label": _join(r.get("name"), r.get("admin1"), (r.get("country_code") or "").upper()),
             "lat": r["latitude"], "lon": r["longitude"], "_name": r.get("name"),
             "_state": r.get("admin1"), "_country": r.get("country"), "_cc": r.get("country_code")}
            for r in data.get("results") or []]
    return _pick(rows, query, limit)


_nominatim_lock = threading.Lock()
_nominatim_last = [0.0]


def _nominatim(query, limit):
    with _nominatim_lock:  # one call at a time, spaced out, per the OSM usage policy
        wait = _nominatim_last[0] + settings.NOMINATIM_MIN_INTERVAL - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            data = get_json(settings.NOMINATIM_URL,
                            {"q": _expand(query), "format": "jsonv2", "limit": 5, "addressdetails": 1,
                             "accept-language": "en"},
                            timeout=settings.GEOCODE_TIMEOUT)
        finally:
            _nominatim_last[0] = time.monotonic()
    rows = []
    for r in data if isinstance(data, list) else []:
        a = r.get("address") or {}
        name = a.get("city") or a.get("town") or a.get("village") or a.get("hamlet") or r.get("name")
        cc = (a.get("country_code") or "").upper()
        rows.append({"label": _join(name, a.get("state"), cc) or query, "lat": float(r["lat"]),
                     "lon": float(r["lon"]), "_name": name, "_state": a.get("state"),
                     "_country": a.get("country"), "_cc": cc})
    return _pick(rows, query, limit)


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
