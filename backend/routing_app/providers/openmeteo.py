"""Open-Meteo hourly forecast, batched, de-duplicated and cached.

Budget facts (live-tested): every location in a request counts as one call against the
free tier's 600/min, 5,000/h and 10,000/day per IP. So points are de-duplicated before
any request, batched (POST, <=100 per request, two requests in flight) and cached for an
hour per rounded location and forecast window. A failed batch never fails the plan: its
points come back as None and become Unknown downstream.

Units: wind_speed_unit=mph, precipitation_unit=inch. rain/showers/snowfall are
accumulations over the preceding hour, i.e. already in/hr; rain = rain + showers.
"""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
from django.core.cache import cache

from ..geo.line import LatLon
from ..risk.engine import WeatherSample

log = logging.getLogger(__name__)

URL = "https://api.open-meteo.com/v1/forecast"
VARIABLES = ("wind_speed_10m", "wind_gusts_10m", "rain", "showers", "snowfall")
BATCH_SIZE = 100
MAX_IN_FLIGHT = 2
TIMEOUT = httpx.Timeout(20.0, connect=5.0)
TTL_S = 3600
ROUND_DP = 3  # ~110 m: merges only effectively identical points
MAX_FORECAST_HOURS = 16 * 24


@dataclass(frozen=True, slots=True)
class HourlySeries:
    """Hourly forecast for one location. `start` is the first hour (UTC epoch seconds)."""

    start: int
    wind_mph: tuple[float | None, ...]
    gust_mph: tuple[float | None, ...]
    rain_in: tuple[float | None, ...]
    snow_in: tuple[float | None, ...]
    timezone: str
    grid_lat: float
    grid_lon: float

    @property
    def hours(self) -> int:
        return len(self.wind_mph)

    def _at(self, values: tuple[float | None, ...], epoch_hour: int) -> float | None:
        i = (epoch_hour - self.start) // 3600
        if 0 <= i < len(values):
            return values[i]
        return None

    def sample_for_eta(self, eta: datetime) -> tuple[WeatherSample, datetime | None]:
        """Values for a truck passing at `eta`.

        Rain, snow and gusts are preceding-hour values, so the hour that *ends* at or after
        the ETA is used (ceil). Sustained wind is instantaneous: nearest hour.
        """
        ts = eta.timestamp()
        ceil_h = int(math.ceil(ts / 3600) * 3600)
        near_h = int(round(ts / 3600) * 3600)
        sample = WeatherSample(
            wind_mph=self._at(self.wind_mph, near_h),
            gust_mph=self._at(self.gust_mph, ceil_h),
            rain_in_hr=self._at(self.rain_in, ceil_h),
            snow_in_hr=self._at(self.snow_in, ceil_h),
        )
        used = (
            datetime.fromtimestamp(ceil_h, UTC)
            if self._at(self.rain_in, ceil_h) is not None
            else None
        )
        return sample, used

    def sample_at_hour(self, epoch_hour: int) -> WeatherSample:
        """All values for one forecast hour (used for the map's time slices)."""
        return WeatherSample(
            wind_mph=self._at(self.wind_mph, epoch_hour),
            gust_mph=self._at(self.gust_mph, epoch_hour),
            rain_in_hr=self._at(self.rain_in, epoch_hour),
            snow_in_hr=self._at(self.snow_in, epoch_hour),
        )


@dataclass(frozen=True, slots=True)
class FetchStats:
    requested_points: int
    unique_points: int
    cached_points: int
    fetched_points: int
    failed_points: int
    requests: int
    elapsed_ms: int


def _key(point: LatLon) -> tuple[float, float]:
    return (round(point[0], ROUND_DP), round(point[1], ROUND_DP))


def _cache_key(key: tuple[float, float], start: int, hours: int) -> str:
    return f"om:{key[0]}:{key[1]}:{start}:{hours}"


def _sum(a: float | None, b: float | None) -> float | None:
    if a is None and b is None:
        return None
    return (a or 0.0) + (b or 0.0)


def parse_location(item: dict[str, Any]) -> HourlySeries:
    hourly = item["hourly"]
    times: list[int] = hourly["time"]
    rain = tuple(_sum(r, s) for r, s in zip(hourly["rain"], hourly["showers"], strict=True))
    return HourlySeries(
        start=int(times[0]),
        wind_mph=tuple(hourly["wind_speed_10m"]),
        gust_mph=tuple(hourly["wind_gusts_10m"]),
        rain_in=rain,
        snow_in=tuple(hourly["snowfall"]),
        timezone=str(item.get("timezone", "UTC")),
        grid_lat=float(item.get("latitude", 0.0)),
        grid_lon=float(item.get("longitude", 0.0)),
    )


def _post_batch(points: Sequence[tuple[float, float]], hours: int) -> list[HourlySeries]:
    data = {
        "latitude": ",".join(f"{p[0]}" for p in points),
        "longitude": ",".join(f"{p[1]}" for p in points),
        "hourly": ",".join(VARIABLES),
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timezone": "auto",  # gives each point's IANA zone; times stay UTC via unixtime
        "timeformat": "unixtime",
        "forecast_hours": str(hours),
    }
    attempt = 0
    while True:
        resp = httpx.post(URL, data=data, timeout=TIMEOUT)
        if (resp.status_code == 429 or resp.status_code >= 500) and attempt == 0:
            attempt += 1
            time.sleep(1.5)
            continue
        resp.raise_for_status()
        body = resp.json()
        items = body if isinstance(body, list) else [body]
        if len(items) != len(points):
            raise ValueError("Open-Meteo returned a different number of locations")
        return [parse_location(item) for item in items]


def fetch_hourly(
    points: Sequence[LatLon], forecast_hours: int
) -> tuple[list[HourlySeries | None], FetchStats]:
    """Hourly series for every point (None where the forecast could not be fetched)."""
    started = time.monotonic()
    hours = max(1, min(int(forecast_hours), MAX_FORECAST_HOURS))
    start = int(datetime.now(UTC).timestamp() // 3600 * 3600)

    keys = [_key(p) for p in points]
    unique = list(dict.fromkeys(keys))
    found: dict[tuple[float, float], HourlySeries | None] = {}
    for k in unique:
        hit = cache.get(_cache_key(k, start, hours))
        if hit is not None:
            found[k] = hit
    missing = [k for k in unique if k not in found]
    cached_count = len(unique) - len(missing)

    batches = [missing[i : i + BATCH_SIZE] for i in range(0, len(missing), BATCH_SIZE)]
    failed = 0
    if batches:
        with ThreadPoolExecutor(max_workers=MAX_IN_FLIGHT) as pool:
            futures = [(b, pool.submit(_post_batch, b, hours)) for b in batches]
            for batch, fut in futures:
                try:
                    series = fut.result()
                except (httpx.HTTPError, ValueError, KeyError) as exc:
                    log.warning("open-meteo batch of %d failed: %s", len(batch), type(exc).__name__)
                    failed += len(batch)
                    for k in batch:
                        found[k] = None
                    continue
                for k, s in zip(batch, series, strict=True):
                    found[k] = s
                    cache.set(_cache_key(k, start, hours), s, TTL_S)

    stats = FetchStats(
        requested_points=len(points),
        unique_points=len(unique),
        cached_points=cached_count,
        fetched_points=len(missing) - failed,
        failed_points=failed,
        requests=len(batches),
        elapsed_ms=int((time.monotonic() - started) * 1000),
    )
    return [found.get(k) for k in keys], stats


def timezone_at(lat: float, lon: float) -> str | None:
    """IANA time zone for a point (one Open-Meteo call, cached for 30 days)."""
    key = f"tz:{round(lat, 2)}:{round(lon, 2)}"
    hit: str | None = cache.get(key)
    if hit:
        return hit
    try:
        resp = httpx.get(
            URL,
            params={
                "latitude": f"{lat:.4f}",
                "longitude": f"{lon:.4f}",
                "timezone": "auto",
                "forecast_hours": "1",
                "hourly": "wind_speed_10m",
            },
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        tz = str(resp.json().get("timezone") or "") or None
    except (httpx.HTTPError, ValueError):
        return None
    if tz:
        cache.set(key, tz, 30 * 24 * 3600)
    return tz
