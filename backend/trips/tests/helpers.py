from datetime import datetime, timedelta, timezone

from trips.geo import cumulative_miles
from trips.services.routing import Route
from trips.services.weather import Forecast


def encode_polyline(coords, precision=6):
    factor = 10 ** precision
    out, prev_lat, prev_lon = [], 0, 0
    for lat, lon in coords:
        ilat, ilon = round(lat * factor), round(lon * factor)
        for delta in (ilat - prev_lat, ilon - prev_lon):
            value = ~(delta << 1) if delta < 0 else delta << 1
            while value >= 0x20:
                out.append(chr((0x20 | (value & 0x1F)) + 63))
                value >>= 5
            out.append(chr(value + 63))
        prev_lat, prev_lon = ilat, ilon
    return "".join(out)


def straight_route(start, end, steps=200, mph=60, source="test"):
    """A straight route sampled densely, driven at a constant speed."""
    coords = [
        (start[0] + (end[0] - start[0]) * i / steps, start[1] + (end[1] - start[1]) * i / steps)
        for i in range(steps + 1)
    ]
    miles = cumulative_miles(coords)
    return Route(coords, miles, [m / mph * 3600 for m in miles], source)


def calm_series(hours, wind=5.0, rain=0.0, snow=0.0):
    return {
        "wind": [wind] * hours, "gust": [wind * 1.5] * hours, "rain": [rain] * hours,
        "snow": [snow] * hours, "temp": [50.0] * hours, "code": [0] * hours,
    }


def departure_soon():
    return (datetime.now(timezone.utc) + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)


class FakeForecast(Forecast):
    """Weather decided by a function of (lat, lon) so tests can paint storms on the map."""

    def __init__(self, points, start, hours, painter):
        series = [calm_series(hours) for _ in points]
        for s, (lat, lon) in zip(series, points):
            painter(s, lat, lon)
        super().__init__(start, hours, series)
