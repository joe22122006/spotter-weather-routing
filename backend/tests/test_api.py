import re
from datetime import datetime, timedelta, timezone

import pytest
import responses
from rest_framework.test import APIClient

from .fakes import line, open_meteo_callback, osrm_body, osrm_route

OSRM = "https://osrm.test"
WX = "https://wx.test/v1/forecast"
CHI, STL = (41.88, -87.63), (38.63, -90.20)


@pytest.fixture(autouse=True)
def fake_urls(settings):
    settings.ROUTING_URL = OSRM
    settings.WEATHER_URL = WX


def body(**kw):
    dep = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    data = {"origin": {"lat": CHI[0], "lon": CHI[1], "label": "Chicago"},
            "destination": {"lat": STL[0], "lon": STL[1], "label": "St. Louis"},
            "departure": dep, "load_lb": 42_000, "interval_mi": 25}
    data.update(kw)
    return data


def three_routes():
    a = osrm_route(line(CHI, STL), summary="I 55")                                   # fastest, windy
    b = osrm_route(line(CHI, (40.0, -86.5)) + line((40.0, -86.5), STL)[1:], mph=55, summary="I 65")
    c = osrm_route(line(CHI, (40.5, -92.0)) + line((40.5, -92.0), STL)[1:], mph=50, summary="I 74")
    return osrm_body(a, b, c)


def storm_on_direct_line(lat, lon, t):
    # Strong wind along the straight Chicago-St. Louis corridor only.
    expected_lon = CHI[1] + (STL[1] - CHI[1]) * (CHI[0] - lat) / (CHI[0] - STL[0])
    windy = abs(lon - expected_lon) < 0.25 and 39.0 < lat < 41.5
    return dict(wind=40.0 if windy else 8.0, gust=55.0, rain=0.0, snow=0.0, temp=35.0)


@responses.activate
def test_plan_recommends_route_avoiding_storm():
    responses.get(re.compile(f"{OSRM}/.*"), body=three_routes())
    responses.add_callback(responses.GET, WX, callback=open_meteo_callback(storm_on_direct_line))
    res = APIClient().post("/api/plan/", body(), format="json")
    assert res.status_code == 200, res.content
    data = res.json()
    assert [r["id"] for r in data["routes"]] == ["A", "B", "C"]
    a = data["routes"][0]
    assert a["risk"]["miles_by_level"]["Severe"] > 0          # 40 mph + 42,000 lb -> Severe
    rec = data["recommendation"]
    assert rec["route_id"] != "A" and "Severe" in rec["reason"]
    assert sum(r["recommended"] for r in data["routes"]) == 1
    cp = a["checkpoints"]
    assert cp[0]["mile"] == 0 and cp[1]["mile"] == 25 and cp[-1]["mile"] == a["distance_mi"]
    assert cp[1]["eta"] > cp[0]["eta"] and cp[0]["weather"]["wind_mph"] in (8.0, 40.0)
    hm = data["heatmap"]
    assert hm["hours"] == 49 and len(hm["scores"]) == len(hm["points"]) and len(hm["scores"][0]) == 49
    assert len(a["geometry"]) == len(a["geometry_times"])


@responses.activate
def test_interval_changes_checkpoint_count():
    responses.get(re.compile(f"{OSRM}/.*"), body=three_routes())
    responses.add_callback(responses.GET, WX, callback=open_meteo_callback())
    counts = {}
    for interval in (10, 25, 50):
        res = APIClient().post("/api/plan/", body(interval_mi=interval), format="json")
        counts[interval] = len(res.json()["routes"][0]["checkpoints"])
    assert counts[10] > counts[25] > counts[50]


@pytest.mark.parametrize("change,field", [
    ({"load_lb": -5}, "load_lb"),
    ({"interval_mi": 30}, "interval_mi"),
    ({"departure": "2001-01-01T00:00:00Z"}, "departure"),
    ({"destination": {"lat": CHI[0], "lon": CHI[1]}}, "non_field_errors"),
    ({"origin": {"lat": 200, "lon": 0}}, "origin"),
])
def test_validation_errors(change, field):
    res = APIClient().post("/api/plan/", body(**change), format="json")
    assert res.status_code == 400 and field in res.json()


@responses.activate
def test_provider_failure_returns_502():
    responses.get(re.compile(f"{OSRM}/.*"), status=503, body="busy")
    res = APIClient().post("/api/plan/", body(), format="json")
    assert res.status_code == 502 and "503" in res.json()["detail"]


def test_health_and_geocode_coordinates():
    c = APIClient()
    assert c.get("/api/health/").json() == {"status": "ok"}
    assert c.get("/api/geocode/", {"q": "41.1,-87.2"}).json()["results"][0]["lat"] == 41.1
