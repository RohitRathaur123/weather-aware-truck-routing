"""
Weather risk rules from the assignment.

    Condition | Low        | Moderate  | High      | Severe    | No Travel
    Wind      | <25 mph    | 25-34     | 35-44     | 45-54     | >=55 mph
    Rain      | <0.10 in/h | 0.10-0.25 | 0.25-0.50 | 0.50-1.00 | >1.00
    Snow      | <0.5 in/h  | 0.5-1.0   | 1.0-2.0   | 2.0-3.0   | >3.0

    Load rules (wind):
      >=55 mph                  -> No Travel for any load
      45-54 mph and >30,000 lb  -> No Travel
      35-44 mph and >40,000 lb  -> Severe

Where two bands share a boundary (e.g. rain 0.25) the value goes to the higher
band, except the top boundary of Severe (1.00 rain, 3.0 snow), which the table
keeps in Severe because No Travel starts at "more than".
"""
from dataclasses import dataclass, field

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = range(5)
LEVEL_NAMES = ["Low", "Moderate", "High", "Severe", "No Travel"]

# Lower bounds of Moderate, High, Severe and No Travel.
WIND_BOUNDS = (25, 35, 45, 55)
RAIN_BOUNDS = (0.10, 0.25, 0.50, 1.00)
SNOW_BOUNDS = (0.5, 1.0, 2.0, 3.0)


def _band(value, bounds):
    level = LOW
    for i, bound in enumerate(bounds[:3]):
        if value >= bound:
            level = i + 1
    if value > bounds[3]:
        level = NO_TRAVEL
    return level


def wind_level(mph):
    # Wind uses ">= 55" for No Travel, unlike rain/snow which use "more than".
    return NO_TRAVEL if mph >= WIND_BOUNDS[3] else _band(mph, WIND_BOUNDS)


def rain_level(inches_per_hour):
    return _band(inches_per_hour, RAIN_BOUNDS)


def snow_level(inches_per_hour):
    return _band(inches_per_hour, SNOW_BOUNDS)


def wind_level_for_load(mph, load_lb):
    level = wind_level(mph)
    if 45 <= mph < 55 and load_lb > 30_000:
        level = NO_TRAVEL
    elif 35 <= mph < 45 and load_lb > 40_000:
        level = max(level, SEVERE)
    return level


@dataclass
class Assessment:
    level: int
    driver: str  # which condition decided the level: wind, rain, snow or none
    wind_level: int
    rain_level: int
    snow_level: int
    load_adjusted: bool = False
    notes: list = field(default_factory=list)

    @property
    def name(self):
        return LEVEL_NAMES[self.level]


def assess(wind_mph, rain_in, snow_in, load_lb):
    base_wind = wind_level(wind_mph)
    w = wind_level_for_load(wind_mph, load_lb)
    r = rain_level(rain_in)
    s = snow_level(snow_in)
    level = max(w, r, s)

    if level == LOW:
        driver = "none"
    else:
        # Ties go to the condition a driver is most likely to act on.
        driver = max((w, "wind"), (s, "snow"), (r, "rain"), key=lambda p: p[0])[1]

    notes = []
    if w > base_wind:
        notes.append(f"{LEVEL_NAMES[base_wind]} wind raised to {LEVEL_NAMES[w]} for a {load_lb:,.0f} lb load")
    return Assessment(level, driver, w, r, s, load_adjusted=w > base_wind, notes=notes)


# --- continuous scores for the heatmap ---------------------------------------
# 0..1, where each band boundary maps to level/4, so colours on the heatmap
# line up with the discrete levels used for routing.

def _scale(value, bounds):
    points = [(0.0, 0.0)] + [(b, (i + 1) / 4) for i, b in enumerate(bounds)]
    if value >= points[-1][0]:
        return 1.0
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if value < x1:
            return y0 + (y1 - y0) * (value - x0) / (x1 - x0)
    return 1.0


def heat_scores(wind_mph, rain_in, snow_in, load_lb):
    wind = _scale(wind_mph, WIND_BOUNDS)
    # The load rules can only push wind risk up, never down.
    wind_for_load = max(wind, wind_level_for_load(wind_mph, load_lb) / 4)
    rain = _scale(rain_in, RAIN_BOUNDS)
    snow = _scale(snow_in, SNOW_BOUNDS)
    return {"overall": max(wind_for_load, rain, snow), "wind": wind, "rain": rain, "snow": snow}
