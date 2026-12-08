"""Corridor grid for the weather field.

Square-ish cells (equal miles on both sides at the corridor's mean latitude) are kept when
their centre lies within the buffer of any route. The cell size grows until the union of
the corridors fits the cell budget, so the weather-call cost per plan stays bounded.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .line import METERS_PER_MILE, LatLon, cumulative_m

MAX_CELLS = 200
MIN_CELL_MI = 12.0
BUFFER_MI = 25.0
MILES_PER_DEG_LAT = 69.05


@dataclass(frozen=True, slots=True)
class Cell:
    id: int
    center: LatLon
    south: float
    west: float
    north: float
    east: float

    def ring(self) -> list[list[float]]:
        """GeoJSON polygon ring ([lon, lat] pairs, closed)."""
        return [
            [self.west, self.south],
            [self.east, self.south],
            [self.east, self.north],
            [self.west, self.north],
            [self.west, self.south],
        ]


@dataclass(frozen=True, slots=True)
class Grid:
    cell_mi: float
    buffer_mi: float
    cells: tuple[Cell, ...]


def _resample(points: Sequence[LatLon], step_mi: float) -> list[LatLon]:
    """Points every `step_mi` along a polyline (plus both ends)."""
    if len(points) < 2:
        return list(points)
    cum = cumulative_m(points)
    step_m = step_mi * METERS_PER_MILE
    out = [points[0]]
    target, i = step_m, 0
    while target < cum[-1]:
        while cum[i + 1] < target:
            i += 1
        span = cum[i + 1] - cum[i]
        t = 0.0 if span == 0 else (target - cum[i]) / span
        (la0, lo0), (la1, lo1) = points[i], points[i + 1]
        out.append((la0 + (la1 - la0) * t, lo0 + (lo1 - lo0) * t))
        target += step_m
    out.append(points[-1])
    return out


def _cells_for(
    samples: Sequence[LatLon], cell_mi: float, buffer_mi: float, mean_lat: float
) -> list[Cell]:
    deg_lat = cell_mi / MILES_PER_DEG_LAT
    mi_per_deg_lon = MILES_PER_DEG_LAT * math.cos(math.radians(mean_lat))
    deg_lon = cell_mi / mi_per_deg_lon
    reach = buffer_mi + cell_mi  # candidate window around each sample

    candidates: set[tuple[int, int]] = set()
    for lat, lon in samples:
        r0 = math.floor((lat - reach / MILES_PER_DEG_LAT) / deg_lat)
        r1 = math.floor((lat + reach / MILES_PER_DEG_LAT) / deg_lat)
        c0 = math.floor((lon - reach / mi_per_deg_lon) / deg_lon)
        c1 = math.floor((lon + reach / mi_per_deg_lon) / deg_lon)
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                candidates.add((r, c))

    kept: list[tuple[int, int]] = []
    for r, c in candidates:
        clat, clon = (r + 0.5) * deg_lat, (c + 0.5) * deg_lon
        for lat, lon in samples:
            dy = (clat - lat) * MILES_PER_DEG_LAT
            dx = (clon - lon) * mi_per_deg_lon
            if dx * dx + dy * dy <= buffer_mi * buffer_mi:
                kept.append((r, c))
                break

    kept.sort()
    return [
        Cell(
            id=i,
            center=((r + 0.5) * deg_lat, (c + 0.5) * deg_lon),
            south=r * deg_lat,
            west=c * deg_lon,
            north=(r + 1) * deg_lat,
            east=(c + 1) * deg_lon,
        )
        for i, (r, c) in enumerate(kept)
    ]


def corridor_grid(
    routes: Sequence[Sequence[LatLon]],
    max_cells: int = MAX_CELLS,
    min_cell_mi: float = MIN_CELL_MI,
    buffer_mi: float = BUFFER_MI,
) -> Grid:
    """Cells covering the union of the routes' corridors, within the cell budget."""
    routes = [r for r in routes if len(r) >= 2]
    if not routes:
        return Grid(min_cell_mi, buffer_mi, ())
    all_points = [p for r in routes for p in r]
    mean_lat = sum(p[0] for p in all_points) / len(all_points)

    cell_mi = min_cell_mi
    for _ in range(40):
        # The buffer always covers at least a cell's half-diagonal, so every
        # route point falls inside a kept cell.
        buf = max(buffer_mi, cell_mi * 0.75)
        samples = [p for r in routes for p in _resample(r, cell_mi / 3)]
        cells = _cells_for(samples, cell_mi, buf, mean_lat)
        if len(cells) <= max_cells:
            return Grid(cell_mi, buf, tuple(cells))
        cell_mi *= 1.15
    raise RuntimeError("could not fit the corridor into the cell budget")
