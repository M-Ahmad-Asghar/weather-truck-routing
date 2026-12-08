"""Pure risk engine: no I/O, no Django.

Pipeline per route:
  classify_checkpoint (per weather sample) -> attribute_miles (midpoint spans)
  -> compute_metrics -> recommend (eligibility gate + lexicographic ranking + explanation).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from .policy import (
    LEVEL_INDEX,
    LOAD_RULES,
    RAIN_BANDS_IN_HR,
    SNOW_BANDS_IN_HR,
    UNITS,
    WIND_BANDS_MPH,
    Band,
    Condition,
    Level,
)

# Float noise guard when comparing mileage and the average index in the ranking.
MILES_EPSILON = 0.05
INDEX_EPSILON = 1e-6


# ---------------------------------------------------------------- classification


def _is_valid(value: float | None) -> bool:
    return value is not None and math.isfinite(value) and value >= 0.0


def classify_value(value: float | None, bands: Sequence[Band]) -> Level:
    """Band lookup for one raw reading. Missing, NaN or negative -> UNKNOWN."""
    if value is None or not _is_valid(value):
        return Level.UNKNOWN
    for band in bands:
        if band.contains(value):
            return band.level
    return Level.UNKNOWN  # unreachable with a complete band table


def classify_wind(mph: float | None, load_lb: float) -> tuple[Level, bool]:
    """Wind band plus the load rules. Returns (level, load_adjusted)."""
    base = classify_value(mph, WIND_BANDS_MPH)
    if base is Level.UNKNOWN or mph is None:
        return base, False
    level: Level = base
    adjusted = False
    for rule in LOAD_RULES:
        applies = rule.min_mph <= mph < rule.max_mph and load_lb > rule.load_over_lb
        if applies and LEVEL_INDEX[rule.level] > LEVEL_INDEX[level]:
            level, adjusted = rule.level, True
    return level, adjusted


def worst(levels: Sequence[Level]) -> Level:
    """Worst known level; UNKNOWN only if nothing is known."""
    known = [lv for lv in levels if lv is not Level.UNKNOWN]
    if not known:
        return Level.UNKNOWN
    return max(known, key=LEVEL_INDEX.__getitem__)


@dataclass(frozen=True, slots=True)
class WeatherSample:
    """Forecast values at one point and hour. None = not available."""

    wind_mph: float | None
    gust_mph: float | None
    rain_in_hr: float | None
    snow_in_hr: float | None


@dataclass(frozen=True, slots=True)
class Driver:
    condition: Condition
    value: float
    unit: str
    level: Level
    load_adjusted: bool = False


@dataclass(frozen=True, slots=True)
class CheckpointRisk:
    level: Level
    drivers: tuple[Driver, ...]  # every condition that reaches `level` (ties kept)
    missing: tuple[Condition, ...] = ()
    known_floor: Level | None = None  # worst known level when `level` is UNKNOWN


def classify_checkpoint(sample: WeatherSample, load_lb: float) -> CheckpointRisk:
    """Checkpoint level = worst of wind (sustained/gust, load-adjusted), rain and snow.

    If any condition is missing the checkpoint is UNKNOWN (never Low), unless a known
    condition already reaches NO_TRAVEL, which nothing missing could make worse.
    """
    readings: list[tuple[Condition, float | None, Level, bool]] = []
    for condition, value in (
        (Condition.WIND_SUSTAINED, sample.wind_mph),
        (Condition.WIND_GUST, sample.gust_mph),
    ):
        level, adjusted = classify_wind(value, load_lb)
        readings.append((condition, value, level, adjusted))
    for condition, value, bands in (
        (Condition.RAIN, sample.rain_in_hr, RAIN_BANDS_IN_HR),
        (Condition.SNOW, sample.snow_in_hr, SNOW_BANDS_IN_HR),
    ):
        readings.append((condition, value, classify_value(value, bands), False))

    missing = tuple(cond for cond, _, level, _ in readings if level is Level.UNKNOWN)
    known_worst = worst([level for _, _, level, _ in readings])

    def drivers_at(target: Level) -> tuple[Driver, ...]:
        return tuple(
            Driver(cond, float(value), UNITS[cond], level, adjusted)
            for cond, value, level, adjusted in readings
            if level is target and value is not None
        )

    if not missing:
        return CheckpointRisk(known_worst, drivers_at(known_worst))
    if known_worst is Level.NO_TRAVEL:
        return CheckpointRisk(Level.NO_TRAVEL, drivers_at(Level.NO_TRAVEL), missing)
    floor = None if known_worst is Level.UNKNOWN else known_worst
    return CheckpointRisk(Level.UNKNOWN, (), missing, floor)


# ---------------------------------------------------------------- distance attribution


def attribute_miles(positions_mi: Sequence[float], route_mi: float) -> list[float]:
    """Miles owned by each checkpoint.

    Checkpoint i owns the stretch from the midpoint with its previous checkpoint to the
    midpoint with its next one; the first starts at mile 0 and the last ends at route_mi.
    Every mile belongs to exactly one checkpoint, so sum(result) == route_mi.
    Positions must be ascending and within [0, route_mi].
    """
    n = len(positions_mi)
    if n == 0:
        return []
    if route_mi < 0 or not math.isfinite(route_mi):
        raise ValueError("route_mi must be a finite, non-negative number")
    if any(b < a for a, b in itertools.pairwise(positions_mi)):
        raise ValueError("checkpoint positions must be ascending")
    if positions_mi[0] < 0 or positions_mi[-1] > route_mi + 1e-9:
        raise ValueError("checkpoint positions must lie on the route")

    bounds = [0.0]
    bounds += [(a + b) / 2.0 for a, b in itertools.pairwise(positions_mi)]
    bounds.append(route_mi)
    return [bounds[i + 1] - bounds[i] for i in range(n)]


# ---------------------------------------------------------------- route metrics


@dataclass(frozen=True, slots=True)
class RouteMetrics:
    total_mi: float
    drive_s: float
    miles_by_level: dict[Level, float]
    avg_index: float | None  # distance-weighted over known miles; None if nothing known

    @property
    def no_travel_mi(self) -> float:
        return self.miles_by_level[Level.NO_TRAVEL]

    @property
    def severe_mi(self) -> float:
        return self.miles_by_level[Level.SEVERE]

    @property
    def high_mi(self) -> float:
        return self.miles_by_level[Level.HIGH]

    @property
    def unknown_mi(self) -> float:
        return self.miles_by_level[Level.UNKNOWN]

    @property
    def known_mi(self) -> float:
        return self.total_mi - self.unknown_mi

    @property
    def eligible(self) -> bool:
        return self.no_travel_mi <= MILES_EPSILON

    @property
    def complete(self) -> bool:
        return self.unknown_mi <= MILES_EPSILON

    @property
    def coverage(self) -> float:
        return 1.0 if self.total_mi == 0 else self.known_mi / self.total_mi


def compute_metrics(
    levels: Sequence[Level], spans_mi: Sequence[float], drive_s: float
) -> RouteMetrics:
    if len(levels) != len(spans_mi):
        raise ValueError("levels and spans must have the same length")
    miles = {level: 0.0 for level in Level}
    for level, span in zip(levels, spans_mi, strict=True):
        miles[level] += span
    total = sum(spans_mi)
    known = total - miles[Level.UNKNOWN]
    avg = (
        sum(LEVEL_INDEX[lv] * mi for lv, mi in miles.items() if lv is not Level.UNKNOWN) / known
        if known > MILES_EPSILON
        else None
    )
    return RouteMetrics(total_mi=total, drive_s=drive_s, miles_by_level=miles, avg_index=avg)


# ---------------------------------------------------------------- recommendation


class RecommendationState(StrEnum):
    PREFERRED = "PREFERRED"  # best eligible, fully evaluated route
    PROVISIONAL = "PROVISIONAL"  # best eligible route, but every eligible route has gaps
    NO_ELIGIBLE_ROUTE = "NO_ELIGIBLE_ROUTE"  # every route crosses No Travel conditions
    NO_ROUTES = "NO_ROUTES"


@dataclass(frozen=True, slots=True)
class RouteCandidate:
    route_id: str  # "A", "B", "C" in provider order
    metrics: RouteMetrics


@dataclass(frozen=True, slots=True)
class Recommendation:
    state: RecommendationState
    route_id: str | None
    ranking: tuple[str, ...]  # all route ids, best first (ineligible last)
    sentence: str
    reasons: tuple[str, ...] = field(default_factory=tuple)


def _fmt_mi(value: float) -> str:
    return f"{value:,.0f} mi" if value >= 10 else f"{value:.1f} mi".replace(".0 mi", " mi")


def _fmt_duration(seconds: float) -> str:
    minutes = round(abs(seconds) / 60)
    hours, mins = divmod(minutes, 60)
    if hours and mins:
        return f"{hours} h {mins} min"
    return f"{hours} h" if hours else f"{mins} min"


def _sort_key(c: RouteCandidate, order: int) -> tuple[float, float, float, float, int]:
    m = c.metrics
    avg = m.avg_index if m.avg_index is not None else math.inf
    return (
        round(m.severe_mi / MILES_EPSILON) * MILES_EPSILON,
        round(m.high_mi / MILES_EPSILON) * MILES_EPSILON,
        round(avg, 6),
        round(m.drive_s),
        order,
    )


def _compare(winner: RouteCandidate, other: RouteCandidate) -> str:
    """Why `winner` ranks above `other`: the first metric where they actually differ."""
    w, o = winner.metrics, other.metrics
    if not o.eligible:
        return (
            f"Route {other.route_id} is excluded: "
            f"{_fmt_mi(o.no_travel_mi)} of No Travel conditions."
        )
    if w.complete and not o.complete:
        return (
            f"Route {other.route_id} has {_fmt_mi(o.unknown_mi)} without forecast data, "
            "so it ranks after fully evaluated routes."
        )
    if abs(w.severe_mi - o.severe_mi) > MILES_EPSILON:
        return (
            f"Fewer severe miles than Route {other.route_id} "
            f"({_fmt_mi(w.severe_mi)} vs {_fmt_mi(o.severe_mi)})."
        )
    if abs(w.high_mi - o.high_mi) > MILES_EPSILON:
        return (
            f"Same severe miles as Route {other.route_id}, but fewer high-risk miles "
            f"({_fmt_mi(w.high_mi)} vs {_fmt_mi(o.high_mi)})."
        )
    wa, oa = w.avg_index, o.avg_index
    if wa is not None and oa is not None and abs(wa - oa) > INDEX_EPSILON:
        return (
            f"Same severe and high miles as Route {other.route_id}, but a lower average "
            f"risk index ({wa:.2f} vs {oa:.2f})."
        )
    if round(w.drive_s) != round(o.drive_s):
        return (
            f"Same risk profile as Route {other.route_id}, and "
            f"{_fmt_duration(o.drive_s - w.drive_s)} shorter."
        )
    return f"Tied with Route {other.route_id} on every metric; listed first by provider order."


def recommend(candidates: Sequence[RouteCandidate]) -> Recommendation:
    """Eligibility gate, then lexicographic ranking.

    1. Any No Travel mile makes a route ineligible (never recommended).
    2. Fully evaluated routes rank before routes with unknown miles.
    3. Then: fewest severe miles, fewest high miles, lowest average risk index,
       shortest drive time, provider order.
    """
    if not candidates:
        return Recommendation(
            RecommendationState.NO_ROUTES, None, (), "No routes were returned for this trip."
        )

    order = {c.route_id: i for i, c in enumerate(candidates)}
    eligible = [c for c in candidates if c.metrics.eligible]
    ineligible = [c for c in candidates if not c.metrics.eligible]
    ineligible.sort(key=lambda c: (c.metrics.no_travel_mi, order[c.route_id]))

    if not eligible:
        detail = ", ".join(f"{c.route_id} {_fmt_mi(c.metrics.no_travel_mi)}" for c in ineligible)
        return Recommendation(
            RecommendationState.NO_ELIGIBLE_ROUTE,
            None,
            tuple(c.route_id for c in ineligible),
            "No route meets the weather rules for this departure time: every route crosses "
            f"No Travel conditions ({detail}).",
        )

    complete = sorted(
        (c for c in eligible if c.metrics.complete), key=lambda c: _sort_key(c, order[c.route_id])
    )
    partial = sorted(
        (c for c in eligible if not c.metrics.complete),
        key=lambda c: _sort_key(c, order[c.route_id]),
    )
    ranked = complete + partial
    winner = ranked[0]
    state = RecommendationState.PREFERRED if complete else RecommendationState.PROVISIONAL

    reasons = tuple(_compare(winner, other) for other in ranked[1:] + ineligible)
    m = winner.metrics
    headline = (
        f"Route {winner.route_id}: {_fmt_mi(m.severe_mi)} severe, {_fmt_mi(m.high_mi)} high-risk"
    )
    if state is RecommendationState.PROVISIONAL:
        headline += (
            f"; provisional because {_fmt_mi(m.unknown_mi)} of this route has no forecast data"
        )
    sentence = headline + "."
    if reasons:
        sentence += " " + reasons[0]
    # The trade-off a dispatcher cares about: time given up versus the fastest option.
    fastest = min(candidates, key=lambda c: (round(c.metrics.drive_s), order[c.route_id]))
    if round(fastest.metrics.drive_s) < round(m.drive_s):
        sentence += (
            f" It is {_fmt_duration(m.drive_s - fastest.metrics.drive_s)} longer than "
            f"the fastest route, Route {fastest.route_id}."
        )

    return Recommendation(
        state,
        winner.route_id,
        tuple(c.route_id for c in ranked + ineligible),
        sentence,
        reasons,
    )
