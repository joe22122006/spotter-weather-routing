"""Orchestrates one trip plan: routes -> timing -> weather -> risk -> answer."""
import time
from datetime import datetime, timezone

from . import planner
from .providers import routing, weather

HEAT_HOURS = 49  # 0..48 h slider


def iso(epoch):
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def plan(origin, destination, departure, load_lb, interval_mi, use_hos=True, now=None, browser_weather=None):
    t_start = time.perf_counter()
    now = now if now is not None else time.time()
    dep = departure.timestamp()

    routes = routing.fetch_routes((origin["lat"], origin["lon"]), (destination["lat"], destination["lon"]))
    t_routes = time.perf_counter()

    timelines = [planner.timeline(r, use_hos) for r in routes]
    checkpoints = [planner.build_checkpoints(r, tl, interval_mi, dep) for r, tl in zip(routes, timelines)]
    heat_pts, cell = planner.corridor_points(routes)

    longest_h = max(tl.elapsed_at(r.distance_mi) for r, tl in zip(routes, timelines)) / 3600
    start, end = weather.window(dep, max(HEAT_HOURS, longest_h + 2), now)
    grid_key = weather.key_fn_for([(cp["lat"], cp["lon"]) for cps in checkpoints for cp in cps])
    heat_key = lambda lat, lon: (round(lat, 3), round(lon, 3))  # heat points already sit on a grid
    heat_keys = {heat_key(lat, lon) for lat, lon in heat_pts}

    def cp_key(lat, lon):
        # Reuse a heatmap point's forecast when it sits inside this checkpoint's grid cell,
        # so the same weather isn't fetched twice for nearly the same spot.
        k = grid_key(lat, lon)
        h = heat_key(round(round(k[0] / cell) * cell, 4), round(round(k[1] / cell) * cell, 4))
        if h in heat_keys and max(abs(h[0] - k[0]), abs(h[1] - k[1])) <= grid_key.deg / 2 + 1e-9:
            return h
        return k

    keys = [cp_key(cp["lat"], cp["lon"]) for cps in checkpoints for cp in cps]
    keys += [heat_key(lat, lon) for lat, lon in heat_pts]
    provided = weather.parse_provided(browser_weather, set(keys)) if browser_weather else None
    series = weather.fetch(keys, start, end, provided)
    t_weather = time.perf_counter()

    out_routes = []
    for i, (r, tl, cps) in enumerate(zip(routes, timelines, checkpoints)):
        planner.apply_weather(cps, series, cp_key, load_lb)
        geometry, times = planner.geometry_with_times(r, tl)
        trip_s = tl.elapsed_at(r.distance_mi)
        out_routes.append({
            "id": "ABC"[i],
            "summary": r.summary or ("Detour route" if r.source == "detour" else "Main route"),
            "source": r.source,
            "distance_mi": round(r.distance_mi, 1),
            "drive_hours": round(tl.total_drive_s / 3600, 2),
            "trip_hours": round(trip_s / 3600, 2),
            "arrival": iso(dep + trip_s),
            "geometry": geometry,
            "geometry_times": times,
            "stops": [{**s, "start": iso(s.pop("start_epoch"))} for s in planner.stops_list(r, tl, dep)],
            "checkpoints": [{**{k: v for k, v in cp.items() if k != "eta_epoch"},
                             "miles": round(cp["miles"], 1), "eta": iso(cp["eta_epoch"])} for cp in cps],
            "risk": planner.summarize(cps),
        })

    best, reason, warnings = planner.recommend(out_routes)
    if len(out_routes) < 3:
        warnings.append(f"Only {len(out_routes)} distinct route(s) exist between these points.")

    return {
        "origin": origin,
        "destination": destination,
        "departure": iso(dep),
        "load_lb": load_lb,
        "interval_mi": interval_mi,
        "hos": use_hos,
        "routes": out_routes,
        "recommendation": {"route_id": best, "reason": reason, "warnings": warnings},
        "heatmap": {
            "start": iso(start),
            "hours": HEAT_HOURS,
            "cell_deg": cell,
            "points": [[lat, lon] for lat, lon in heat_pts],
            "scores": planner.heat_scores(heat_pts, series, heat_key, start, HEAT_HOURS, load_lb),
        },
        "timing_ms": {
            "routing": round((t_routes - t_start) * 1000),
            "weather": round((t_weather - t_routes) * 1000),
            "total": round((time.perf_counter() - t_start) * 1000),
        },
    }
