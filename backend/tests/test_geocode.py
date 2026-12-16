"""Geocoding: Photon first, Open-Meteo and Nominatim as backups, caching, clean errors."""
import json
import re
from datetime import datetime, timedelta, timezone

import pytest
import requests
import responses
from rest_framework.test import APIClient

from trip.providers import geocode

from .fakes import line, open_meteo_callback, osrm_body, osrm_route

PHOTON = "https://photon.test/api/"
OM = "https://om-geo.test/v1/search"
NOM = "https://nominatim.test/search"
OSRM = "https://osrm.test"
WX = "https://wx.test/v1/forecast"

# Real-world coordinates, written in each provider's own response shape.
PLACES = {
    "chicago": ("Chicago", "Illinois", "IL", 41.8781, -87.6298),
    "houston": ("Houston", "Texas", "TX", 29.7604, -95.3698),
    "new york": ("New York", "New York", "NY", 40.7128, -74.0060),
    "boston": ("Boston", "Massachusetts", "MA", 42.3601, -71.0589),
    "los angeles": ("Los Angeles", "California", "CA", 34.0522, -118.2437),
    "san francisco": ("San Francisco", "California", "CA", 37.7749, -122.4194),
}


@pytest.fixture(autouse=True)
def fake_urls(settings):
    settings.GEOCODE_URL = PHOTON
    settings.GEOCODE_FALLBACK_URL = OM
    settings.NOMINATIM_URL = NOM
    settings.NOMINATIM_MIN_INTERVAL = 0
    settings.ROUTING_URL = OSRM
    settings.WEATHER_URL = WX


def _lookup(text):
    name = text.split(",")[0].strip().lower()
    return next((v for k, v in PLACES.items() if len(name) >= 3 and k.startswith(name)), None)


def photon_cb(request):
    p = _lookup(request.params["q"])
    feats = [] if not p else [{"geometry": {"coordinates": [p[4], p[3]]},
                               "properties": {"name": p[0], "state": p[1], "countrycode": "US"}}]
    return 200, {}, json.dumps({"features": feats})


def om_cb(request):
    p = _lookup(request.params["name"])
    rows = [] if not p else [{"name": p[0], "admin1": p[1], "country_code": "US",
                              "country": "United States", "latitude": p[3], "longitude": p[4]}]
    return 200, {}, json.dumps({"results": rows} if rows else {})


def nom_cb(request):
    p = _lookup(request.params["q"])
    rows = [] if not p else [{"lat": str(p[3]), "lon": str(p[4]),
                              "display_name": f"{p[0]}, County, {p[1]}, United States",
                              "address": {"city": p[0], "state": p[1], "country": "United States",
                                          "country_code": "us"}}]
    return 200, {}, json.dumps(rows)


def down(url):
    responses.add(responses.GET, url, body=requests.ConnectionError("refused"))


def calls(url):
    return sum(1 for c in responses.calls if c.request.url.startswith(url))


@responses.activate
def test_photon_answers_first():
    responses.add_callback(responses.GET, PHOTON, callback=photon_cb)
    responses.add_callback(responses.GET, OM, callback=om_cb)
    r = geocode.search("Chicago")
    assert r[0]["label"] == "Chicago, Illinois, US" and r[0]["lat"] == 41.8781
    assert calls(OM) == 0


@responses.activate
def test_photon_down_falls_back_and_cools_down():
    down(PHOTON)
    responses.add_callback(responses.GET, OM, callback=om_cb)
    assert geocode.search("chica")[0]["label"].startswith("Chicago")
    assert geocode.search("houston")[0]["lat"] == 29.7604
    assert calls(PHOTON) == 1  # skipped on the second query while it cools down


@responses.activate
def test_typing_never_uses_nominatim():
    down(PHOTON)
    down(OM)
    responses.add_callback(responses.GET, NOM, callback=nom_cb)
    with pytest.raises(geocode.GeocodeUnavailable):
        geocode.search("Chicago")
    assert calls(NOM) == 0


@responses.activate
def test_resolve_uses_nominatim_when_others_down():
    down(PHOTON)
    down(OM)
    responses.add_callback(responses.GET, NOM, callback=nom_cb)
    p = geocode.resolve("Boston, MA")
    assert (p["lat"], p["lon"]) == (42.3601, -71.0589) and p["label"].startswith("Boston")


@responses.activate
def test_all_providers_down_gives_clean_503():
    for url in (PHOTON, OM, NOM):
        down(url)
    c = APIClient()
    for params in ({"q": "chi"}, {"q": "Chicago, IL", "exact": "1"}):
        res = c.get("/api/geocode/", params)
        assert res.status_code == 503
        assert res.json() == {"detail": geocode.UNAVAILABLE}
        assert "Error" not in res.content.decode() and "Traceback" not in res.content.decode()


@responses.activate
def test_unknown_place_is_404_not_502():
    for url, cb in ((PHOTON, photon_cb), (OM, om_cb), (NOM, nom_cb)):
        responses.add_callback(responses.GET, url, callback=cb)
    res = APIClient().get("/api/geocode/", {"q": "Qwzxv Nowhere", "exact": "1"})
    assert res.status_code == 404 and "Couldn't find" in res.json()["detail"]
    assert APIClient().get("/api/geocode/", {"q": "Qwzxv Nowhere"}).json() == {"results": []}


@responses.activate
def test_repeated_searches_are_cached():
    responses.add_callback(responses.GET, PHOTON, callback=photon_cb)
    for q in ("Chicago", "chicago", "  CHICAGO "):
        geocode.search(q)
    geocode.resolve("Chicago")
    geocode.resolve("chicago")
    assert calls(PHOTON) == 2  # one for suggestions, one for the resolved place


@responses.activate
def test_state_qualifier_filters_open_meteo():
    down(PHOTON)
    responses.get(OM, json={"results": [
        {"name": "Houston", "admin1": "Missouri", "country_code": "US", "latitude": 37.3, "longitude": -91.9},
        {"name": "Houston", "admin1": "Texas", "country_code": "US", "latitude": 29.76, "longitude": -95.37},
    ]})
    assert geocode.resolve("Houston, TX")["lat"] == 29.76
    assert geocode.resolve("Houston, Missouri")["lat"] == 37.3


@pytest.mark.parametrize("a,b", [("Chicago, IL", "Houston, TX"),
                                 ("New York, NY", "Boston, MA"),
                                 ("Los Angeles, CA", "San Francisco, CA")])
@responses.activate
def test_plan_with_typed_places_while_photon_down(a, b):
    down(PHOTON)
    responses.add_callback(responses.GET, OM, callback=om_cb)
    pa, pb = _lookup(a), _lookup(b)
    ca, cb = (pa[3], pa[4]), (pb[3], pb[4])
    mid = ((ca[0] + cb[0]) / 2 + 0.5, (ca[1] + cb[1]) / 2)
    responses.get(re.compile(f"{OSRM}/.*"), body=osrm_body(
        osrm_route(line(ca, cb)),
        osrm_route(line(ca, mid) + line(mid, cb)[1:], mph=55, summary="Alt"),
    ))
    responses.add_callback(responses.GET, WX, callback=open_meteo_callback())
    dep = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    res = APIClient().post("/api/plan/", {"origin": a, "destination": b, "departure": dep,
                                          "load_lb": 30_000, "interval_mi": 50}, format="json")
    assert res.status_code == 200, res.content
    data = res.json()
    assert data["origin"]["lat"] == pa[3] and data["destination"]["lat"] == pb[3]
    assert len(data["routes"]) >= 2 and data["recommendation"]["route_id"]


@responses.activate
def test_plan_with_unknown_place_says_which_field():
    for url, cb in ((PHOTON, photon_cb), (OM, om_cb), (NOM, nom_cb)):
        responses.add_callback(responses.GET, url, callback=cb)
    dep = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    res = APIClient().post("/api/plan/", {"origin": "Qwzxv", "destination": "Boston, MA",
                                          "departure": dep, "load_lb": 1000}, format="json")
    assert res.status_code == 400 and "origin" in res.json()


# --- ambiguous city names --------------------------------------------------

def _om_rows(*rows):
    return {"results": [{"name": n, "admin1": st, "country_code": cc, "country": "",
                         "latitude": lat, "longitude": lon} for n, st, cc, lat, lon in rows]}


@responses.activate
def test_photon_houston_tx_skips_houston_idaho():
    responses.get(PHOTON, json={"features": [
        {"geometry": {"coordinates": [-116.4, 43.1]},
         "properties": {"name": "Houston", "state": "Idaho", "countrycode": "US"}},
        {"geometry": {"coordinates": [-95.37, 29.76]},
         "properties": {"name": "Houston", "state": "Texas", "countrycode": "US"}},
    ]})
    p = geocode.resolve("Houston, TX")
    assert p["label"] == "Houston, Texas, US" and p["lat"] == 29.76
    assert "Texas" in responses.calls[0].request.params["q"]  # state code spelled out for Photon


@responses.activate
def test_wrong_state_only_falls_through_to_next_provider():
    responses.get(PHOTON, json={"features": [{"geometry": {"coordinates": [-116.4, 43.1]},
                                              "properties": {"name": "Houston", "state": "Idaho",
                                                             "countrycode": "US"}}]})
    responses.get(OM, json=_om_rows(("Houston", "Texas", "US", 29.76, -95.37)))
    assert geocode.resolve("Houston, TX")["label"] == "Houston, Texas, US"


@pytest.mark.parametrize("query,lat", [
    ("Portland, OR", 45.52), ("Portland, ME", 43.66),
    ("Springfield, IL", 39.80), ("Springfield, MO", 37.21),
    ("Columbus, OH", 39.96), ("Columbus, GA", 32.46),
    ("Kansas City, MO", 39.10), ("Kansas City, Kansas", 39.11),
    ("Houston, Texas, USA", 29.76),
])
@responses.activate
def test_state_picks_the_right_city(query, lat):
    down(PHOTON)
    responses.get(OM, json=_om_rows(
        ("Portland", "Oregon", "US", 45.52, -122.68), ("Portland", "Maine", "US", 43.66, -70.26),
        ("Springfield", "Missouri", "US", 37.21, -93.29), ("Springfield", "Illinois", "US", 39.80, -89.64),
        ("Columbus", "Ohio", "US", 39.96, -83.00), ("Columbus", "Georgia", "US", 32.46, -84.99),
        ("Kansas City", "Missouri", "US", 39.10, -94.58), ("Kansas City", "Kansas", "US", 39.11, -94.63),
        ("Houston", "Idaho", "US", 43.1, -116.4), ("Houston", "Texas", "US", 29.76, -95.37),
    ))
    assert geocode.resolve(query)["lat"] == lat


@responses.activate
def test_exact_city_name_beats_partial_match():
    down(PHOTON)
    responses.get(OM, json=_om_rows(("Houston Heights", "Texas", "US", 29.8, -95.4),
                                    ("Houston", "Texas", "US", 29.76, -95.37)))
    assert geocode.resolve("Houston, TX")["label"] == "Houston, Texas, US"


@responses.activate
def test_no_city_in_that_state_is_not_found_rather_than_wrong():
    for url in (PHOTON, OM, NOM):
        responses.get(url, json={"features": [], "results": []} if url != NOM else [])
    responses.replace(responses.GET, OM, json=_om_rows(("Houston", "Idaho", "US", 43.1, -116.4)))
    with pytest.raises(geocode.PlaceNotFound):
        geocode.resolve("Houston, TX")
