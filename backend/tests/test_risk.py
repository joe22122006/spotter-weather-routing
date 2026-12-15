import pytest

from trip import risk
from trip.risk import HIGH, LOW, MODERATE, NO_TRAVEL, SEVERE


@pytest.mark.parametrize("mph,level", [
    (0, LOW), (24.9, LOW), (25, MODERATE), (34.9, MODERATE), (35, HIGH), (44.9, HIGH),
    (45, SEVERE), (54.9, SEVERE), (55, NO_TRAVEL), (80, NO_TRAVEL),
])
def test_wind_bands_light_load(mph, level):
    assert risk.wind_level(mph, 10_000) == level


@pytest.mark.parametrize("value,level", [
    (0, LOW), (0.099, LOW), (0.10, MODERATE), (0.25, HIGH), (0.50, SEVERE), (1.00, SEVERE), (1.01, NO_TRAVEL),
])
def test_rain_bands(value, level):
    assert risk.rain_level(value) == level


@pytest.mark.parametrize("value,level", [
    (0, LOW), (0.49, LOW), (0.5, MODERATE), (1.0, HIGH), (2.0, SEVERE), (3.0, SEVERE), (3.1, NO_TRAVEL),
])
def test_snow_bands(value, level):
    assert risk.snow_level(value) == level


@pytest.mark.parametrize("mph,load,level", [
    (55, 0, NO_TRAVEL),            # >= 55 mph: No Travel for any load
    (45, 30_000, SEVERE),          # 45-54 needs MORE than 30,000 lb
    (45, 30_001, NO_TRAVEL),
    (54, 45_000, NO_TRAVEL),
    (35, 40_000, HIGH),            # 35-44 needs MORE than 40,000 lb
    (35, 40_001, SEVERE),
    (44, 80_000, SEVERE),
    (34, 80_000, MODERATE),        # below 35 mph load does not matter
])
def test_load_rules(mph, load, level):
    assert risk.wind_level(mph, load) == level


def test_worst_factor_wins_and_names_driver():
    level, driver, factors = risk.classify(10, 0.3, 2.5, 20_000)
    assert (level, driver) == (SEVERE, "snow")
    assert factors == {"wind": LOW, "rain": HIGH, "snow": SEVERE}


def test_missing_data_is_unknown_not_low():
    assert risk.classify(None, None, None, 0)[0] is None
    assert risk.classify(None, 0.6, None, 0)[:2] == (SEVERE, "rain")


def test_score_is_smooth_and_never_below_level():
    assert risk.score(0, 0, 0, 0) == 0
    assert 1.0 < risk.score(30, 0, 0, 0) < 2.0
    assert risk.score(36, 0, 0, 45_000) >= SEVERE   # load rule lifts the score
    assert risk.score(70, 0, 0, 0) == 4.0
