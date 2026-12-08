"""The weather-risk policy: the brief's table in one place.

Every threshold the app uses lives here. Nothing else in the codebase hard-codes a number
that decides a risk level, so a carrier could swap in its own policy (for example one aligned
with a state DOT's high-wind restrictions) by editing only this module.

Interval convention (documented in the README):
- Bands are lower-inclusive and upper-exclusive, e.g. wind Moderate is 25 <= mph < 35,
  so 34.99 mph is Moderate and 35.0 is High.
- Exceptions follow the brief's wording literally: rain Severe is 0.50-1.00 in/hr inclusive
  and No Travel is "> 1.00"; snow Severe is 2.0-3.0 inclusive and No Travel is "> 3.0";
  wind No Travel is ">= 55".
- Raw floats are classified, never rounded display values.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum


class Level(StrEnum):
    LOW = "LOW"
    MODERATE = "MODERATE"
    HIGH = "HIGH"
    SEVERE = "SEVERE"
    NO_TRAVEL = "NO_TRAVEL"
    UNKNOWN = "UNKNOWN"


# Ordinal used for "worst of" and the distance-weighted average risk index.
# UNKNOWN deliberately has no index: missing weather is never treated as Low.
LEVEL_INDEX: dict[Level, int] = {
    Level.LOW: 0,
    Level.MODERATE: 1,
    Level.HIGH: 2,
    Level.SEVERE: 3,
    Level.NO_TRAVEL: 4,
}
KNOWN_LEVELS: tuple[Level, ...] = tuple(LEVEL_INDEX)


class Condition(StrEnum):
    WIND_SUSTAINED = "WIND_SUSTAINED"
    WIND_GUST = "WIND_GUST"
    RAIN = "RAIN"
    SNOW = "SNOW"


UNITS: dict[Condition, str] = {
    Condition.WIND_SUSTAINED: "mph",
    Condition.WIND_GUST: "mph",
    Condition.RAIN: "in/hr",
    Condition.SNOW: "in/hr",
}


@dataclass(frozen=True, slots=True)
class Band:
    level: Level
    lower: float
    upper: float  # math.inf for the open top band
    lower_inclusive: bool = True
    upper_inclusive: bool = False

    def contains(self, value: float) -> bool:
        above = value >= self.lower if self.lower_inclusive else value > self.lower
        below = value <= self.upper if self.upper_inclusive else value < self.upper
        return above and below


WIND_BANDS_MPH: tuple[Band, ...] = (
    Band(Level.LOW, 0.0, 25.0),
    Band(Level.MODERATE, 25.0, 35.0),
    Band(Level.HIGH, 35.0, 45.0),
    Band(Level.SEVERE, 45.0, 55.0),
    Band(Level.NO_TRAVEL, 55.0, math.inf),
)

RAIN_BANDS_IN_HR: tuple[Band, ...] = (
    Band(Level.LOW, 0.0, 0.10),
    Band(Level.MODERATE, 0.10, 0.25),
    Band(Level.HIGH, 0.25, 0.50),
    Band(Level.SEVERE, 0.50, 1.00, upper_inclusive=True),
    Band(Level.NO_TRAVEL, 1.00, math.inf, lower_inclusive=False),
)

SNOW_BANDS_IN_HR: tuple[Band, ...] = (
    Band(Level.LOW, 0.0, 0.5),
    Band(Level.MODERATE, 0.5, 1.0),
    Band(Level.HIGH, 1.0, 2.0),
    Band(Level.SEVERE, 2.0, 3.0, upper_inclusive=True),
    Band(Level.NO_TRAVEL, 3.0, math.inf, lower_inclusive=False),
)


@dataclass(frozen=True, slots=True)
class LoadRule:
    """Escalates a wind reading inside [min_mph, max_mph) when load_lb > load_over_lb."""

    min_mph: float
    max_mph: float
    load_over_lb: float
    level: Level


# The brief's load rules. ">= 55 mph -> No Travel for any load" is already the top wind band.
LOAD_RULES: tuple[LoadRule, ...] = (
    LoadRule(min_mph=45.0, max_mph=55.0, load_over_lb=30_000, level=Level.NO_TRAVEL),
    LoadRule(min_mph=35.0, max_mph=45.0, load_over_lb=40_000, level=Level.SEVERE),
)

# Wind policy (our documented interpretation; the brief only says "wind"): the wind level is
# the worse of the sustained-wind and the gust classification, both load-adjusted, because
# DOT high-wind restrictions act on gusts.
WIND_CONDITIONS: tuple[Condition, ...] = (Condition.WIND_SUSTAINED, Condition.WIND_GUST)

# Input validation bounds for load weight.
MIN_LOAD_LB = 0
MAX_LOAD_LB = 80_000

# Allowed checkpoint sampling intervals (miles) and the default.
SAMPLING_INTERVALS_MI: tuple[int, ...] = (10, 25, 50)
DEFAULT_INTERVAL_MI = 25
