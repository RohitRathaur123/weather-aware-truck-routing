from datetime import datetime, timedelta, timezone
from unittest import mock

from django.test import SimpleTestCase
from rest_framework.test import APIClient

from trips import planner, risk
from trips.services.weather import Forecast

from .helpers import FakeForecast, calm_series, departure_soon, straight_route

ORIGIN = {"label": "Dallas, TX", "lat": 32.7767, "lon": -96.797}
DEST = {"label": "Amarillo, TX", "lat": 35.222, "lon": -101.8313}


def three_routes(*_args, **_kwargs):
    """Fast route through a storm, a slower clean route, and a middle one."""
    fast = straight_route((32.7767, -96.797), (35.222, -101.8313), mph=62)
    north = straight_route((32.7767, -96.797), (35.222, -101.8313), mph=55)
    north.coords = [(lat + 0.6 * min(i, len(north.coords) - 1 - i) / 100, lon) for i, (lat, lon) in enumerate(north.coords)]
    south = straight_route((32.7767, -96.797), (35.222, -101.8313), mph=58)
    south.coords = [(lat - 0.4 * min(i, len(south.coords) - 1 - i) / 100, lon) for i, (lat, lon) in enumerate(south.coords)]
    return [fast, south, north]


def storm_on_direct_line(series, lat, lon):
    # A band of severe wind sitting on the direct line near the middle of the trip.
    expected_lat = 32.7767 + (35.222 - 32.7767) * (lon - -96.797) / (-101.8313 - -96.797)
    if -99.8 < lon < -98.8 and abs(lat - expected_lat) < 0.15:
        series["wind"] = [48.0] * len(series["wind"])


class PlannerTests(SimpleTestCase):
    def _plan(self, painter, load=36_000, interval=25):
        def fake_fetch(points, start, end):
            start = start.replace(minute=0, second=0, microsecond=0)
            hours = int((end - start).total_seconds() // 3600) + 2
            return FakeForecast(points, start, hours, painter)

        with mock.patch.object(planner, "get_routes", side_effect=three_routes), \
             mock.patch.object(planner, "fetch_forecast", side_effect=fake_fetch):
            return planner.plan_trip(ORIGIN, DEST, departure_soon(), load, interval)

    def test_avoids_the_storm_even_though_it_is_slower(self):
        result = self._plan(storm_on_direct_line)
        by_label = {r["label"]: r for r in result["routes"]}
        self.assertGreater(by_label["A"]["score"]["miles_by_level"][risk.NO_TRAVEL], 0)
        self.assertNotEqual(result["recommended"], "A")
        best = by_label[result["recommended"]]
        self.assertEqual(best["score"]["miles_by_level"][risk.NO_TRAVEL], 0)
        self.assertTrue(any("No Travel" in r for r in best["reasons"]))

    def test_calm_weather_picks_fastest(self):
        result = self._plan(lambda *a: None)
        self.assertEqual(result["recommended"], "A")
        self.assertIn("fastest", result["routes"][0]["reasons"][0])

    def test_checkpoints_follow_interval_and_cover_the_route(self):
        result = self._plan(lambda *a: None, interval=50)
        route = result["routes"][0]
        miles = [c["mile"] for c in route["checkpoints"]]
        self.assertEqual(miles[:3], [0, 50, 100])
        self.assertAlmostEqual(miles[-1], route["distance_mi"], delta=0.1)
        self.assertAlmostEqual(sum(route["score"]["miles_by_level"]), route["distance_mi"], delta=0.5)

    def test_etas_increase_along_the_route(self):
        result = self._plan(lambda *a: None, interval=10)
        etas = [c["eta"] for c in result["routes"][0]["checkpoints"]]
        self.assertEqual(etas, sorted(etas))

    def test_light_load_is_not_stopped_by_the_same_wind(self):
        result = self._plan(storm_on_direct_line, load=20_000)
        fast = next(r for r in result["routes"] if r["label"] == "A")
        self.assertEqual(fast["score"]["miles_by_level"][risk.NO_TRAVEL], 0)
        self.assertGreater(fast["score"]["miles_by_level"][risk.SEVERE], 0)

    def test_heatmap_shape(self):
        result = self._plan(lambda *a: None)
        heat = result["heatmap"]
        self.assertEqual(len(heat["layers"]["overall"]), planner.HEATMAP_HOURS + 1)
        self.assertEqual(len(heat["layers"]["overall"][0]), len(heat["points"]))
        self.assertLessEqual(len(heat["points"]), 300)

    def test_heatmap_hours_count_from_departure(self):
        start = datetime(2026, 12, 4, tzinfo=timezone.utc)
        series = calm_series(80)
        series["wind"] = [float(h) for h in range(80)]  # wind in mph equals the forecast hour
        departure = start + timedelta(hours=12)
        heat = planner._heatmap_json(Forecast(start, 80, [series]), [(32.8, -96.8)], [0], departure, 20_000)
        self.assertEqual(heat["start"], departure.isoformat())
        self.assertEqual([frame[0] for frame in heat["layers"]["wind"][:2]], [12, 13])

    def test_corridor_points_sit_on_a_shared_lattice(self):
        route = straight_route((32.7767, -96.797), (35.222, -101.8313))
        once = planner.corridor_points([route])
        twice = planner.corridor_points([route, route])
        self.assertEqual(once, twice)  # a duplicate route adds no new points
        for lat, lon in once:
            self.assertAlmostEqual(lat / 0.2, round(lat / 0.2), places=6)
            self.assertAlmostEqual(lon / 0.2, round(lon / 0.2), places=6)

    def test_long_trips_stay_under_the_point_budget(self):
        routes = [straight_route((34.05 + shift, -118.24), (40.71 + shift, -74.0), steps=600) for shift in (-1, 0, 1)]
        self.assertLessEqual(len(planner.corridor_points(routes)), 300)


class ApiTests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()

    def body(self, **overrides):
        data = {"origin": ORIGIN, "destination": DEST, "departure": departure_soon().isoformat(),
                "load_lb": 30_000, "interval_mi": 25}
        data.update(overrides)
        return data

    def test_rejects_past_departure(self):
        past = (departure_soon() - timedelta(days=1)).isoformat()
        resp = self.client.post("/api/plan/", self.body(departure=past), format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("departure", resp.json())

    def test_rejects_unknown_interval(self):
        resp = self.client.post("/api/plan/", self.body(interval_mi=30), format="json")
        self.assertEqual(resp.status_code, 400)

    def test_plan_endpoint(self):
        fake = {"routes": [], "recommended": "A"}
        with mock.patch.object(planner, "plan_trip", return_value=fake) as plan_trip:
            resp = self.client.post("/api/plan/", self.body(), format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(plan_trip.call_args.kwargs["interval_mi"], 25)

    def test_upstream_failure_is_a_502(self):
        from trips.services.http import UpstreamError

        with mock.patch.object(planner, "plan_trip", side_effect=UpstreamError("Routing is down")):
            resp = self.client.post("/api/plan/", self.body(), format="json")
        self.assertEqual(resp.status_code, 502)
        self.assertEqual(resp.json()["detail"], "Routing is down")
