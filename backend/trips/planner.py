"""
Turns origin/destination/departure/load into three scored route options.

1. Ask the routing engine for three distinct routes.
2. Drop a checkpoint every N miles and work out when the truck gets there.
3. Look up the forecast for that place at that time and apply the risk rules.
4. Rank the routes: fewest No Travel miles, then Severe, then High, then the
   lowest average risk, then the shortest drive time.
5. Score a weather grid around the routes for every hour from departure to
   +48 h, for the heatmap slider.
"""
from dataclasses import dataclass
from datetime import timedelta

from . import risk
from .geo import bearing_deg, interpolate, offset_point, point_along, simplify_indices
from .services.routing import get_routes
from .services.weather import fetch_forecast

HEATMAP_HOURS = 48
ROUTE_LABELS = "ABC"


@dataclass
class Checkpoint:
    mile: float
    lat: float
    lon: float
    eta: object  # aware datetime
    weather_point: int = 0
    assessment: object = None
    conditions: object = None


def build_checkpoints(route, departure, interval_mi):
    total = route.distance_mi
    miles = [float(m) for m in range(0, int(total), interval_mi)]
    if total - miles[-1] > 0.5:
        miles.append(total)
    else:
        miles[-1] = total  # destination closer than half a mile past the last stop
    out = []
    for m in miles:
        lat, lon = point_along(route.coords, route.cum_miles, m)
        seconds = interpolate(route.cum_miles, route.cum_seconds, m)
        out.append(Checkpoint(mile=m, lat=lat, lon=lon, eta=departure + timedelta(seconds=seconds)))
    return out


def owned_miles(checkpoints):
    """Each checkpoint stands for the stretch of road closer to it than to its neighbours."""
    miles = [c.mile for c in checkpoints]
    spans = []
    for i, m in enumerate(miles):
        start = 0.0 if i == 0 else (miles[i - 1] + m) / 2
        end = miles[-1] if i == len(miles) - 1 else (m + miles[i + 1]) / 2
        spans.append((start, end))
    return spans


def score_route(checkpoints):
    by_level = [0.0] * 5
    weighted = 0.0
    profile = []
    for cp, (start, end) in zip(checkpoints, owned_miles(checkpoints)):
        length = end - start
        by_level[cp.assessment.level] += length
        weighted += cp.assessment.level * length
        if profile and profile[-1]["level"] == cp.assessment.level:
            profile[-1]["to_mile"] = round(end, 1)
        else:
            profile.append({"from_mile": round(start, 1), "to_mile": round(end, 1), "level": cp.assessment.level})
    total = checkpoints[-1].mile or 1.0
    return {
        "miles_by_level": [round(m, 1) for m in by_level],
        "average_risk": round(weighted / total, 3),
        "worst_level": max(cp.assessment.level for cp in checkpoints),
        "profile": profile,
    }


# Average risks closer than this (on the 0-4 scale) count as equal. Without it a
# longer route looks "safer" just because the same bad stretch is averaged over
# more miles, and it would beat a much faster route with exactly the same exposure.
AVG_RISK_TIE = 0.1
SERIOUS_LEVELS = ((risk.NO_TRAVEL, "No Travel"), (risk.SEVERE, "Severe"), (risk.HIGH, "High-risk"))


def _serious_miles(summary):
    m = summary["score"]["miles_by_level"]
    return tuple(m[level] for level, _ in SERIOUS_LEVELS)


def rank_routes(summaries):
    """
    Fewest No Travel, Severe and High miles first, then lowest average risk, then
    the shortest drive time. Routes whose average risk is within AVG_RISK_TIE of
    the safest one in their group are a tie, so drive time decides between them.
    """
    remaining = sorted(summaries, key=lambda s: (_serious_miles(s), s["score"]["average_risk"]))
    ranked = []
    while remaining:
        lead = remaining[0]
        tied = [
            s for s in remaining
            if _serious_miles(s) == _serious_miles(lead)
            and s["score"]["average_risk"] - lead["score"]["average_risk"] < AVG_RISK_TIE
        ]
        ranked += sorted(tied, key=lambda s: s["duration_s"])
        remaining = [s for s in remaining if s not in tied]
    return ranked


def _miles_text(miles):
    return f"{miles:,.0f}" if miles >= 1 else f"{miles:.1f}"


def explain(best, others):
    """Short, human-readable reasons the best route won, one per other route."""
    if all(r["score"]["worst_level"] == risk.LOW for r in [best, *others]):
        return ["Weather is low risk on every route, so the fastest one wins."]

    reasons = []
    for other in others:
        name = f"Route {other['label']}"
        for level, word in SERIOUS_LEVELS:
            diff = other["score"]["miles_by_level"][level] - best["score"]["miles_by_level"][level]
            if diff:
                reasons.append(f"{_miles_text(diff)} fewer {word} miles than {name}")
                break
        else:
            ours, theirs = best["score"]["average_risk"], other["score"]["average_risk"]
            minutes = round((other["duration_s"] - best["duration_s"]) / 60)
            if theirs - ours >= AVG_RISK_TIE or minutes <= 0:
                reasons.append(f"Lower average risk than {name} ({ours:.2f} vs {theirs:.2f})")
            else:
                reasons.append(f"About the same weather risk as {name}, and {minutes} min faster")
    return reasons


def corridor_points(routes, spacing_mi=20, side_mi=20, cell_deg=0.2, max_points=300):
    """
    Heatmap grid: points along each route and `side_mi` either side of it,
    snapped to a lattice so overlapping routes share points (and forecasts).
    Long trips get a coarser lattice to stay under `max_points` locations.
    """
    while True:
        seen, points = set(), []
        for route in routes:
            total = route.distance_mi
            d = 0.0
            while d <= total:
                here = point_along(route.coords, route.cum_miles, d)
                ahead = point_along(route.coords, route.cum_miles, min(total, d + 2))
                behind = point_along(route.coords, route.cum_miles, max(0.0, d - 2))
                heading = bearing_deg(behind, ahead)
                for offset in (0, side_mi, -side_mi):
                    p = here if offset == 0 else offset_point(here, (heading + 90) % 360, offset)
                    cell = (round(p[0] / cell_deg), round(p[1] / cell_deg))
                    if cell not in seen:
                        seen.add(cell)
                        points.append((round(cell[0] * cell_deg, 3), round(cell[1] * cell_deg, 3)))
                d += spacing_mi
        if len(points) <= max_points:
            return points
        spacing_mi *= 1.4
        cell_deg *= 1.4


def route_geometry(route):
    keep = simplify_indices(route.coords, tolerance_deg=0.0006)
    return [
        [round(route.coords[i][0], 5), round(route.coords[i][1], 5), round(route.cum_miles[i], 2), round(route.cum_seconds[i])]
        for i in keep
    ]


def plan_trip(origin, destination, departure, load_lb, interval_mi):
    routes = get_routes((origin["lat"], origin["lon"]), (destination["lat"], destination["lon"]), load_lb)
    checkpoints = [build_checkpoints(r, departure, interval_mi) for r in routes]

    # One forecast request covers every checkpoint and the heatmap grid.
    weather_points, index = [], {}

    def point_id(lat, lon):
        key = (round(lat * 20) / 20, round(lon * 20) / 20)  # ~3 mile cells share a forecast
        if key not in index:
            index[key] = len(weather_points)
            weather_points.append(key)
        return index[key]

    for cps in checkpoints:
        for cp in cps:
            cp.weather_point = point_id(cp.lat, cp.lon)
    grid = corridor_points(routes)
    grid_ids = [point_id(lat, lon) for lat, lon in grid]

    last_eta = max(cps[-1].eta for cps in checkpoints)
    forecast = fetch_forecast(weather_points, departure, max(last_eta, departure + timedelta(hours=HEATMAP_HOURS)))

    summaries = []
    for label, route, cps in zip(ROUTE_LABELS, routes, checkpoints):
        for cp in cps:
            cp.conditions = forecast.at_time(cp.weather_point, cp.eta)
            c = cp.conditions
            cp.assessment = risk.assess(c.wind_mph, c.rain_in, c.snow_in, load_lb)
        summaries.append({
            "label": label,
            "source": route.source,
            "roads": route.roads,
            "distance_mi": round(route.distance_mi, 1),
            "duration_s": round(route.duration_s),
            "arrival": cps[-1].eta.isoformat(),
            "score": score_route(cps),
            "checkpoints": [_checkpoint_json(cp) for cp in cps],
            "geometry": route_geometry(route),
        })

    ranked = rank_routes(summaries)
    for rank, s in enumerate(ranked, start=1):
        s["rank"] = rank
        s["recommended"] = rank == 1
    best = ranked[0]
    best["reasons"] = explain(best, ranked[1:])

    warnings = []
    if best["score"]["miles_by_level"][risk.NO_TRAVEL] > 0:
        warnings.append("Every route crosses No Travel conditions. Consider delaying departure.")
    elif best["score"]["miles_by_level"][risk.SEVERE] > 0:
        warnings.append("Even the best route has Severe weather. Check conditions before leaving.")

    return {
        "origin": origin,
        "destination": destination,
        "departure": departure.isoformat(),
        "load_lb": load_lb,
        "interval_mi": interval_mi,
        "routes": summaries,
        "recommended": best["label"],
        "warnings": warnings,
        "heatmap": _heatmap_json(forecast, grid, grid_ids, departure, load_lb),
        "levels": risk.LEVEL_NAMES,
    }


def _checkpoint_json(cp):
    c, a = cp.conditions, cp.assessment
    return {
        "mile": round(cp.mile, 1),
        "lat": round(cp.lat, 5),
        "lon": round(cp.lon, 5),
        "eta": cp.eta.isoformat(),
        "level": a.level,
        "driver": a.driver,
        "levels": {"wind": a.wind_level, "rain": a.rain_level, "snow": a.snow_level},
        "notes": a.notes,
        "wind_mph": round(c.wind_mph, 1),
        "gust_mph": round(c.gust_mph, 1),
        "rain_in": round(c.rain_in, 2),
        "snow_in": round(c.snow_in, 2),
        "temp_f": round(c.temp_f),
        "weather_code": c.weather_code,
    }


def _heatmap_json(forecast, grid, grid_ids, departure, load_lb):
    """
    Scores 0-100 per metric for every hour from departure to +48 h, laid out as
    [hour][point] so the slider only has to swap one array.
    """
    layers = {"overall": [], "wind": [], "rain": [], "snow": []}
    for h in range(HEATMAP_HOURS + 1):
        when = departure + timedelta(hours=h)
        frame = {k: [] for k in layers}
        for pid in grid_ids:
            c = forecast.at_time(pid, when)
            scores = risk.heat_scores(c.wind_mph, c.rain_in, c.snow_in, load_lb)
            for k in layers:
                frame[k].append(round(scores[k] * 100))
        for k in layers:
            layers[k].append(frame[k])
    return {
        "start": departure.isoformat(),  # hour 0 of the slider is the departure time
        "points": [[lat, lon] for lat, lon in grid],
        "layers": layers,
    }
