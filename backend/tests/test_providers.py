import json

import pytest
import responses
from django.test import override_settings

from trip.providers import geocode, routing, weather
from trip.providers.http import ProviderError

from .fakes import line, open_meteo_callback, osrm_body, osrm_route

OSRM = "https://osrm.test"
WX = "https://wx.test/v1/forecast"
CHI, STL = (41.88, -87.63), (38.63, -90.20)


@override_settings(ROUTING_URL=OSRM)
@responses.activate
def test_three_osrm_routes_used_as_is():
    a = osrm_route(line(CHI, STL), summary="I 55")
    b = osrm_route(line(CHI, (40.0, -86.0)) + line((40.0, -86.0), STL)[1:], summary="I 65")
    c = osrm_route(line(CHI, (40.5, -91.5)) + line((40.5, -91.5), STL)[1:], summary="I 74")
    responses.get(f"{OSRM}/route/v1/driving/-87.630000,41.880000;-90.200000,38.630000", body=osrm_body(a, b, c))
    routes = routing.fetch_routes(CHI, STL)
    assert {r.summary for r in routes} == {"I 55", "I 65", "I 74"}
    assert [r.duration_s for r in routes] == sorted(r.duration_s for r in routes)  # fastest first
    assert all(r.source == "osrm" for r in routes)
    assert len(routes[0].seg_miles) == len(routes[0].coords) - 1


@override_settings(ROUTING_URL=OSRM)
@responses.activate
def test_detours_fill_up_to_three_and_skip_duplicates():
    main = osrm_route(line(CHI, STL))
    responses.get(f"{OSRM}/route/v1/driving/-87.630000,41.880000;-90.200000,38.630000", body=osrm_body(main))

    def via(request):
        pts = request.url.split("/driving/")[1].split("?")[0].split(";")
        v = tuple(float(x) for x in pts[1].split(","))[::-1]
        # The first detour secretly snaps back onto the main road (a duplicate).
        if v[1] > -88.0 and v[0] > 40.4:
            return 200, {}, osrm_body(osrm_route(line(CHI, STL)))
        return 200, {}, osrm_body(osrm_route(line(CHI, v) + line(v, STL)[1:], summary="detour"))

    responses.add_callback(responses.GET, url=__import__("re").compile(f"{OSRM}/route/v1/driving/.*;.*;.*"),
                           callback=via)
    routes = routing.fetch_routes(CHI, STL)
    assert len(routes) == 3
    assert routes[0].source == "osrm" and {r.source for r in routes[1:]} == {"detour"}
    assert routing.overlap(routes[1], routes[2]) < routing.DUPLICATE_OVERLAP


@override_settings(ROUTING_URL=OSRM)
@responses.activate
def test_no_route_raises_provider_error():
    responses.get(__import__("re").compile(f"{OSRM}/.*"), body=json.dumps({"code": "NoRoute", "routes": []}))
    with pytest.raises(ProviderError):
        routing.fetch_routes(CHI, STL)


@override_settings(WEATHER_URL=WX)
@responses.activate
def test_weather_batches_and_caches():
    calls = []
    responses.add_callback(responses.GET, WX, callback=open_meteo_callback(calls=calls))
    keys = [weather.grid_key(30 + i * 0.1, -90) for i in range(250)]
    start = 1_800_000_000 // 3600 * 3600
    out = weather.fetch(keys, start, start + 10 * 3600)
    assert len(out) == 250 and calls == [250]                  # one request for all points
    s = out[keys[0]]
    assert s.at(start + 3 * 3600 + 1000)["wind_mph"] == 5.0   # rounds to nearest hour
    assert s.at(start + 20 * 3600) is None                    # outside window
    weather.fetch(keys, start, start + 10 * 3600)
    assert len(calls) == 1                                     # second call served from cache


def test_batches_split_only_for_url_length():
    keys = [(30.0 + i * 0.1, -90.0) for i in range(500)]
    assert len(weather.batches(keys)) == 2                     # ~6000 URL chars each
    assert len(weather.batches(keys[:50])) == 1
    assert sum(len(b) for b in weather.batches(keys)) == 500


def test_window_is_clipped_to_forecast_range():
    now = 1_800_000_000
    start, end = weather.window(now + 15 * 86400, 200, now)
    assert end - (now // 3600 * 3600) == weather.MAX_FORECAST_HOURS * 3600 and start < end


def test_geocode_accepts_raw_coordinates_without_network():
    assert geocode.search(" 41.5, -87.25 ") == [{"label": "41.50000, -87.25000", "lat": 41.5, "lon": -87.25}]


def test_key_grid_coarsens_to_stay_within_budget():
    pts = [(30 + i * 0.1, -90.0) for i in range(600)]
    key = weather.key_fn_for(pts, budget=250)
    assert len({key(*p) for p in pts}) <= 250
    near = [(30 + i * 0.1, -90.0) for i in range(50)]
    assert weather.key_fn_for(near)(30.04, -90.0) == (30.0, -90.0)   # short trips keep 0.1 deg
