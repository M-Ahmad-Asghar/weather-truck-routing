"""Typed API contract (Pydantic via Django Ninja). Units are in the field names."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from ninja import Schema
from pydantic import Field

LevelName = Literal["LOW", "MODERATE", "HIGH", "SEVERE", "NO_TRAVEL", "UNKNOWN"]


class PlaceIn(Schema):
    label: str = Field(min_length=1, max_length=200)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class PlanIn(Schema):
    origin: PlaceIn
    destination: PlaceIn
    departure: datetime = Field(description="ISO 8601 with offset, e.g. 2026-12-09T06:00:00-07:00")
    load_lb: float = Field(ge=0, le=80_000)
    interval_mi: Literal[10, 25, 50] = 25


class PlaceOut(Schema):
    label: str
    lat: float
    lon: float


class TripOut(Schema):
    origin: PlaceOut
    destination: PlaceOut
    departure_utc: str
    load_lb: float
    interval_mi: int


class RecommendationOut(Schema):
    state: Literal["PREFERRED", "PROVISIONAL", "NO_ELIGIBLE_ROUTE", "NO_ROUTES"]
    route_id: str | None
    sentence: str
    reasons: list[str]
    ranking: list[str]


class DriverOut(Schema):
    condition: Literal["WIND_SUSTAINED", "WIND_GUST", "RAIN", "SNOW"]
    value: float
    unit: str
    level: LevelName
    load_adjusted: bool


class WeatherOut(Schema):
    wind_mph: float | None
    gust_mph: float | None
    rain_in_hr: float | None
    snow_in_hr: float | None


class CheckpointOut(Schema):
    index: int
    mile: float
    span_mi: float
    lat: float
    lon: float
    eta_utc: str
    timezone: str | None
    road: str | None
    level: LevelName
    known_floor: LevelName | None
    missing: list[str]
    drivers: list[DriverOut]
    weather: WeatherOut
    forecast_hour_utc: str | None


class MetricsOut(Schema):
    low_mi: float
    moderate_mi: float
    high_mi: float
    severe_mi: float
    no_travel_mi: float
    unknown_mi: float
    avg_index: float | None
    coverage: float
    eligible: bool
    complete: bool


class RouteOut(Schema):
    id: str
    via: str | None
    distance_mi: float
    drive_s: int
    traffic_delay_s: int
    arrival_utc: str
    non_truck_mi: float
    geometry: list[list[float]]  # [lon, lat] pairs, simplified for display
    metrics: MetricsOut
    checkpoints: list[CheckpointOut]


class GridOut(Schema):
    cell_mi: float
    start_utc: str  # hour 0 of the slider (departure, to the nearest hour)
    hours: int
    level_codes: dict[str, str]
    cells: dict[str, object]  # GeoJSON FeatureCollection; properties.levels = 49 ints


class MetaOut(Schema):
    generated_utc: str
    timings_ms: dict[str, int]
    weather_calls: dict[str, int]
    forecast_coverage: float
    warnings: list[str]
    attribution: list[str]
    notes: list[str]


class PlanOut(Schema):
    trip: TripOut
    recommendation: RecommendationOut
    routes: list[RouteOut]
    grid: GridOut
    meta: MetaOut


class GeocodeOut(Schema):
    label: str
    lat: float
    lon: float


class ErrorOut(Schema):
    code: str
    message: str
    field: str | None = None


class TimezoneOut(Schema):
    timezone: str
