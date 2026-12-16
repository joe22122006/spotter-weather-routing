"""Open-Meteo use per plan: no duplicate locations, caching between plans, 429 handling."""
import re
from urllib.parse import parse_qs, urlparse

import pytest
import responses
from rest_framework.test import APIClient

from trip.providers import http

from .fakes import open_meteo_callback
from .test_api import OSRM, WX, body, three_routes


@pytest.fixture(autouse=True)
def setup(settings, monkeypatch):
    settings.ROUTING_URL = OSRM
    settings.WEATHER_URL = WX
    monkeypatch.setattr(http.time, "sleep", lambda s: None)  # no real waiting between retries


def wx_locations():
    out = []
    for c in responses.calls:
        if c.request.url.startswith(WX):
            q = parse_qs(urlparse(c.request.url).query)
            out += list(zip(q["latitude"][0].split(","), q["longitude"][0].split(",")))
    return out


@responses.activate
def test_one_plan_never_asks_for_the_same_location_twice():
    responses.get(re.compile(f"{OSRM}/.*"), body=three_routes())
    responses.add_callback(responses.GET, WX, callback=open_meteo_callback())
    data = APIClient().post("/api/plan/", body(), format="json").json()
    locs = wx_locations()
    assert len(locs) == len(set(locs))
    assert len(locs) <= 150                                   # a small share of Open-Meteo's 600 per minute
    assert sum(c.request.url.startswith(WX) for c in responses.calls) == 1   # one weather request per plan
    assert len({r["id"] for r in data["routes"]}) == 3        # all three routes still there


@responses.activate
def test_replanning_reuses_cached_weather():
    responses.get(re.compile(f"{OSRM}/.*"), body=three_routes())
    responses.add_callback(responses.GET, WX, callback=open_meteo_callback())
    c = APIClient()
    assert c.post("/api/plan/", body(), format="json").status_code == 200
    first = len(wx_locations())
    for kw in ({"load_lb": 10_000}, {"interval_mi": 50}, {"hos": False}):
        assert c.post("/api/plan/", body(**kw), format="json").status_code == 200
    assert len(wx_locations()) == first                       # no new weather calls


@responses.activate
def test_a_429_is_retried_with_backoff():
    responses.get(re.compile(f"{OSRM}/.*"), body=three_routes())
    responses.get(WX, status=429, body="Minutely API request limit exceeded")
    responses.add_callback(responses.GET, WX, callback=open_meteo_callback())
    res = APIClient().post("/api/plan/", body(), format="json")
    assert res.status_code == 200, res.content


@responses.activate
def test_persistent_429_is_a_clear_503_not_fake_weather():
    responses.get(re.compile(f"{OSRM}/.*"), body=three_routes())
    responses.get(WX, status=429, body="Minutely API request limit exceeded")
    res = APIClient().post("/api/plan/", body(), format="json")
    assert res.status_code == 503 and res["Retry-After"] == "60"
    assert "Open-Meteo" in res.json()["detail"] and "routes" not in res.json()
