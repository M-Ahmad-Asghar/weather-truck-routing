"""HTTP API: POST /api/plan, GET /api/geocode, GET /api/health. Docs at /api/docs."""

from __future__ import annotations

import logging
from typing import Any

from django.http import HttpRequest
from ninja import NinjaAPI, Query, Status
from ninja.throttling import AnonRateThrottle

from .providers import openmeteo, tomtom
from .providers.errors import ProviderError
from .schemas import ErrorOut, GeocodeOut, PlanIn, PlanOut, TimezoneOut
from .services.plan import PlanRequest, PlanValidationError, build_plan

log = logging.getLogger(__name__)

api = NinjaAPI(
    title="Weather-Aware Truck Routing",
    version="1.0.0",
    description="Three truck routes scored against forecast weather at each checkpoint's ETA.",
)


@api.get("/health")
def health(request: HttpRequest) -> dict[str, str]:
    return {"status": "ok"}


@api.get(
    "/geocode",
    response={200: list[GeocodeOut], 502: ErrorOut},
    throttle=[AnonRateThrottle("60/m")],
)
def geocode(request: HttpRequest, q: Query[str]) -> Any:
    try:
        places = tomtom.geocode(q)
    except ProviderError as exc:
        log.warning("geocode failed: %s", exc.message)
        return Status(
            502, ErrorOut(code="geocoder_unavailable", message="Place search is unavailable.")
        )
    return [GeocodeOut(label=p.label, lat=p.lat, lon=p.lon) for p in places]


@api.get(
    "/timezone",
    response={200: TimezoneOut, 422: ErrorOut, 502: ErrorOut},
    throttle=[AnonRateThrottle("60/m")],
)
def timezone(request: HttpRequest, lat: Query[float], lon: Query[float]) -> Any:
    """IANA zone at a point, so the departure can be entered in the origin's local time."""
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return Status(422, ErrorOut(code="invalid_input", message="Coordinates out of range."))
    tz = openmeteo.timezone_at(lat, lon)
    if tz is None:
        return Status(
            502, ErrorOut(code="timezone_unavailable", message="Time zone lookup failed.")
        )
    return TimezoneOut(timezone=tz)


# A plan costs ~200-300 Open-Meteo location-calls (free tier: 600/min per server IP),
# so plans are throttled per client; repeated trips are served from the weather cache.
@api.post(
    "/plan",
    response={200: PlanOut, 422: ErrorOut, 502: ErrorOut},
    throttle=[AnonRateThrottle("6/m")],
)
def plan(request: HttpRequest, payload: PlanIn) -> Any:
    req = PlanRequest(
        origin=(payload.origin.lat, payload.origin.lon),
        origin_label=payload.origin.label,
        destination=(payload.destination.lat, payload.destination.lon),
        destination_label=payload.destination.label,
        departure=payload.departure,
        load_lb=payload.load_lb,
        interval_mi=payload.interval_mi,
    )
    try:
        return build_plan(req)
    except PlanValidationError as exc:
        return Status(422, ErrorOut(code="invalid_input", message=exc.message, field=exc.field))
    except ProviderError as exc:
        log.warning("plan failed at %s: %s (status %s)", exc.provider, exc.message, exc.status)
        message = (
            "No truck route was found between these places."
            if "no route" in exc.message.lower() or exc.status == 400
            else "The routing service is unavailable right now. Please try again."
        )
        return Status(502, ErrorOut(code=f"{exc.provider}_error", message=message))
