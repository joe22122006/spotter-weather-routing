"""Small geometry helpers on (lat, lon) lists. Distances are in miles."""
import math
from bisect import bisect_left

EARTH_RADIUS_MI = 3958.7613


def haversine_mi(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(math.sqrt(min(1.0, a)))


def cumulative(values):
    out, total = [0.0], 0.0
    for v in values:
        total += v
        out.append(total)
    return out


def locate(cum, target):
    """Index i and fraction f so that target lies f of the way from cum[i] to cum[i+1]."""
    target = max(cum[0], min(cum[-1], target))
    i = max(0, min(len(cum) - 2, bisect_left(cum, target) - 1))
    span = cum[i + 1] - cum[i]
    if span <= 0:
        return i, 0.0
    return i, (target - cum[i]) / span


def lerp(a, b, f):
    return a + (b - a) * f


def point_at(coords, cum, target):
    i, f = locate(cum, target)
    (la, lo), (lb, lob) = coords[i], coords[i + 1]
    return lerp(la, lb, f), lerp(lo, lob, f)


def value_at(cum, values, target):
    """Linear interpolation of values (aligned with cum) at position target."""
    i, f = locate(cum, target)
    return lerp(values[i], values[i + 1], f)


def offset_point(lat, lon, north_mi, east_mi):
    dlat = north_mi / 69.0
    dlon = east_mi / (69.0 * max(0.2, math.cos(math.radians(lat))))
    return lat + dlat, lon + dlon


def simplify(coords, tolerance_deg):
    """Douglas-Peucker; returns the indices kept (first and last always kept)."""
    n = len(coords)
    if n < 3:
        return list(range(n))
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    tol2 = tolerance_deg ** 2
    while stack:
        start, end = stack.pop()
        (y1, x1), (y2, x2) = coords[start], coords[end]
        dx, dy = x2 - x1, y2 - y1
        norm = dx * dx + dy * dy
        best, best_i = -1.0, -1
        for i in range(start + 1, end):
            y, x = coords[i]
            if norm == 0:
                d2 = (x - x1) ** 2 + (y - y1) ** 2
            else:
                t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / norm))
                d2 = (x - x1 - t * dx) ** 2 + (y - y1 - t * dy) ** 2
            if d2 > best:
                best, best_i = d2, i
        if best > tol2:
            keep[best_i] = True
            stack.append((start, best_i))
            stack.append((best_i, end))
    return [i for i, k in enumerate(keep) if k]
