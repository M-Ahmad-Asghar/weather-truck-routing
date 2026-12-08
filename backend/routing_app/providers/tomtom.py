"""TomTom Routing (truck) and Search (typeahead geocoding).

The API key stays on the server. httpx's own request logging is silenced in settings
because TomTom expects the key in the query string.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

import httpx
from django.conf import settings
from django.core.cache import cache

from ..geo.line import LatLon, ProgressPoint
from .errors import ProviderError

BASE = "https://api.tomtom.com"
TIMEOUT = httpx.Timeout(25.0, connect=5.0)
GEOCODE_TTL_S = 24 * 3600


@dataclass(frozen=True, slots=True)
class Instruction:
    offset_m: float
    road_numbers: tuple[str, ...]
    street: str | None
    signpost: str | None


@dataclass(frozen=True, slots=True)
class Section:
    start_index: int
    end_index: int
    travel_mode: str


@dataclass(frozen=True, slots=True)
class RawRoute:
    points: tuple[LatLon, ...]
    progress: tuple[ProgressPoint, ...]
    length_m: float
    travel_time_s: float
    traffic_delay_s: float
    instructions: tuple[Instruction, ...]
    sections: tuple[Section, ...]


def _key() -> str:
    key: str = settings.TOMTOM_API_KEY
    if not key:
        raise ProviderError("tomtom", "TOMTOM_API_KEY is not configured")
    return key


def _get(url: str, params: list[tuple[str, str]], *, retries: int = 1) -> dict[str, Any]:
    attempt = 0
    while True:
        try:
            resp = httpx.get(url, params=[("key", _key()), *params], timeout=TIMEOUT)
        except httpx.HTTPError as exc:
            if attempt < retries:
                attempt += 1
                time.sleep(0.8)
                continue
            raise ProviderError("tomtom", f"network error ({type(exc).__name__})") from exc
        if (resp.status_code == 429 or resp.status_code >= 500) and attempt < retries:
            attempt += 1
            time.sleep(1.0)
            continue
        if resp.status_code != 200:
            raise ProviderError("tomtom", _error_text(resp), status=resp.status_code)
        data: dict[str, Any] = resp.json()
        return data


def _error_text(resp: httpx.Response) -> str:
    try:
        body = resp.json()
        detail = body.get("detailedError", {}).get("message") or body.get("error", {}).get(
            "description"
        )
    except ValueError:
        detail = None
    return detail or f"HTTP {resp.status_code}"


def route_params(depart_at: datetime) -> list[tuple[str, str]]:
    now = datetime.now(UTC)
    depart = "now" if depart_at <= now + timedelta(minutes=1) else _iso(depart_at)
    return [
        ("travelMode", "truck"),
        ("vehicleCommercial", "true"),
        ("traffic", "true"),
        ("departAt", depart),
        ("maxAlternatives", "2"),
        ("routeRepresentation", "polyline"),
        ("extendedRouteRepresentation", "distance"),
        ("extendedRouteRepresentation", "travelTime"),
        ("computeTravelTimeFor", "all"),
        ("instructionsType", "tagged"),
        ("language", "en-US"),
        ("sectionType", "travelMode"),
    ]


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def calculate_routes(origin: LatLon, destination: LatLon, depart_at: datetime) -> list[RawRoute]:
    """Up to three truck routes (primary + 2 alternatives), in provider order."""
    path = f"{origin[0]:.6f},{origin[1]:.6f}:{destination[0]:.6f},{destination[1]:.6f}"
    data = _get(f"{BASE}/routing/1/calculateRoute/{path}/json", route_params(depart_at))
    routes = data.get("routes") or []
    if not routes:
        raise ProviderError("tomtom", "no route found between these points")
    return [parse_route(r) for r in routes]


def parse_route(r: dict[str, Any]) -> RawRoute:
    points: list[LatLon] = []
    for leg in r.get("legs", []):
        for p in leg.get("points", []):
            points.append((float(p["latitude"]), float(p["longitude"])))
    summary = r.get("summary", {})
    progress = tuple(
        ProgressPoint(
            int(p["pointIndex"]),
            float(p.get("distanceInMeters", 0.0)),
            float(p.get("travelTimeInSeconds", 0.0)),
        )
        for p in r.get("progress", [])
    )
    instructions = tuple(
        Instruction(
            offset_m=float(i.get("routeOffsetInMeters", 0.0)),
            road_numbers=tuple(i.get("roadNumbers") or ()),
            street=i.get("street"),
            signpost=i.get("signpostText"),
        )
        for i in r.get("guidance", {}).get("instructions", [])
    )
    sections = tuple(
        Section(int(s["startPointIndex"]), int(s["endPointIndex"]), str(s.get("travelMode", "")))
        for s in r.get("sections", [])
        if s.get("sectionType") == "TRAVEL_MODE"
    )
    if len(points) < 2:
        raise ProviderError("tomtom", "route geometry missing")
    return RawRoute(
        points=tuple(points),
        progress=progress,
        length_m=float(summary.get("lengthInMeters", 0.0)),
        travel_time_s=float(summary.get("travelTimeInSeconds", 0.0)),
        traffic_delay_s=float(summary.get("trafficDelayInSeconds", 0.0)),
        instructions=instructions,
        sections=sections,
    )


# ---------------------------------------------------------------- road labels


def _major(road: str) -> str | None:
    """'I-80 E' -> 'I-80', 'US-6 W' -> 'US-6'; state and local roads -> None."""
    head = road.split(" ")[0]
    if head.startswith(("I-", "US-")):
        return head
    return None


def via_label(instructions: Sequence[Instruction], length_m: float, top: int = 2) -> str | None:
    """The `top` major roads that carry the most distance, in driving order."""
    spans: dict[str, float] = {}
    first_seen: dict[str, float] = {}
    for idx, ins in enumerate(instructions):
        end = instructions[idx + 1].offset_m if idx + 1 < len(instructions) else length_m
        span = max(0.0, end - ins.offset_m)
        for road in {m for m in (_major(r) for r in ins.road_numbers) if m}:
            spans[road] = spans.get(road, 0.0) + span
            first_seen.setdefault(road, ins.offset_m)
    if not spans:
        return None
    best = sorted(spans, key=lambda r: -spans[r])[:top]
    best.sort(key=lambda r: first_seen[r])
    return " and ".join(best)


def road_at(instructions: Sequence[Instruction], offset_m: float) -> str | None:
    """Major road the truck is on at `offset_m` (from the last instruction before it)."""
    current: str | None = None
    for ins in instructions:
        if ins.offset_m > offset_m:
            break
        majors = [m for m in (_major(r) for r in ins.road_numbers) if m]
        if majors:
            current = majors[0]
        elif ins.road_numbers:
            current = ins.road_numbers[0].split(" ")[0]
    return current


# ---------------------------------------------------------------- geocoding


@dataclass(frozen=True, slots=True)
class Place:
    label: str
    lat: float
    lon: float


def geocode(query: str, limit: int = 6) -> list[Place]:
    """US address/city typeahead. Cached for a day."""
    q = " ".join(query.split())[:120]
    if len(q) < 3:
        return []
    cache_key = "geo:" + hashlib.sha1(f"{q.lower()}|{limit}".encode()).hexdigest()
    cached: list[Place] | None = cache.get(cache_key)
    if cached is not None:
        return cached
    data = _get(
        f"{BASE}/search/2/geocode/{quote(q)}.json",
        [("typeahead", "true"), ("countrySet", "US"), ("limit", str(limit)), ("language", "en-US")],
        retries=0,
    )
    places: list[Place] = []
    seen: set[str] = set()
    for item in data.get("results", []):
        addr = item.get("address", {})
        pos = item.get("position", {})
        label = _label(item.get("type", ""), addr)
        if not label or label in seen or "lat" not in pos:
            continue
        seen.add(label)
        places.append(Place(label, float(pos["lat"]), float(pos["lon"])))
    cache.set(cache_key, places, GEOCODE_TTL_S)
    return places


def _label(kind: str, addr: dict[str, Any]) -> str:
    city = addr.get("municipality") or addr.get("localName")
    state = addr.get("countrySubdivisionCode") or addr.get("countrySubdivision")
    if kind in ("Geography",) and city and state:
        return f"{city}, {state}"
    free: str = addr.get("freeformAddress", "")
    return free.replace(", United States", "")
