"""
Route options from a public routing engine.

Valhalla is the primary source because it has a real truck profile (it routes
around low bridges and weight limits, and uses truck speeds). OSRM is the
fallback; it only has a car profile, so its speeds are capped at a truck-ish
65 mph. If an engine returns fewer than three distinct routes, extra options
are created by forcing the route through a point to either side of the
direct line.
"""
import json
import logging
from collections import Counter
from dataclasses import dataclass, field

from django.conf import settings

from ..geo import bearing_deg, cumulative_miles, decode_polyline, haversine_mi, offset_point, point_along
from .http import UpstreamError, get_json

log = logging.getLogger(__name__)

TRUCK_SPEED_CAP_MPH = 65
LB_PER_METRIC_TON = 2204.62
METERS_PER_MILE = 1609.344


@dataclass
class Route:
    coords: list            # [(lat, lon), ...]
    cum_miles: list         # distance from origin at each point
    cum_seconds: list       # drive time from origin at each point
    source: str
    roads: list = field(default_factory=list)  # main roads, for a readable summary

    @property
    def distance_mi(self):
        return self.cum_miles[-1]

    @property
    def duration_s(self):
        return self.cum_seconds[-1]


# --- Valhalla ----------------------------------------------------------------

def _valhalla_route(trip):
    leg = trip["legs"][0]
    coords = decode_polyline(leg["shape"])
    cum_mi = cumulative_miles(coords)
    seconds = [0.0] * len(coords)
    road_miles = Counter()

    # Spread each maneuver's time over its shape points in proportion to distance.
    for m in leg["maneuvers"]:
        b, e = m["begin_shape_index"], m["end_shape_index"]
        span = cum_mi[e] - cum_mi[b]
        for i in range(b + 1, e + 1):
            share = (cum_mi[i] - cum_mi[i - 1]) / span if span > 0 else 1 / max(e - b, 1)
            seconds[i] = m["time"] * share
        for name in m.get("street_names") or []:
            road_miles[name] += m.get("length", 0)

    cum_s = []
    total = 0.0
    for s in seconds:
        total += s
        cum_s.append(total)
    return Route(coords, cum_mi, cum_s, "valhalla", _main_roads(road_miles))


def fetch_valhalla(origin, destination, load_lb, via=None, alternates=2):
    locations = [{"lat": origin[0], "lon": origin[1]}]
    if via:
        locations.append({"lat": via[0], "lon": via[1], "type": "through"})
    locations.append({"lat": destination[0], "lon": destination[1]})
    request = {
        "locations": locations,
        "costing": "truck",
        "costing_options": {"truck": {"weight": round(load_lb / LB_PER_METRIC_TON, 2)}},
        "units": "miles",
        "alternates": 0 if via else alternates,
        "directions_options": {"language": "en-US"},
    }
    data = get_json(settings.VALHALLA_URL, {"json": json.dumps(request)}, timeout=30, cache_seconds=3600)
    if "trip" not in data:
        raise UpstreamError(data.get("error", "Valhalla returned no route"))
    trips = [data["trip"]] + [a["trip"] for a in data.get("alternates", [])]
    return [_valhalla_route(t) for t in trips]


# --- OSRM ----------------------------------------------------------------------

def _osrm_route(route):
    coords = decode_polyline(route["geometry"])
    cum_mi, cum_s = [0.0], [0.0]
    for leg in route["legs"]:
        ann = leg["annotation"]
        for meters, secs in zip(ann["distance"], ann["duration"]):
            miles = meters / METERS_PER_MILE
            if secs > 0 and miles / (secs / 3600) > TRUCK_SPEED_CAP_MPH:
                secs = miles / TRUCK_SPEED_CAP_MPH * 3600
            cum_mi.append(cum_mi[-1] + miles)
            cum_s.append(cum_s[-1] + secs)
    # Annotations have one entry per segment; trim in case the counts drift.
    n = min(len(coords), len(cum_mi))
    return Route(coords[:n], cum_mi[:n], cum_s[:n], "osrm")


def fetch_osrm(origin, destination, via=None):
    points = [origin] + ([via] if via else []) + [destination]
    path = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in points)
    params = {
        "alternatives": "false" if via else "3",
        "overview": "full",
        "geometries": "polyline6",
        "annotations": "distance,duration",
    }
    data = get_json(f"{settings.OSRM_URL}/{path}", params, timeout=30, cache_seconds=3600)
    if data.get("code") != "Ok" or not data.get("routes"):
        raise UpstreamError(data.get("message", "OSRM returned no route"))
    return [_osrm_route(r) for r in data["routes"]]


# --- choosing three distinct options ----------------------------------------

def _main_roads(road_miles, limit=2):
    names = [name for name, _ in road_miles.most_common(6)]
    # Prefer numbered highways ("I 35W", "US 287") for the summary.
    highways = [n for n in names if any(ch.isdigit() for ch in n)]
    return (highways or names)[:limit]


def _samples(route, n=60):
    total = route.distance_mi
    return [point_along(route.coords, route.cum_miles, total * i / (n - 1)) for i in range(n)]


def overlap_ratio(candidate, existing, threshold_mi=1.0):
    """Share of the candidate's length that runs within threshold_mi of the existing route."""
    ours = _samples(candidate)
    theirs = _samples(existing, n=400)
    close = sum(1 for p in ours if min(haversine_mi(p, q) for q in theirs) <= threshold_mi)
    return close / len(ours)


def _add_if_distinct(routes, candidate, max_overlap=0.85):
    if all(overlap_ratio(candidate, r) < max_overlap for r in routes):
        routes.append(candidate)
        return True
    return False


def get_routes(origin, destination, load_lb, wanted=3):
    if haversine_mi(origin, destination) < 1:
        raise UpstreamError("Origin and destination are too close together")

    engines = [
        ("valhalla", lambda via=None: fetch_valhalla(origin, destination, load_lb, via=via)),
        ("osrm", lambda via=None: fetch_osrm(origin, destination, via=via)),
    ]
    last_error = None
    for name, fetch in engines:
        try:
            found = fetch()
        except UpstreamError as exc:
            log.warning("%s routing failed: %s", name, exc)
            last_error = exc
            continue

        routes = []
        for r in found:
            _add_if_distinct(routes, r)

        # Not enough alternatives: push the route through points off to each side.
        if len(routes) < wanted:
            mid = point_along(routes[0].coords, routes[0].cum_miles, routes[0].distance_mi / 2)
            heading = bearing_deg(origin, destination)
            spread = max(8.0, haversine_mi(origin, destination) * 0.12)
            for side, factor in ((90, 1), (270, 1), (90, 2), (270, 2)):
                if len(routes) >= wanted:
                    break
                via = offset_point(mid, (heading + side) % 360, spread * factor)
                try:
                    candidate = fetch(via=via)[0]
                except UpstreamError:
                    continue
                # A detour that adds more than 40% is not a real option for a driver.
                if candidate.distance_mi <= routes[0].distance_mi * 1.4:
                    _add_if_distinct(routes, candidate)

        routes.sort(key=lambda r: r.duration_s)
        return routes[:wanted]

    raise UpstreamError(f"No routing engine could plan this trip ({last_error})")
