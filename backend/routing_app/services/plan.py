"""Plan orchestration: routes -> checkpoints + ETAs -> weather -> risk -> recommendation,
plus the corridor weather field for the map's 0-48 h slider.

All business rules live in risk/ and geo/; this module wires providers to them and
shapes the response. It returns plain dicts that match schemas.PlanOut.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from ..geo.checkpoints import Checkpoint, place_checkpoints
from ..geo.grid import corridor_grid
from ..geo.line import METERS_PER_MILE, LatLon, RouteAxis, build_axis, simplify
from ..providers import openmeteo, tomtom
from ..risk.engine import (
    CheckpointRisk,
    RouteCandidate,
    WeatherSample,
    attribute_miles,
    classify_checkpoint,
    compute_metrics,
    recommend,
)
from ..risk.policy import (
    LEVEL_INDEX,
    MAX_LOAD_LB,
    MIN_LOAD_LB,
    SAMPLING_INTERVALS_MI,
    Level,
)

ROUTE_IDS = ("A", "B", "C", "D", "E")
SLIDER_HOURS = 48
MAX_DEPARTURE_AHEAD = timedelta(days=7)
DEPARTURE_GRACE = timedelta(minutes=15)
UNKNOWN_CODE = -1

ATTRIBUTION = (
    "Routing © TomTom",
    "Weather data by Open-Meteo.com (CC BY 4.0)",
    "Map © OpenFreeMap © OpenMapTiles © OpenStreetMap contributors",
)


class PlanValidationError(ValueError):
    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.message = message


@dataclass(frozen=True, slots=True)
class PlanRequest:
    origin: LatLon
    origin_label: str
    destination: LatLon
    destination_label: str
    departure: datetime  # timezone-aware
    load_lb: float
    interval_mi: int


def validate(req: PlanRequest, now: datetime) -> None:
    if req.departure.tzinfo is None:
        raise PlanValidationError("departure", "Departure must include a time zone.")
    if req.departure < now - DEPARTURE_GRACE:
        raise PlanValidationError("departure", "Departure time is in the past.")
    if req.departure > now + MAX_DEPARTURE_AHEAD:
        raise PlanValidationError("departure", "Departure must be within the next 7 days.")
    if not (MIN_LOAD_LB <= req.load_lb <= MAX_LOAD_LB):
        raise PlanValidationError(
            "load_lb", f"Load must be between {MIN_LOAD_LB:,} and {MAX_LOAD_LB:,} lb."
        )
    if req.interval_mi not in SAMPLING_INTERVALS_MI:
        raise PlanValidationError("interval_mi", "Checkpoint interval must be 10, 25 or 50 miles.")
    for field, (lat, lon) in (("origin", req.origin), ("destination", req.destination)):
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise PlanValidationError(field, "Coordinates are out of range.")
    if abs(req.origin[0] - req.destination[0]) + abs(req.origin[1] - req.destination[1]) < 1e-3:
        raise PlanValidationError("destination", "Origin and destination are the same place.")


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _r(value: float | None, nd: int = 2) -> float | None:
    return None if value is None else round(value, nd)


@dataclass
class _RouteWork:
    route_id: str
    raw: tomtom.RawRoute
    axis: RouteAxis
    checkpoints: list[Checkpoint]


def build_plan(req: PlanRequest, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    validate(req, now)
    t0 = time.monotonic()
    warnings: list[str] = []

    # 1. Routes
    raw_routes = tomtom.calculate_routes(req.origin, req.destination, req.departure)
    t_routes = time.monotonic()
    if len(raw_routes) < 3:
        warnings.append(f"TomTom returned {len(raw_routes)} route(s) for this trip.")

    work: list[_RouteWork] = []
    for rid, raw in zip(ROUTE_IDS, raw_routes, strict=False):
        axis = build_axis(raw.points, raw.progress, raw.length_m, raw.travel_time_s)
        work.append(
            _RouteWork(rid, raw, axis, place_checkpoints(axis, req.interval_mi, req.departure))
        )

    # 2. Corridor grid over the union of the routes (simplified geometry is enough here)
    display = {w.route_id: simplify(w.raw.points) for w in work}
    grid = corridor_grid(list(display.values()))

    # 3. Weather for every checkpoint and grid cell in one de-duplicated fetch
    longest_h = max(w.axis.duration_s for w in work) / 3600
    hours_ahead = max(0.0, (req.departure - now).total_seconds() / 3600)
    forecast_hours = math.ceil(hours_ahead + max(SLIDER_HOURS, longest_h)) + 3
    cp_points = [c.position for w in work for c in w.checkpoints]
    cell_points = [c.center for c in grid.cells]
    series, stats = openmeteo.fetch_hourly(cp_points + cell_points, forecast_hours)
    cp_series = series[: len(cp_points)]
    cell_series = series[len(cp_points) :]
    t_weather = time.monotonic()
    if stats.failed_points:
        warnings.append(f"Forecast unavailable for {stats.failed_points} location(s).")

    # 4. Risk per checkpoint, metrics per route, recommendation
    routes_out: list[dict[str, Any]] = []
    candidates: list[RouteCandidate] = []
    cursor = 0
    for w in work:
        risks: list[CheckpointRisk] = []
        cps_out: list[dict[str, Any]] = []
        spans = attribute_miles([c.mile for c in w.checkpoints], w.axis.length_m / METERS_PER_MILE)
        for cp, span in zip(w.checkpoints, spans, strict=True):
            s = cp_series[cursor]
            cursor += 1
            if s is None:
                sample, used = WeatherSample(None, None, None, None), None
                tz = None
            else:
                sample, used = s.sample_for_eta(cp.eta)
                tz = s.timezone
            risk = classify_checkpoint(sample, req.load_lb)
            risks.append(risk)
            cps_out.append(
                {
                    "index": cp.index,
                    "mile": round(cp.mile, 1),
                    "span_mi": round(span, 2),
                    "lat": round(cp.position[0], 5),
                    "lon": round(cp.position[1], 5),
                    "eta_utc": _iso(cp.eta),
                    "timezone": tz,
                    "road": tomtom.road_at(w.raw.instructions, cp.mile * METERS_PER_MILE),
                    "level": risk.level.value,
                    "known_floor": risk.known_floor.value if risk.known_floor else None,
                    "missing": [m.value for m in risk.missing],
                    "drivers": [
                        {
                            "condition": d.condition.value,
                            "value": round(d.value, 2),
                            "unit": d.unit,
                            "level": d.level.value,
                            "load_adjusted": d.load_adjusted,
                        }
                        for d in risk.drivers
                    ],
                    "weather": {
                        "wind_mph": _r(sample.wind_mph, 1),
                        "gust_mph": _r(sample.gust_mph, 1),
                        "rain_in_hr": _r(sample.rain_in_hr, 3),
                        "snow_in_hr": _r(sample.snow_in_hr, 3),
                    },
                    "forecast_hour_utc": _iso(used) if used else None,
                }
            )
        metrics = compute_metrics([r.level for r in risks], spans, w.axis.duration_s)
        candidates.append(RouteCandidate(w.route_id, metrics))
        non_truck_m = sum(
            w.axis.distance_m[s.end_index] - w.axis.distance_m[s.start_index]
            for s in w.raw.sections
            if s.travel_mode == "other" and s.end_index < len(w.axis.distance_m)
        )
        mb = metrics.miles_by_level
        routes_out.append(
            {
                "id": w.route_id,
                "via": tomtom.via_label(w.raw.instructions, w.raw.length_m),
                "distance_mi": round(w.axis.length_m / METERS_PER_MILE, 1),
                "drive_s": round(w.axis.duration_s),
                "traffic_delay_s": round(w.raw.traffic_delay_s),
                "arrival_utc": _iso(req.departure + timedelta(seconds=w.axis.duration_s)),
                "non_truck_mi": round(non_truck_m / METERS_PER_MILE, 1),
                "geometry": [[round(lon, 5), round(lat, 5)] for lat, lon in display[w.route_id]],
                "metrics": {
                    "low_mi": round(mb[Level.LOW], 1),
                    "moderate_mi": round(mb[Level.MODERATE], 1),
                    "high_mi": round(mb[Level.HIGH], 1),
                    "severe_mi": round(mb[Level.SEVERE], 1),
                    "no_travel_mi": round(mb[Level.NO_TRAVEL], 1),
                    "unknown_mi": round(mb[Level.UNKNOWN], 1),
                    "avg_index": _r(metrics.avg_index, 3),
                    "coverage": round(metrics.coverage, 4),
                    "eligible": metrics.eligible,
                    "complete": metrics.complete,
                },
                "checkpoints": cps_out,
            }
        )
    rec = recommend(candidates)

    # 5. Weather field: risk level per cell for each hour T+0..T+48 after departure
    dep_hour = int(round(req.departure.timestamp() / 3600) * 3600)
    features: list[dict[str, Any]] = []
    for cell, s in zip(grid.cells, cell_series, strict=True):
        levels: list[int] = []
        for k in range(SLIDER_HOURS + 1):
            if s is None:
                levels.append(UNKNOWN_CODE)
                continue
            level = classify_checkpoint(s.sample_at_hour(dep_hour + k * 3600), req.load_lb).level
            levels.append(LEVEL_INDEX.get(level, UNKNOWN_CODE))
        features.append(
            {
                "type": "Feature",
                "id": cell.id,
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[round(x, 5), round(y, 5)] for x, y in cell.ring()]],
                },
                "properties": {"id": cell.id, "levels": levels},
            }
        )

    total_mi = sum(r["distance_mi"] for r in routes_out)
    unknown_mi = sum(r["metrics"]["unknown_mi"] for r in routes_out)
    t_end = time.monotonic()
    return {
        "trip": {
            "origin": {"label": req.origin_label, "lat": req.origin[0], "lon": req.origin[1]},
            "destination": {
                "label": req.destination_label,
                "lat": req.destination[0],
                "lon": req.destination[1],
            },
            "departure_utc": _iso(req.departure),
            "load_lb": req.load_lb,
            "interval_mi": req.interval_mi,
        },
        "recommendation": {
            "state": rec.state.value,
            "route_id": rec.route_id,
            "sentence": rec.sentence,
            "reasons": list(rec.reasons),
            "ranking": list(rec.ranking),
        },
        "routes": routes_out,
        "grid": {
            "cell_mi": round(grid.cell_mi, 1),
            "start_utc": _iso(datetime.fromtimestamp(dep_hour, UTC)),
            "hours": SLIDER_HOURS + 1,
            "level_codes": {str(v): k.value for k, v in LEVEL_INDEX.items()}
            | {str(UNKNOWN_CODE): Level.UNKNOWN.value},
            "cells": {"type": "FeatureCollection", "features": features},
        },
        "meta": {
            "generated_utc": _iso(now),
            "timings_ms": {
                "routing": int((t_routes - t0) * 1000),
                "weather": int((t_weather - t_routes) * 1000),
                "total": int((t_end - t0) * 1000),
            },
            "weather_calls": {
                "points": stats.requested_points,
                "unique": stats.unique_points,
                "from_cache": stats.cached_points,
                "fetched": stats.fetched_points,
                "failed": stats.failed_points,
                "requests": stats.requests,
            },
            "forecast_coverage": round(1 - unknown_mi / total_mi, 4) if total_mi else 1.0,
            "warnings": warnings,
            "attribution": list(ATTRIBUTION),
            "notes": [
                "ETAs are drive-time estimates from TomTom and exclude required HOS rest.",
                "Rain and snow are preceding-hour accumulations (in/hr).",
            ],
        },
    }
