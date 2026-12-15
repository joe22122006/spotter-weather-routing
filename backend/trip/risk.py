"""Weather risk rules from the assessment brief.

Levels are ordered integers so "worst factor wins" is just max().
Band edges are lower-inclusive (e.g. 35 mph is High, 0.25 in/hr rain is High),
except the No Travel rows for rain and snow, which the brief writes as "> x".
"""
LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = range(5)
LEVEL_NAMES = ["Low", "Moderate", "High", "Severe", "No Travel"]

# Lower edges of Moderate, High, Severe, No Travel.
WIND_EDGES = (25, 35, 45, 55)          # mph, No Travel at >= 55
RAIN_EDGES = (0.10, 0.25, 0.50, 1.00)  # in/hr, No Travel at > 1.00
SNOW_EDGES = (0.5, 1.0, 2.0, 3.0)      # in/hr, No Travel at > 3.0


def _band(value, edges, strict_top=False):
    if value is None:
        return None
    level = LOW
    for i, edge in enumerate(edges[:3]):
        if value >= edge:
            level = i + 1
    top = edges[3]
    if (value > top) if strict_top else (value >= top):
        level = NO_TRAVEL
    return level


def wind_level(mph, load_lb=0):
    level = _band(mph, WIND_EDGES)
    if level is None:
        return None
    # Load rules: heavy trucks are pushed over in lower wind.
    if 45 <= mph < 55 and load_lb > 30_000:
        level = NO_TRAVEL
    elif 35 <= mph < 45 and load_lb > 40_000:
        level = SEVERE
    return level


def rain_level(in_hr):
    return _band(in_hr, RAIN_EDGES, strict_top=True)


def snow_level(in_hr):
    return _band(in_hr, SNOW_EDGES, strict_top=True)


def classify(wind_mph, rain_in_hr, snow_in_hr, load_lb):
    """Return (level, driver, per_factor) for one checkpoint-hour.

    level is None when no factor has data (e.g. beyond the forecast range).
    driver names the factor that set the level ("wind", "rain" or "snow").
    """
    factors = {
        "wind": wind_level(wind_mph, load_lb),
        "rain": rain_level(rain_in_hr),
        "snow": snow_level(snow_in_hr),
    }
    known = {k: v for k, v in factors.items() if v is not None}
    if not known:
        return None, None, factors
    driver = max(known, key=lambda k: known[k])
    return known[driver], driver, factors


def _continuous(value, edges):
    """0..4 score that rises smoothly between band edges (used by the heatmap)."""
    if value is None or value <= 0:
        return 0.0
    points = (0.0,) + tuple(edges)
    for i in range(4):
        lo, hi = points[i], points[i + 1]
        if value < hi:
            return i + (value - lo) / (hi - lo)
    return 4.0


def score(wind_mph, rain_in_hr, snow_in_hr, load_lb):
    """Smooth 0..4 risk score; never lower than the discrete level."""
    level, _, _ = classify(wind_mph, rain_in_hr, snow_in_hr, load_lb)
    smooth = max(
        _continuous(wind_mph, WIND_EDGES),
        _continuous(rain_in_hr, RAIN_EDGES),
        _continuous(snow_in_hr, SNOW_EDGES),
    )
    return min(4.0, max(smooth, float(level or 0)))
