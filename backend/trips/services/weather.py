"""
Hourly forecasts from Open-Meteo (free, no key).

Rain and snowfall are totals for the hour *ending* at each timestamp, so they
read directly as in/hr. Wind is an instantaneous value, so it is interpolated
between hours.

The free API counts every location as one call (600 a minute, 10k a day), so
each location's series is cached on its own. Requests always cover whole days
from midnight UTC, which means re-planning with another checkpoint interval or
a nearby departure time is mostly served from the cache.
"""
import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.core.cache import cache

from .http import UpstreamError, get_json

HOURLY_FIELDS = "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall,temperature_2m,weather_code"
BATCH_SIZE = 100
CACHE_SECONDS = 30 * 60
MIN_WINDOW_DAYS = 3
FORECAST_DAYS = 16
MM_PER_INCH = 25.4
CM_PER_INCH = 2.54


@dataclass
class Conditions:
    wind_mph: float
    gust_mph: float
    rain_in: float      # in/hr
    snow_in: float      # in/hr
    temp_f: float
    weather_code: int


class Forecast:
    """Hourly series for a list of points, all sharing the same timeline."""

    def __init__(self, start, hours, series):
        self.start = start          # aware UTC datetime of hour 0
        self.hours = hours          # number of hourly steps
        self.series = series        # one dict of lists per point

    def at_time(self, point, when):
        s = self.series[point]
        x = (when - self.start).total_seconds() / 3600
        x = max(0.0, min(self.hours - 1, x))
        lo, hi = math.floor(x), math.ceil(x)
        t = x - lo

        def lerp(key):
            return s[key][lo] + (s[key][hi] - s[key][lo]) * t

        # Precipitation at hour H is the total for (H-1, H], so a truck passing
        # at 14:20 gets the 15:00 value.
        return Conditions(lerp("wind"), lerp("gust"), s["rain"][hi], s["snow"][hi], lerp("temp"), s["code"][hi])


def _num(values, scale=1.0):
    return [0.0 if v is None else round(v / scale, 3) for v in values]


def _window(start, end):
    """Whole days from midnight UTC on the start day, at least MIN_WINDOW_DAYS long."""
    first = start.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    days = max(MIN_WINDOW_DAYS, math.ceil((end - first) / timedelta(days=1)))
    return first, days


def _cache_key(point, first, days):
    return f"wx:{point[0]:.3f},{point[1]:.3f}:{first:%Y%m%d}:{days}"


def _fetch_batch(points, first, days):
    last = first + timedelta(days=days) - timedelta(hours=1)
    params = {
        "latitude": ",".join(f"{lat:.3f}" for lat, _ in points),
        "longitude": ",".join(f"{lon:.3f}" for _, lon in points),
        "hourly": HOURLY_FIELDS,
        "wind_speed_unit": "mph",
        "temperature_unit": "fahrenheit",
        "timezone": "UTC",
        "start_hour": first.strftime("%Y-%m-%dT%H:%M"),
        "end_hour": last.strftime("%Y-%m-%dT%H:%M"),
    }
    data = get_json(settings.OPEN_METEO_URL, params, timeout=30)
    if isinstance(data, dict):
        if data.get("error"):
            raise UpstreamError(f"Weather service: {data.get('reason', 'error')}")
        data = [data]  # a single location comes back as an object, not a list
    if len(data) != len(points):
        raise UpstreamError("Weather service returned an unexpected number of locations")

    out = []
    for loc in data:
        h = loc["hourly"]
        rain = [a + b for a, b in zip(_num(h["rain"]), _num(h["showers"]))]
        out.append({
            "wind": _num(h["wind_speed_10m"]),
            "gust": _num(h["wind_gusts_10m"]),
            "rain": [round(v / MM_PER_INCH, 3) for v in rain],
            "snow": _num(h["snowfall"], CM_PER_INCH),
            "temp": _num(h["temperature_2m"]),
            "code": [int(v or 0) for v in h["weather_code"]],
        })
    return out


def fetch_forecast(points, start, end):
    """
    points: [(lat, lon), ...] with no duplicates; start/end: aware datetimes.
    Returns a Forecast whose hour 0 is midnight UTC on the start day and which
    covers at least up to `end`.
    """
    first, days = _window(start, end)
    if first + timedelta(days=days) > datetime.now(timezone.utc) + timedelta(days=FORECAST_DAYS):
        raise UpstreamError(f"Forecasts only reach {FORECAST_DAYS} days ahead; choose an earlier departure")

    keys = [_cache_key(p, first, days) for p in points]
    found = cache.get_many(keys)
    missing = [p for p, k in zip(points, keys) if k not in found]
    if missing:
        batches = [missing[i:i + BATCH_SIZE] for i in range(0, len(missing), BATCH_SIZE)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            fetched = [s for batch in pool.map(lambda b: _fetch_batch(b, first, days), batches) for s in batch]
        fresh = {_cache_key(p, first, days): s for p, s in zip(missing, fetched)}
        cache.set_many(fresh, CACHE_SECONDS)
        found.update(fresh)

    series = [found[k] for k in keys]
    hours = min(len(s["wind"]) for s in series) if series else 0
    if hours == 0:
        raise UpstreamError("Weather service returned no hourly data for this time window")
    return Forecast(first, hours, series)
