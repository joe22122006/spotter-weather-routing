from trip import geo, hos


def test_haversine_chicago_st_louis():
    assert abs(geo.haversine_mi(41.8781, -87.6298, 38.6270, -90.1994) - 262) < 3


def test_point_and_value_interpolation():
    coords = [(0.0, 0.0), (0.0, 1.0), (0.0, 2.0)]
    cum = [0.0, 10.0, 20.0]
    assert geo.point_at(coords, cum, 15) == (0.0, 1.5)
    assert geo.value_at(cum, [0, 100, 300], 5) == 50
    assert geo.point_at(coords, cum, 99) == (0.0, 2.0)  # clamped


def test_simplify_keeps_ends_and_corner():
    coords = [(0, x / 10) for x in range(11)] + [(y / 10, 1.0) for y in range(1, 11)]
    kept = geo.simplify(coords, 0.001)
    assert kept[0] == 0 and kept[-1] == len(coords) - 1 and 10 in kept and len(kept) == 3


def test_hos_elapsed():
    h = 3600
    assert hos.elapsed(7 * h) == 7 * h
    assert hos.elapsed(9 * h) == 9.5 * h          # 30-min break after 8 h
    assert hos.elapsed(11 * h) == 11.5 * h        # arrive at shift end, no rest yet
    assert hos.elapsed(12 * h) == 22.5 * h        # 10-h rest after 11 h
    assert hos.elapsed(20 * h) == 31 * h          # second shift break too
    assert hos.elapsed(12 * h, enabled=False) == 12 * h


def test_hos_stops_match_elapsed():
    stops = hos.stops(25 * 3600)
    assert [(s / 3600, k) for s, k, _ in stops] == [(8, "break"), (11, "rest"), (19, "break"), (22, "rest")]
    assert hos.stops(7 * 3600) == []
