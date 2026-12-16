"""Turns routes + forecasts into checkpoints, risk summaries and a recommendation.

Pure functions only (no HTTP), so the logic is easy to test.
"""
from dataclasses import dataclass

from django.conf import settings

from . import geo, hos, risk


@dataclass
class Timeline:
    """Truck timing along one route."""
    cum_miles: list
    cum_drive_s: list
    total_drive_s: float
    hos: bool

    def drive_at(self, mile):
        return geo.value_at(self.cum_miles, self.cum_drive_s, mile)

    def elapsed_at(self, mile):
        return hos.elapsed(self.drive_at(mile), self.hos)


def timeline(route, use_hos=True, max_mph=None):
    """Truck time per segment = slower of OSRM car time and the truck speed cap."""
    max_mph = max_mph or settings.TRUCK_MAX_MPH
    seconds = [max(s, m / max_mph * 3600) for s, m in zip(route.seg_seconds, route.seg_miles)]
    cum = geo.cumulative(seconds)
    return Timeline(route.cum_miles, cum, cum[-1], use_hos)


def checkpoint_miles(total_mi, interval_mi):
    miles, m = [], 0.0
    while m < total_mi - 1e-6:
        miles.append(m)
        m += interval_mi
    miles.append(total_mi)
    return miles


def build_checkpoints(route, tl, interval_mi, departure_epoch):
    miles = checkpoint_miles(route.distance_mi, interval_mi)
    out = []
    for i, m in enumerate(miles):
        lat, lon = geo.point_at(route.coords, route.cum_miles, m)
        before = (m - miles[i - 1]) / 2 if i > 0 else 0.0
        after = (miles[i + 1] - m) / 2 if i < len(miles) - 1 else 0.0
        out.append({
            "mile": round(m, 1),
            "lat": round(lat, 5),
            "lon": round(lon, 5),
            "eta_epoch": departure_epoch + tl.elapsed_at(m),
            "miles": before + after,  # stretch of road this checkpoint stands for
        })
    return out


def apply_weather(checkpoints, series_by_key, key_fn, load_lb):
    for cp in checkpoints:
        series = series_by_key.get(key_fn(cp["lat"], cp["lon"]))
        wx = series.at(cp["eta_epoch"]) if series else None
        if wx is None:
            cp.update(weather=None, level=None, level_name="Unknown", driver=None)
            continue
        level, driver, _ = risk.classify(wx["wind_mph"], wx["rain_in_hr"], wx["snow_in_hr"], load_lb)
        cp.update(
            weather={k: (round(v, 2) if v is not None else None) for k, v in wx.items()},
            level=level,
            level_name=risk.LEVEL_NAMES[level] if level is not None else "Unknown",
            driver=driver,
        )


def summarize(checkpoints):
    by_level = {name: 0.0 for name in risk.LEVEL_NAMES + ["Unknown"]}
    weighted = known = 0.0
    worst = None
    for cp in checkpoints:
        by_level[cp["level_name"]] += cp["miles"]
        if cp["level"] is not None:
            weighted += cp["level"] * cp["miles"]
            known += cp["miles"]
            worst = cp["level"] if worst is None else max(worst, cp["level"])
    return {
        "miles_by_level": {k: round(v, 1) for k, v in by_level.items()},
        "avg_risk": round(weighted / known, 3) if known else None,
        "max_level": worst,
        "max_level_name": risk.LEVEL_NAMES[worst] if worst is not None else "Unknown",
    }


def rank_key(route):
    """Brief's order: fewest Severe miles, fewest High miles, lowest average risk,
    shortest time. No Travel miles are counted first, as worse than Severe."""
    m = route["risk"]["miles_by_level"]
    avg = route["risk"]["avg_risk"]
    return (
        round(m["No Travel"], 1),
        round(m["Severe"], 1),
        round(m["High"], 1),
        round(avg if avg is not None else 99.0, 2),
        round(route["trip_hours"], 2),
    )


CRITERIA = (
    ("Fewest No Travel miles", lambda v: f"{v:.0f} mi"),
    ("Fewest Severe miles", lambda v: f"{v:.0f} mi"),
    ("Fewest High miles", lambda v: f"{v:.0f} mi"),
    ("Same Severe and High miles, and lower average risk", lambda v: f"{v:.2f}"),
    ("Same weather risk, and shortest trip", lambda v: f"{v:.1f} h"),
)


def recommend(routes):
    """Sets rank/recommended on each route dict and returns (best_id, reason, warnings)."""
    ordered = sorted(routes, key=rank_key)
    for i, r in enumerate(ordered):
        r["rank"] = i + 1
        r["recommended"] = i == 0
    best = ordered[0]
    warnings = []
    if best["risk"]["miles_by_level"]["No Travel"] > 0:
        warnings.append("Every route crosses No Travel conditions at this departure time. Consider waiting.")
    if best["risk"]["miles_by_level"]["Unknown"] > 0:
        warnings.append("Part of the trip is beyond the 16-day forecast, so its risk is unknown.")
    if len(ordered) == 1:
        return best["id"], "Only one route was found.", warnings
    runner = ordered[1]
    reason = _why(best, runner) or "All routes score the same."
    fastest = min(routes, key=lambda r: r["trip_hours"])
    if fastest is not best and fastest is not runner:
        trade = _tradeoff(best, fastest)
        if trade:
            reason += " " + trade
    return best["id"], reason, warnings


def _why(best, other):
    for (label, fmt), b, o in zip(CRITERIA, rank_key(best), rank_key(other)):
        if b < o:
            return f"{label}: {fmt(b)} vs {fmt(o)} on Route {other['id']}."
    return None


def _tradeoff(best, fastest):
    """One line on what the faster route would have cost."""
    names = ("No Travel", "Severe", "High")
    for name, b, f in zip(names, rank_key(best), rank_key(fastest)):
        if f > b:
            extra = fastest["trip_hours"] - best["trip_hours"]
            return (f"Route {fastest['id']} is {abs(extra):.1f} h faster but has "
                    f"{f:.0f} {name} miles.")
    return None


def geometry_with_times(route, tl, tolerance_deg=0.002):
    """Simplified line for drawing, with elapsed seconds at each vertex so the
    UI can place the truck at any time. Stops are inserted as two vertices
    (arrive, leave) so the truck waits there."""
    idx = geo.simplify(route.coords, tolerance_deg)
    pts = [(route.cum_miles[i], route.coords[i]) for i in idx]
    for drive_s, _kind, dur in hos.stops(tl.total_drive_s, tl.hos):
        mile = geo.value_at(tl.cum_drive_s, tl.cum_miles, drive_s)
        pts.append((mile, geo.point_at(route.coords, route.cum_miles, mile)))
    pts.sort(key=lambda p: p[0])
    coords, times = [], []
    stop_drive = {round(d, 3): dur for d, _k, dur in hos.stops(tl.total_drive_s, tl.hos)}
    for mile, (lat, lon) in pts:
        drive = tl.drive_at(mile)
        t = hos.elapsed(drive, tl.hos)
        coords.append([round(lat, 5), round(lon, 5)])
        times.append(round(t))
        dur = next((v for k, v in stop_drive.items() if abs(k - drive) < 1.0), None)
        if dur:
            coords.append([round(lat, 5), round(lon, 5)])
            times.append(round(t + dur))
    return coords, times


def stops_list(route, tl, departure_epoch):
    out = []
    for drive_s, kind, dur in hos.stops(tl.total_drive_s, tl.hos):
        mile = geo.value_at(tl.cum_drive_s, tl.cum_miles, drive_s)
        lat, lon = geo.point_at(route.coords, route.cum_miles, mile)
        out.append({"kind": kind, "mile": round(mile, 1), "lat": round(lat, 5), "lon": round(lon, 5),
                    "start_epoch": departure_epoch + hos.elapsed(drive_s, tl.hos), "minutes": dur // 60})
    return out


def corridor_points(routes, max_points=90):
    """Grid points within ~40 mi of any route, for the heatmap.

    The grid widens until the points fit in max_points, so the heatmap stays even
    along the whole corridor while one plan asks Open-Meteo for few locations.
    """
    lats = [c[0] for r in routes for c in r.coords]
    lons = [c[1] for r in routes for c in r.coords]
    span = max(max(lats) - min(lats), max(lons) - min(lons), 0.5)
    step = min(0.5, max(0.1, span / 40))
    while True:
        pts = _corridor_cells(routes, step)
        if len(pts) <= max_points or step >= 2.0:
            break
        step = round(step * 1.25, 4)
    if len(pts) > max_points:
        stride = len(pts) / max_points
        pts = [pts[int(k * stride)] for k in range(max_points)]
    return pts, step


def _corridor_cells(routes, step):
    radius = max(step * 1.6, 0.35)
    cells = set()
    for r in routes:
        m = 0.0
        sample_step = max(step * 30, 5.0)
        while m <= r.distance_mi + sample_step:
            lat, lon = geo.point_at(r.coords, r.cum_miles, min(m, r.distance_mi))
            reach = int(radius / step) + 1
            ci, cj = round(lat / step), round(lon / step)
            for di in range(-reach, reach + 1):
                for dj in range(-reach, reach + 1):
                    if (di * step) ** 2 + (dj * step) ** 2 <= radius ** 2:
                        cells.add((ci + di, cj + dj))
            m += sample_step
    return sorted((round(i * step, 4), round(j * step, 4)) for i, j in cells)


def heat_scores(points, series_by_key, key_fn, start_epoch, hours, load_lb):
    """scores[p][h] in 0..40 (risk score x10), -1 where no forecast."""
    out = []
    for lat, lon in points:
        s = series_by_key.get(key_fn(lat, lon))
        row = []
        for h in range(hours):
            wx = s.at(start_epoch + h * 3600) if s else None
            row.append(-1 if wx is None else
                       round(10 * risk.score(wx["wind_mph"], wx["rain_in_hr"], wx["snow_in_hr"], load_lb)))
        out.append(row)
    return out
