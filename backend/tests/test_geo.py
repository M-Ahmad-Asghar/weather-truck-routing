"""Distance axis, ETA interpolation, checkpoints, simplification and the corridor grid."""

import itertools
from datetime import UTC, datetime, timedelta

import pytest

from routing_app.geo.checkpoints import (
    MAX_CHECKPOINTS_PER_ROUTE,
    checkpoint_miles,
    place_checkpoints,
)
from routing_app.geo.grid import corridor_grid
from routing_app.geo.line import (
    METERS_PER_MILE,
    ProgressPoint,
    build_axis,
    cumulative_m,
    haversine_m,
    simplify,
)

DENVER = (39.7392, -104.9903)
SLC = (40.7608, -111.8910)


def test_haversine_denver_to_salt_lake_city() -> None:
    miles = haversine_m(DENVER, SLC) / METERS_PER_MILE
    assert miles == pytest.approx(371, abs=3)


def test_cumulative_distance_is_monotonic() -> None:
    cum = cumulative_m([(0, 0), (0, 1), (0, 2), (1, 2)])
    assert cum[0] == 0
    assert all(b > a for a, b in itertools.pairwise(cum))


def straight_points(n: int = 3) -> list[tuple[float, float]]:
    return [(0.0, i * 0.01) for i in range(n)]


def test_eta_uses_provider_segment_times_not_distance_fraction() -> None:
    """Second half is twice as slow: ETA at 75% distance must be 2/3 of total time
    (200 of 300 s), not 75% of it (225 s)."""
    axis = build_axis(
        straight_points(),
        [ProgressPoint(0, 0, 0), ProgressPoint(1, 1000, 100), ProgressPoint(2, 2000, 300)],
    )
    assert axis.length_m == 2000
    assert axis.duration_s == 300
    assert axis.time_at(1500) == pytest.approx(200)
    assert axis.time_at(500) == pytest.approx(50)


def test_axis_is_rescaled_to_provider_distances() -> None:
    pts = straight_points()
    raw_total = cumulative_m(pts)[-1]
    axis = build_axis(pts, [ProgressPoint(0, 0, 0), ProgressPoint(2, raw_total * 1.1, 60)])
    assert axis.distance_m[1] == pytest.approx(raw_total * 1.1 / 2, rel=1e-6)
    assert axis.length_m == pytest.approx(raw_total * 1.1)


def test_axis_fills_missing_end_anchor_from_route_summary() -> None:
    axis = build_axis(straight_points(), [ProgressPoint(0, 0, 0)], total_m=2222, total_s=99)
    assert axis.length_m == 2222
    assert axis.duration_s == 99


def test_axis_rejects_degenerate_route() -> None:
    with pytest.raises(ValueError):
        build_axis([(0, 0)], [])


def test_point_at_distance_interpolates_and_clamps() -> None:
    axis = build_axis(straight_points(), [ProgressPoint(0, 0, 0), ProgressPoint(2, 2000, 10)])
    lat, lon = axis.point_at(1000)
    assert lat == pytest.approx(0)
    assert lon == pytest.approx(0.01)
    assert axis.point_at(-5) == (0.0, 0.0)
    assert axis.point_at(10_000)[1] == pytest.approx(0.02)


@pytest.mark.parametrize(
    ("route_mi", "interval", "expected"),
    [
        (60, 25, [0, 25, 50, 60]),
        (50, 25, [0, 25, 50]),
        (49.999999, 25, [0, 25, 49.999999]),
        (7, 10, [0, 7]),
        (0, 25, [0]),
    ],
)
def test_checkpoint_miles(route_mi: float, interval: float, expected: list[float]) -> None:
    assert checkpoint_miles(route_mi, interval) == pytest.approx(expected)


def test_checkpoint_count_is_capped_but_still_reaches_destination() -> None:
    miles = checkpoint_miles(2_500, 10)
    assert len(miles) == MAX_CHECKPOINTS_PER_ROUTE
    assert miles[0] == 0
    assert miles[-1] == 2_500


def test_place_checkpoints_sets_eta_from_departure() -> None:
    pts = [(0.0, i * 0.5) for i in range(5)]  # about 138 mi along the equator
    total = cumulative_m(pts)[-1]
    axis = build_axis(pts, [ProgressPoint(0, 0, 0), ProgressPoint(4, total, 7200)])
    departure = datetime(2026, 12, 9, 13, 0, tzinfo=UTC)
    cps = place_checkpoints(axis, 25, departure)
    assert cps[0].mile == 0 and cps[0].eta == departure
    assert cps[-1].mile == pytest.approx(total / METERS_PER_MILE)
    assert cps[-1].eta == departure + timedelta(hours=2)
    assert [c.index for c in cps] == list(range(len(cps)))


def test_place_checkpoints_requires_aware_departure() -> None:
    axis = build_axis(straight_points(), [])
    with pytest.raises(ValueError):
        place_checkpoints(axis, 25, datetime(2026, 12, 9, 13, 0))


def test_simplify_drops_collinear_points_and_keeps_corners() -> None:
    line = [(0.0, i * 0.01) for i in range(10)] + [(i * 0.01, 0.09) for i in range(1, 10)]
    out = simplify(line, tolerance_deg=0.0001)
    assert out == [line[0], (0.0, 0.09), line[-1]]


# ---------------------------------------------------------------- grid

DENVER_SLC_I80 = [
    DENVER,
    (41.14, -104.82),
    (41.31, -105.59),
    (41.79, -107.24),
    (41.59, -109.2),
    SLC,
]
DENVER_SLC_I70 = [
    DENVER,
    (39.55, -107.32),
    (39.06, -108.55),
    (38.99, -110.16),
    (39.6, -110.81),
    SLC,
]


def test_grid_respects_budget_and_covers_every_route_point() -> None:
    grid = corridor_grid([DENVER_SLC_I80, DENVER_SLC_I70], max_cells=200)
    assert 0 < len(grid.cells) <= 200
    for lat, lon in DENVER_SLC_I80 + DENVER_SLC_I70:
        assert any(c.south <= lat <= c.north and c.west <= lon <= c.east for c in grid.cells)


def test_grid_cells_grow_when_budget_is_small() -> None:
    small = corridor_grid([DENVER_SLC_I80], max_cells=40)
    large = corridor_grid([DENVER_SLC_I80], max_cells=400)
    assert len(small.cells) <= 40
    assert small.cell_mi > large.cell_mi


def test_grid_cells_are_unique_polygons() -> None:
    grid = corridor_grid([DENVER_SLC_I70])
    keys = {(round(c.south, 6), round(c.west, 6)) for c in grid.cells}
    assert len(keys) == len(grid.cells)
    ring = grid.cells[0].ring()
    assert ring[0] == ring[-1] and len(ring) == 5


def test_empty_grid_for_no_routes() -> None:
    assert corridor_grid([]).cells == ()
