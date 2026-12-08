import gzip
import json
import math
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
import respx
from django.core.cache import cache

FIXTURES = Path(__file__).parent / "fixtures"
TOMTOM_ROUTE = "https://api.tomtom.com/routing/1/calculateRoute/"
OPEN_METEO = "https://api.open-meteo.com/v1/forecast"

WeatherFn = Callable[[float, float, int], tuple[float, float, float, float]]


def load_tomtom(name: str) -> dict[str, Any]:
    with gzip.open(FIXTURES / f"tomtom_{name}.json.gz", "rt") as f:
        data: dict[str, Any] = json.load(f)
    return data


def calm(lat: float, lon: float, hour: int) -> tuple[float, float, float, float]:
    """(wind_mph, gust_mph, rain_in, snow_in)"""
    return (8.0, 12.0, 0.0, 0.0)


def windy_wyoming(lat: float, lon: float, hour: int) -> tuple[float, float, float, float]:
    """47 mph gusts along the I-80 corridor in southern Wyoming, calm elsewhere."""
    if lat > 41.0 and -110.5 < lon < -105.5:
        return (30.0, 47.0, 0.0, 0.0)
    return calm(lat, lon, hour)


def open_meteo_responder(weather: WeatherFn) -> Callable[[httpx.Request], httpx.Response]:
    def respond(request: httpx.Request) -> httpx.Response:
        form = parse_qs(request.content.decode())
        lats = [float(x) for x in form["latitude"][0].split(",")]
        lons = [float(x) for x in form["longitude"][0].split(",")]
        hours = int(form["forecast_hours"][0])
        start = int(datetime.now(UTC).timestamp() // 3600 * 3600)
        items = []
        for lat, lon in zip(lats, lons, strict=True):
            times = [start + h * 3600 for h in range(hours)]
            vals = [weather(lat, lon, t) for t in times]
            items.append(
                {
                    "latitude": lat,
                    "longitude": lon,
                    "timezone": "America/Denver",
                    "hourly": {
                        "time": times,
                        "wind_speed_10m": [v[0] for v in vals],
                        "wind_gusts_10m": [v[1] for v in vals],
                        "rain": [v[2] for v in vals],
                        "showers": [0.0 for _ in vals],
                        "snowfall": [v[3] for v in vals],
                    },
                }
            )
        return httpx.Response(200, json=items)

    return respond


@pytest.fixture(autouse=True)
def _clear_cache() -> Iterator[None]:
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def mock_api() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


def nan_safe(x: float) -> float:
    return 0.0 if math.isnan(x) else x
