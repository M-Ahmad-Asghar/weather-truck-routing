"""Checkpoints at exact distances along a route, with drive-time ETAs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .line import METERS_PER_MILE, LatLon, RouteAxis

# Hard cap per route so a 10-mile interval on a very long trip cannot blow the
# weather-call budget (documented in the README).
MAX_CHECKPOINTS_PER_ROUTE = 100


@dataclass(frozen=True, slots=True)
class Checkpoint:
    index: int
    mile: float  # distance from origin along the route, miles
    position: LatLon
    eta: datetime  # UTC
    elapsed_s: float


def checkpoint_miles(route_mi: float, interval_mi: float) -> list[float]:
    """0, interval, 2*interval, ... and the destination. Never duplicates the end."""
    if interval_mi <= 0:
        raise ValueError("interval must be positive")
    if route_mi <= 0:
        return [0.0]
    count = int(route_mi // interval_mi)
    miles = [i * interval_mi for i in range(count + 1)]
    if route_mi - miles[-1] > 1e-6:
        miles.append(route_mi)
    else:
        miles[-1] = route_mi
    if len(miles) > MAX_CHECKPOINTS_PER_ROUTE:
        # Widen evenly rather than silently truncating the end of the route.
        step = route_mi / (MAX_CHECKPOINTS_PER_ROUTE - 1)
        miles = [i * step for i in range(MAX_CHECKPOINTS_PER_ROUTE - 1)] + [route_mi]
    return miles


def place_checkpoints(axis: RouteAxis, interval_mi: float, departure: datetime) -> list[Checkpoint]:
    if departure.tzinfo is None:
        raise ValueError("departure must be timezone-aware")
    route_mi = axis.length_m / METERS_PER_MILE
    out: list[Checkpoint] = []
    for i, mile in enumerate(checkpoint_miles(route_mi, interval_mi)):
        d_m = mile * METERS_PER_MILE
        elapsed = axis.time_at(d_m)
        out.append(
            Checkpoint(
                index=i,
                mile=mile,
                position=axis.point_at(d_m),
                eta=(departure + timedelta(seconds=elapsed)).replace(microsecond=0),
                elapsed_s=elapsed,
            )
        )
    return out
