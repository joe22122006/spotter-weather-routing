"""Place search via Photon (OpenStreetMap data, no key)."""
import re

from django.conf import settings
from django.core.cache import cache

from .http import ProviderError, get_json

LATLON = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")


def _label(props):
    name = props.get("name") or props.get("street") or ""
    parts = [name, props.get("city"), props.get("state"), props.get("countrycode", "").upper()]
    seen, out = set(), []
    for p in parts:
        if p and p not in seen:
            seen.add(p)
            out.append(p)
    return ", ".join(out)


def search(query, limit=5):
    query = query.strip()
    m = LATLON.match(query)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return [{"label": f"{lat:.5f}, {lon:.5f}", "lat": lat, "lon": lon}]
    if len(query) < 2:
        return []
    key = f"geo:{limit}:{query.lower()}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    # Bias results toward the continental US (Spotter's market).
    data = get_json(settings.GEOCODE_URL, {"q": query, "limit": limit, "lang": "en", "lat": 39.8, "lon": -98.6})
    results = []
    for f in data.get("features", []):
        lon, lat = f["geometry"]["coordinates"][:2]
        results.append({"label": _label(f.get("properties", {})), "lat": lat, "lon": lon})
    cache.set(key, results, 24 * 3600)
    return results


def resolve(query):
    results = search(query, limit=1)
    if not results:
        raise ProviderError(f"Could not find a place called '{query}'")
    return results[0]
