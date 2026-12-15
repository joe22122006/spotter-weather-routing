"""Routes from OSRM, topped up to N options with detour (via-point) routes."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from django.conf import settings

from .. import geo
from .http import ProviderError, get_json

METERS_PER_MILE = 1609.344
DETOUR_OFFSETS = (0.15, -0.15, 0.3, -0.3)  # fraction of straight-line distance
MAX_DETOUR_SLOWDOWN = 1.6                   # vs the fastest route
DUPLICATE_OVERLAP = 0.85


@dataclass
class Route:
    coords: list          # [(lat, lon)]
    seg_miles: list       # len(coords) - 1
    seg_seconds: list     # len(coords) - 1, car time from OSRM
    summary: str
    source: str           # "osrm" or "detour"
    cum_miles: list = field(init=False)

    def __post_init__(self):
        self.cum_miles = geo.cumulative(self.seg_miles)

    @property
    def distance_mi(self):
        return self.cum_miles[-1]

    @property
    def duration_s(self):
        return sum(self.seg_seconds)


def _parse(osrm_route, source):
    coords = [(lat, lon) for lon, lat in osrm_route["geometry"]["coordinates"]]
    dist, dur = [], []
    for leg in osrm_route.get("legs", []):
        ann = leg.get("annotation") or {}
        dist += ann.get("distance", [])
        dur += ann.get("duration", [])
    if len(dist) != len(coords) - 1 or len(dur) != len(dist):
        # No usable annotations: spread the totals by straight-line length.
        dist = [geo.haversine_mi(*a, *b) * METERS_PER_MILE for a, b in zip(coords, coords[1:])]
        total = sum(dist) or 1.0
        dur = [osrm_route["duration"] * d / total for d in dist]
    summary = ", ".join(s for s in (leg.get("summary", "") for leg in osrm_route.get("legs", [])) if s)
    return Route(
        coords=coords,
        seg_miles=[d / METERS_PER_MILE for d in dist],
        seg_seconds=list(dur),
        summary=summary,
        source=source,
    )


def _request(points, alternatives):
    path = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in points)
    data = get_json(
        f"{settings.ROUTING_URL}/route/v1/driving/{path}",
        {
            "alternatives": str(alternatives).lower() if isinstance(alternatives, bool) else alternatives,
            "overview": "full",
            "geometries": "geojson",
            "annotations": "distance,duration",
            "steps": "true",  # needed for the road-name summary
        },
    )
    if data.get("code") != "Ok" or not data.get("routes"):
        raise ProviderError(f"No route found ({data.get('code', 'unknown')}: {data.get('message', '')})")
    return data["routes"]


def overlap(a, b, step_mi=2.0, near_mi=1.5):
    """Share of route b's length that runs within near_mi of route a."""
    cell = 0.05  # ~3.5 mi buckets

    def bucket(lat, lon):
        return int(lat // cell), int(lon // cell)

    grid = {}
    m = 0.0
    while m <= a.distance_mi:
        p = geo.point_at(a.coords, a.cum_miles, m)
        grid.setdefault(bucket(*p), []).append(p)
        m += step_mi / 2
    hits = total = 0
    m = 0.0
    while m <= b.distance_mi:
        lat, lon = geo.point_at(b.coords, b.cum_miles, m)
        bi, bj = bucket(lat, lon)
        near = any(
            geo.haversine_mi(lat, lon, *p) <= near_mi
            for di in (-1, 0, 1) for dj in (-1, 0, 1)
            for p in grid.get((bi + di, bj + dj), ())
        )
        hits += near
        total += 1
        m += step_mi
    return hits / total if total else 1.0


def _via_points(origin, dest):
    straight = geo.haversine_mi(*origin, *dest)
    mid_lat, mid_lon = (origin[0] + dest[0]) / 2, (origin[1] + dest[1]) / 2
    # Unit vector of travel in (north, east) miles, then its perpendicular.
    north = (dest[0] - origin[0]) * 69.0
    east = (dest[1] - origin[1]) * 69.0 * geo.math.cos(geo.math.radians(mid_lat))
    norm = (north ** 2 + east ** 2) ** 0.5 or 1.0
    perp_n, perp_e = -east / norm, north / norm
    return [geo.offset_point(mid_lat, mid_lon, perp_n * f * straight, perp_e * f * straight)
            for f in DETOUR_OFFSETS]


def fetch_routes(origin, dest, wanted=3):
    """origin/dest are (lat, lon). Returns up to `wanted` distinct routes, fastest first."""
    routes = [_parse(r, "osrm") for r in _request([origin, dest], wanted)]
    routes = _dedupe(routes)
    if len(routes) < wanted:
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(_request, [origin, via, dest], False) for via in _via_points(origin, dest)]
            candidates = []
            for fut in futures:
                try:
                    candidates.append(_parse(fut.result()[0], "detour"))
                except ProviderError:
                    continue
        fastest = min(r.duration_s for r in routes)
        for cand in candidates:
            if len(routes) >= wanted:
                break
            if cand.duration_s > fastest * MAX_DETOUR_SLOWDOWN:
                continue
            if all(overlap(r, cand) < DUPLICATE_OVERLAP for r in routes):
                routes.append(cand)
    routes.sort(key=lambda r: r.duration_s)
    return routes[:wanted]


def _dedupe(routes):
    kept = []
    for r in routes:
        if all(overlap(k, r) < DUPLICATE_OVERLAP for k in kept):
            kept.append(r)
    return kept
