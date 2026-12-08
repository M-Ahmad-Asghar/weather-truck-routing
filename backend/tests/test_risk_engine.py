"""Checkpoint classification, mile attribution, metrics and the recommendation."""

import pytest

from routing_app.risk.engine import (
    RecommendationState,
    RouteCandidate,
    WeatherSample,
    attribute_miles,
    classify_checkpoint,
    compute_metrics,
    recommend,
)
from routing_app.risk.policy import Condition, Level

L, M, H, S, NT, U = (
    Level.LOW,
    Level.MODERATE,
    Level.HIGH,
    Level.SEVERE,
    Level.NO_TRAVEL,
    Level.UNKNOWN,
)
CALM = WeatherSample(wind_mph=5, gust_mph=10, rain_in_hr=0, snow_in_hr=0)


# ---------------------------------------------------------------- checkpoint


def test_checkpoint_takes_the_worst_condition_and_names_its_driver() -> None:
    risk = classify_checkpoint(
        WeatherSample(wind_mph=20, gust_mph=30, rain_in_hr=0.31, snow_in_hr=0.2), load_lb=38_000
    )
    assert risk.level is H
    assert [d.condition for d in risk.drivers] == [Condition.RAIN]
    assert risk.drivers[0].value == pytest.approx(0.31)
    assert risk.drivers[0].unit == "in/hr"


def test_gust_drives_wind_level_when_worse_than_sustained() -> None:
    risk = classify_checkpoint(
        WeatherSample(wind_mph=22, gust_mph=47, rain_in_hr=0, snow_in_hr=0), load_lb=20_000
    )
    assert risk.level is S
    assert [d.condition for d in risk.drivers] == [Condition.WIND_GUST]


def test_ties_keep_every_driver() -> None:
    risk = classify_checkpoint(
        WeatherSample(wind_mph=10, gust_mph=47, rain_in_hr=0.62, snow_in_hr=0), load_lb=0
    )
    assert risk.level is S
    assert {d.condition for d in risk.drivers} == {Condition.WIND_GUST, Condition.RAIN}


def test_load_adjusted_driver_is_flagged() -> None:
    risk = classify_checkpoint(
        WeatherSample(wind_mph=38, gust_mph=40, rain_in_hr=0, snow_in_hr=0), load_lb=42_000
    )
    assert risk.level is S
    assert all(d.load_adjusted for d in risk.drivers)


def test_missing_condition_makes_checkpoint_unknown_not_low() -> None:
    risk = classify_checkpoint(
        WeatherSample(wind_mph=5, gust_mph=8, rain_in_hr=None, snow_in_hr=0), load_lb=10_000
    )
    assert risk.level is U
    assert risk.missing == (Condition.RAIN,)
    assert risk.known_floor is L


def test_all_missing_is_unknown_without_floor() -> None:
    risk = classify_checkpoint(WeatherSample(None, None, None, None), load_lb=10_000)
    assert risk.level is U
    assert risk.known_floor is None
    assert len(risk.missing) == 4


def test_known_no_travel_wins_over_missing_data() -> None:
    risk = classify_checkpoint(
        WeatherSample(wind_mph=None, gust_mph=None, rain_in_hr=1.4, snow_in_hr=None), load_lb=0
    )
    assert risk.level is NT
    assert risk.drivers[0].condition is Condition.RAIN


# ---------------------------------------------------------------- attribution


@pytest.mark.parametrize("interval", [10, 25, 50])
@pytest.mark.parametrize("route_mi", [0.0, 7.3, 49.9, 538.4, 1234.56])
def test_attribution_conserves_route_length(interval: int, route_mi: float) -> None:
    positions = [float(m) for m in range(0, int(route_mi) + 1, interval)]
    if positions[-1] != route_mi:
        positions.append(route_mi)
    spans = attribute_miles(positions, route_mi)
    assert len(spans) == len(positions)
    assert sum(spans) == pytest.approx(route_mi, abs=1e-9)
    assert all(span >= 0 for span in spans)


def test_attribution_uses_midpoints() -> None:
    assert attribute_miles([0, 25, 50, 60], 60) == [12.5, 25.0, 17.5, 5.0]


def test_single_checkpoint_owns_the_whole_route() -> None:
    assert attribute_miles([0.0], 12.0) == [12.0]


def test_destination_on_a_sample_point_is_not_double_counted() -> None:
    spans = attribute_miles([0, 25, 50, 50], 50)
    assert sum(spans) == pytest.approx(50)


def test_attribution_rejects_bad_input() -> None:
    with pytest.raises(ValueError):
        attribute_miles([0, 30, 20], 50)
    with pytest.raises(ValueError):
        attribute_miles([0, 60], 50)
    with pytest.raises(ValueError):
        attribute_miles([0], -1)
    assert attribute_miles([], 10) == []


# ---------------------------------------------------------------- metrics


def test_metrics_are_distance_weighted_and_exclude_unknown_from_average() -> None:
    metrics = compute_metrics([L, S, U, H], [10.0, 20.0, 30.0, 40.0], drive_s=3600)
    assert metrics.total_mi == pytest.approx(100)
    assert metrics.severe_mi == pytest.approx(20)
    assert metrics.unknown_mi == pytest.approx(30)
    assert metrics.known_mi == pytest.approx(70)
    # (0*10 + 3*20 + 2*40) / 70
    assert metrics.avg_index == pytest.approx(140 / 70)
    assert metrics.coverage == pytest.approx(0.7)
    assert metrics.eligible and not metrics.complete


def test_all_unknown_has_no_average() -> None:
    metrics = compute_metrics([U, U], [5.0, 5.0], drive_s=600)
    assert metrics.avg_index is None
    assert metrics.coverage == 0


def test_any_no_travel_mile_makes_route_ineligible() -> None:
    assert not compute_metrics([L, NT], [99.0, 1.0], 0).eligible


# ---------------------------------------------------------------- recommendation


def route(
    route_id: str,
    *,
    severe: float = 0,
    high: float = 0,
    moderate: float = 0,
    no_travel: float = 0,
    unknown: float = 0,
    total: float = 500,
    drive_h: float = 8,
) -> RouteCandidate:
    low = total - severe - high - moderate - no_travel - unknown
    levels = [L, M, H, S, NT, U]
    spans = [low, moderate, high, severe, no_travel, unknown]
    return RouteCandidate(route_id, compute_metrics(levels, spans, drive_h * 3600))


def test_fewest_severe_miles_wins_even_if_slower() -> None:
    rec = recommend(
        [
            route("A", severe=18, high=46, drive_h=8.33),
            route("B", high=18, drive_h=8.87),
            route("C", high=25, drive_h=9.08),
        ]
    )
    assert rec.state is RecommendationState.PREFERRED
    assert rec.route_id == "B"
    assert rec.ranking == ("B", "C", "A")
    assert rec.reasons == (
        "Same severe miles as Route C, but fewer high-risk miles (18 mi vs 25 mi).",
        "Fewer severe miles than Route A (0 mi vs 18 mi).",
    )
    assert rec.sentence == (
        "Route B: 0 mi severe, 18 mi high-risk. "
        "Same severe miles as Route C, but fewer high-risk miles (18 mi vs 25 mi). "
        "It is 32 min longer than the fastest route, Route A."
    )


def test_no_travel_gate_beats_fewer_severe_miles() -> None:
    """Review counter-example: A has 0 severe but 20 No Travel miles."""
    rec = recommend([route("A", no_travel=20, high=10), route("B", severe=15, high=30)])
    assert rec.route_id == "B"
    assert any("Route A is excluded" in r for r in rec.reasons)


def test_all_no_travel_returns_no_eligible_route() -> None:
    rec = recommend([route("A", no_travel=5), route("B", no_travel=30)])
    assert rec.state is RecommendationState.NO_ELIGIBLE_ROUTE
    assert rec.route_id is None
    assert "No route meets the weather rules" in rec.sentence


def test_complete_routes_rank_before_routes_with_unknown_miles() -> None:
    rec = recommend([route("A", unknown=40), route("B", high=30)])
    assert rec.route_id == "B"
    assert rec.state is RecommendationState.PREFERRED
    assert "without forecast data" in rec.reasons[0]


def test_only_incomplete_routes_gives_provisional() -> None:
    rec = recommend([route("A", unknown=40, high=5), route("B", unknown=10, high=20)])
    assert rec.state is RecommendationState.PROVISIONAL
    assert rec.route_id == "A"
    assert "provisional" in rec.sentence


def test_tie_break_order_high_then_average_then_time() -> None:
    assert recommend([route("A", high=10), route("B", high=5)]).route_id == "B"
    assert recommend([route("A", moderate=50), route("B", moderate=10)]).route_id == "B"
    assert recommend([route("A", drive_h=9), route("B", drive_h=8)]).route_id == "B"


def test_full_tie_is_stable_and_says_so() -> None:
    rec = recommend([route("A"), route("B")])
    assert rec.route_id == "A"
    assert "Tied with Route B" in rec.reasons[0]


def test_no_routes() -> None:
    assert recommend([]).state is RecommendationState.NO_ROUTES


def test_explanation_mentions_extra_time_when_winner_is_slower() -> None:
    rec = recommend([route("A", severe=18, drive_h=8 + 20 / 60), route("B", drive_h=8 + 52 / 60)])
    assert rec.route_id == "B"
    assert "Fewer severe miles than Route A (0 mi vs 18 mi)" in rec.sentence
    assert "32 min longer than the fastest route, Route A." in rec.sentence


def test_load_weight_alone_can_flip_the_recommendation() -> None:
    """Same weather, different payload -> different pick (the Loom demo scenario).

    Route A: one stretch with 38 mph winds (High at 38,000 lb, Severe above 40,000 lb).
    Route B: a longer stretch of heavy rain (High regardless of load), and slower.
    """
    a_weather = [CALM, WeatherSample(38, 40, 0, 0), CALM]
    b_weather = [CALM, WeatherSample(10, 15, 0.3, 0), WeatherSample(10, 15, 0.3, 0)]
    positions = [0.0, 100.0, 200.0]

    def evaluate(load_lb: int) -> str | None:
        candidates = []
        for rid, weather, hours in (("A", a_weather, 3.0), ("B", b_weather, 3.5)):
            levels = [classify_checkpoint(w, load_lb).level for w in weather]
            spans = attribute_miles(positions, 200.0)
            candidates.append(RouteCandidate(rid, compute_metrics(levels, spans, hours * 3600)))
        return recommend(candidates).route_id

    assert evaluate(38_000) == "A"  # A: 100 high mi vs B: 150 high mi
    assert evaluate(42_000) == "B"  # A's wind becomes Severe above 40,000 lb
