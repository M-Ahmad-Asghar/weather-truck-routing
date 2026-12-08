"""Band edges on both sides, for every condition, plus load rules and invalid input."""

import math

import pytest

from routing_app.risk.engine import classify_value, classify_wind
from routing_app.risk.policy import RAIN_BANDS_IN_HR, SNOW_BANDS_IN_HR, WIND_BANDS_MPH, Level

L, M, H, S, NT, U = (
    Level.LOW,
    Level.MODERATE,
    Level.HIGH,
    Level.SEVERE,
    Level.NO_TRAVEL,
    Level.UNKNOWN,
)


@pytest.mark.parametrize(
    ("mph", "expected"),
    [
        (0.0, L),
        (24.99, L),
        (25.0, M),
        (34.99, M),
        (35.0, H),
        (44.99, H),
        (45.0, S),
        (54.99, S),
        (55.0, NT),
        (90.0, NT),
    ],
)
def test_wind_bands(mph: float, expected: Level) -> None:
    assert classify_value(mph, WIND_BANDS_MPH) is expected


@pytest.mark.parametrize(
    ("in_hr", "expected"),
    [
        (0.0, L),
        (0.0999, L),
        (0.10, M),
        (0.2499, M),
        (0.25, H),
        (0.4999, H),
        (0.50, S),
        (1.00, S),
        (1.0001, NT),
        (3.0, NT),
    ],
)
def test_rain_bands(in_hr: float, expected: Level) -> None:
    assert classify_value(in_hr, RAIN_BANDS_IN_HR) is expected


@pytest.mark.parametrize(
    ("in_hr", "expected"),
    [
        (0.0, L),
        (0.499, L),
        (0.5, M),
        (0.999, M),
        (1.0, H),
        (1.999, H),
        (2.0, S),
        (3.0, S),
        (3.001, NT),
        (8.0, NT),
    ],
)
def test_snow_bands(in_hr: float, expected: Level) -> None:
    assert classify_value(in_hr, SNOW_BANDS_IN_HR) is expected


@pytest.mark.parametrize("bad", [None, math.nan, math.inf, -0.01])
def test_invalid_readings_are_unknown_never_low(bad: float | None) -> None:
    for bands in (WIND_BANDS_MPH, RAIN_BANDS_IN_HR, SNOW_BANDS_IN_HR):
        assert classify_value(bad, bands) is U


@pytest.mark.parametrize(
    ("mph", "load_lb", "expected", "adjusted"),
    [
        # >= 55 mph: No Travel for any load (band itself, no adjustment needed)
        (55.0, 0, NT, False),
        (55.0, 80_000, NT, False),
        # 45-54 mph: No Travel only when load > 30,000 lb
        (45.0, 30_000, S, False),
        (45.0, 30_001, NT, True),
        (54.99, 30_001, NT, True),
        (44.99, 30_001, H, False),  # below the 45 mph rule, above the 40k rule? load 30,001 no
        # 35-44 mph: Severe only when load > 40,000 lb
        (35.0, 40_000, H, False),
        (35.0, 40_001, S, True),
        (44.99, 40_001, S, True),
        (34.99, 40_001, M, False),
        # heavy load does not change low winds
        (20.0, 80_000, L, False),
    ],
)
def test_load_rules(mph: float, load_lb: int, expected: Level, adjusted: bool) -> None:
    assert classify_wind(mph, load_lb) == (expected, adjusted)


def test_load_rules_only_escalate() -> None:
    for mph in (0, 10, 25, 35, 45, 55, 70):
        light, _ = classify_wind(mph, 0)
        heavy, _ = classify_wind(mph, 80_000)
        order = [L, M, H, S, NT]
        assert order.index(heavy) >= order.index(light)


def test_unknown_wind_is_not_load_adjusted() -> None:
    assert classify_wind(None, 80_000) == (U, False)
