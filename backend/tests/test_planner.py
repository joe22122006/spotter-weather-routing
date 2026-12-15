import pytest

from trip import planner
from trip.providers.routing import Route
from trip.providers.weather import Series, grid_key

from .fakes import line


def make_route(miles_per_seg=1.0, n=100, car_mph=80.0):
    coords = line((40.0, -100.0), (40.0, -100.0 + n * miles_per_seg / 53.0), n)
    return Route(coords=coords, seg_miles=[miles_per_seg] * n,
                 seg_seconds=[miles_per_seg / car_mph * 3600] * n, summary="I 80", source="osrm")


def test_checkpoints_cover_route_and_owned_miles_sum_to_distance():
    r = make_route(n=103)
    tl = planner.timeline(r, use_hos=False, max_mph=65)
    cps = planner.build_checkpoints(r, tl, 25, 0)
    assert [c["mile"] for c in cps] == [0, 25, 50, 75, 100, 103]
    assert sum(c["miles"] for c in cps) == pytest.approx(103)


def test_truck_speed_cap_and_hos_in_eta():
    r = make_route(n=650)  # 650 mi, car at 80 mph -> truck capped at 65 mph
    tl = planner.timeline(r, use_hos=True, max_mph=65)
    assert tl.total_drive_s == pytest.approx(10 * 3600)
    cps = planner.build_checkpoints(r, tl, 50, 1000)
    by_mile = {c["mile"]: c["eta_epoch"] - 1000 for c in cps}
    assert by_mile[100] == pytest.approx(100 / 65 * 3600)
    assert by_mile[650] == pytest.approx(10.5 * 3600)  # includes the 30-min break


def _route(rid, nt=0, sev=0, high=0, avg=0.5, hours=10):
    return {"id": rid, "trip_hours": hours, "risk": {
        "miles_by_level": {"Low": 100, "Moderate": 0, "High": high, "Severe": sev, "No Travel": nt, "Unknown": 0},
        "avg_risk": avg}}


@pytest.mark.parametrize("routes,winner,phrase", [
    ([_route("A", sev=10), _route("B", high=200, hours=20)], "B", "Fewest Severe miles"),
    ([_route("A", high=50), _route("B", high=20, hours=15)], "B", "Fewest High miles"),
    ([_route("A", avg=0.9), _route("B", avg=0.3, hours=12)], "B", "lower average risk"),
    ([_route("A", hours=12), _route("B", hours=11)], "B", "shortest trip"),
    ([_route("A", nt=5), _route("B", sev=300)], "B", "No Travel"),
])
def test_recommendation_order(routes, winner, phrase):
    best, reason, _ = planner.recommend(routes)
    assert best == winner and phrase in reason
    assert [r["rank"] for r in sorted(routes, key=lambda r: r["id"])] == ([2, 1])


def test_apply_weather_and_summary():
    r = make_route(n=50)
    tl = planner.timeline(r, use_hos=False, max_mph=65)
    cps = planner.build_checkpoints(r, tl, 25, 0)
    windy = Series(0, wind=[40.0] * 5, gust=[50.0] * 5, rain=[0.0] * 5, snow=[0.0] * 5, temp=[30.0] * 5)
    series = {grid_key(c["lat"], c["lon"]): windy for c in cps}
    planner.apply_weather(cps, series, grid_key, load_lb=45_000)
    assert {c["level_name"] for c in cps} == {"Severe"} and cps[0]["driver"] == "wind"
    s = planner.summarize(cps)
    assert s["miles_by_level"]["Severe"] == pytest.approx(50) and s["avg_risk"] == 3


def test_missing_forecast_counts_as_unknown():
    r = make_route(n=20)
    tl = planner.timeline(r, use_hos=False, max_mph=65)
    cps = planner.build_checkpoints(r, tl, 10, 0)
    planner.apply_weather(cps, {}, grid_key, 0)
    s = planner.summarize(cps)
    assert s["miles_by_level"]["Unknown"] == pytest.approx(20) and s["avg_risk"] is None


def test_geometry_times_include_rest_stop():
    r = make_route(n=900)  # ~13.8 h drive -> break at 8 h, rest at 11 h
    tl = planner.timeline(r, use_hos=True, max_mph=65)
    coords, times = planner.geometry_with_times(r, tl)
    assert len(coords) == len(times)
    assert times == sorted(times)
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert 10 * 3600 in gaps and 30 * 60 in gaps


def test_corridor_points_follow_route():
    r = make_route(n=300)
    pts, step = planner.corridor_points([r])
    assert 0.1 <= step <= 0.5 and len(pts) > 10
    assert all(39.0 < lat < 41.0 for lat, _ in pts)
