"""Polyline geometry: distances, a distance/time axis anchored to the routing provider,
point-at-distance, and display simplification.

Coordinates are (lat, lon) tuples in degrees. Distances are metres internally.
"""

from __future__ import annotations

import bisect
import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass

EARTH_RADIUS_M = 6_371_008.8
METERS_PER_MILE = 1609.344

LatLon = tuple[float, float]


def haversine_m(a: LatLon, b: LatLon) -> float:
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


def cumulative_m(points: Sequence[LatLon]) -> list[float]:
    out = [0.0]
    for a, b in itertools.pairwise(points):
        out.append(out[-1] + haversine_m(a, b))
    return out


@dataclass(frozen=True, slots=True)
class ProgressPoint:
    """One entry of TomTom's `progress` array (extendedRouteRepresentation)."""

    point_index: int
    distance_m: float
    travel_time_s: float


@dataclass(frozen=True, slots=True)
class RouteAxis:
    """Distance and elapsed drive time at every polyline point."""

    points: tuple[LatLon, ...]
    distance_m: tuple[float, ...]
    time_s: tuple[float, ...]

    @property
    def length_m(self) -> float:
        return self.distance_m[-1]

    @property
    def duration_s(self) -> float:
        return self.time_s[-1]

    def time_at(self, d_m: float) -> float:
        """Elapsed drive time at distance d_m (linear between axis points)."""
        return _interp(self.distance_m, self.time_s, d_m)

    def point_at(self, d_m: float) -> LatLon:
        d = min(max(d_m, 0.0), self.length_m)
        i = bisect.bisect_right(self.distance_m, d) - 1
        i = min(max(i, 0), len(self.points) - 2)
        d0, d1 = self.distance_m[i], self.distance_m[i + 1]
        t = 0.0 if d1 <= d0 else (d - d0) / (d1 - d0)
        (la0, lo0), (la1, lo1) = self.points[i], self.points[i + 1]
        return (la0 + (la1 - la0) * t, lo0 + (lo1 - lo0) * t)


def _interp(xs: Sequence[float], ys: Sequence[float], x: float) -> float:
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    i = bisect.bisect_right(xs, x) - 1
    x0, x1 = xs[i], xs[i + 1]
    if x1 <= x0:
        return ys[i]
    return ys[i] + (ys[i + 1] - ys[i]) * (x - x0) / (x1 - x0)


def build_axis(
    points: Sequence[LatLon],
    progress: Sequence[ProgressPoint],
    total_m: float | None = None,
    total_s: float | None = None,
) -> RouteAxis:
    """Distance/time at every point, anchored to the provider's progress values.

    Between two progress anchors, our haversine distances are rescaled so the anchor
    distances match the provider exactly, and drive time is interpolated by distance.
    ETAs therefore come from the provider's per-segment travel times, never from
    total-time x distance fraction.
    """
    if len(points) < 2:
        raise ValueError("a route needs at least two points")
    raw = cumulative_m(points)
    last = len(points) - 1

    anchors = {p.point_index: p for p in progress if 0 <= p.point_index <= last}
    anchors.setdefault(0, ProgressPoint(0, 0.0, 0.0))
    if last not in anchors:
        end_m = total_m if total_m is not None else raw[-1]
        end_s = total_s if total_s is not None else max(p.travel_time_s for p in anchors.values())
        anchors[last] = ProgressPoint(last, end_m, end_s)
    idx = sorted(anchors)

    dist = [0.0] * len(points)
    time = [0.0] * len(points)
    for a, b in itertools.pairwise(idx):
        pa, pb = anchors[a], anchors[b]
        raw_span = raw[b] - raw[a]
        dist_span = pb.distance_m - pa.distance_m
        for k in range(a, b + 1):
            frac = (raw[k] - raw[a]) / raw_span if raw_span > 0 else 0.0
            dist[k] = pa.distance_m + frac * dist_span
            time[k] = pa.travel_time_s + frac * (pb.travel_time_s - pa.travel_time_s)
    # Monotonic guard against provider rounding.
    for k in range(1, len(points)):
        dist[k] = max(dist[k], dist[k - 1])
        time[k] = max(time[k], time[k - 1])
    return RouteAxis(tuple(points), tuple(dist), tuple(time))


def simplify(points: Sequence[LatLon], tolerance_deg: float = 0.0008) -> list[LatLon]:
    """Douglas-Peucker for display only (calculations always use full geometry)."""
    n = len(points)
    if n <= 2:
        return list(points)
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        start, end = stack.pop()
        (ay, ax), (by, bx) = points[start], points[end]
        dx, dy = bx - ax, by - ay
        norm = math.hypot(dx, dy)
        best_d, best_i = -1.0, -1
        for i in range(start + 1, end):
            py, px = points[i]
            if norm == 0:
                d = math.hypot(px - ax, py - ay)
            else:
                d = abs(dy * px - dx * py + bx * ay - by * ax) / norm
            if d > best_d:
                best_d, best_i = d, i
        if best_d > tolerance_deg and best_i > 0:
            keep[best_i] = True
            stack.append((start, best_i))
            stack.append((best_i, end))
    return [p for p, k in zip(points, keep, strict=True) if k]
