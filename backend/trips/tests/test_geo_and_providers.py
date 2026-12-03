from datetime import datetime, timezone
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase

from trips import geo
from trips.services import http, routing, weather
from trips.services.http import UpstreamError

from .helpers import calm_series, encode_polyline, straight_route


class GeoTests(SimpleTestCase):
    def test_decodes_real_valhalla_shape_prefix(self):
        # First point of a real Valhalla response for downtown Dallas -> Fort Worth.
        lat, lon = geo.decode_polyline("oono}@bd_swD")[0]
        self.assertAlmostEqual(lat, 32.7767, delta=0.002)
        self.assertAlmostEqual(lon, -96.7970, delta=0.002)

    def test_encode_decode_round_trip(self):
        coords = [(32.7767, -96.797), (33.1, -97.2), (39.74, -104.99)]
        decoded = geo.decode_polyline(encode_polyline(coords))
        for (a, b), (c, d) in zip(coords, decoded):
            self.assertAlmostEqual(a, c, places=5)
            self.assertAlmostEqual(b, d, places=5)

    def test_haversine_dallas_denver(self):
        self.assertAlmostEqual(geo.haversine_mi((32.7767, -96.797), (39.7392, -104.9903)), 663, delta=5)

    def test_point_along_and_offset(self):
        coords = [(0, 0), (0, 1)]
        cum = geo.cumulative_miles(coords)
        mid = geo.point_along(coords, cum, cum[-1] / 2)
        self.assertAlmostEqual(mid[1], 0.5, places=6)
        north = geo.offset_point((0, 0), 0, 69.09)
        self.assertAlmostEqual(north[0], 1.0, places=2)

    def test_simplify_keeps_ends_and_drops_collinear(self):
        coords = [(0, i / 100) for i in range(101)]
        self.assertEqual(geo.simplify_indices(coords), [0, 100])


class ValhallaParsingTests(SimpleTestCase):
    def _trip(self):
        coords = [(32.0, -97.0), (32.0, -97.5), (32.0, -98.0), (32.5, -98.0)]
        return {
            "legs": [{
                "shape": encode_polyline(coords),
                "maneuvers": [
                    {"begin_shape_index": 0, "end_shape_index": 2, "time": 1800, "length": 58.6, "street_names": ["I 20"]},
                    {"begin_shape_index": 2, "end_shape_index": 3, "time": 900, "length": 34.5, "street_names": ["US 183"]},
                    {"begin_shape_index": 3, "end_shape_index": 3, "time": 0, "length": 0},
                ],
            }],
        }

    def test_time_is_spread_over_shape_points(self):
        route = routing._valhalla_route(self._trip())
        self.assertAlmostEqual(route.duration_s, 2700)
        self.assertAlmostEqual(route.cum_seconds[1], 900, delta=1)
        self.assertEqual(route.roads, ["I 20", "US 183"])

    def test_fetch_uses_truck_costing_and_weight(self):
        with mock.patch.object(routing, "get_json", return_value={"trip": self._trip(), "alternates": [{"trip": self._trip()}]}) as get:
            routes = routing.fetch_valhalla((32, -97), (32.5, -98), load_lb=44_092)
        body = get.call_args[0][1]["json"]
        self.assertIn('"costing": "truck"', body)
        self.assertIn('"weight": 20.0', body)
        self.assertEqual(len(routes), 2)


class OsrmParsingTests(SimpleTestCase):
    def test_speeds_are_capped_for_trucks(self):
        coords = [(32.0, -97.0), (32.0, -97.1), (32.0, -97.2)]
        seg = geo.haversine_mi(coords[0], coords[1]) * routing.METERS_PER_MILE
        route = routing._osrm_route({
            "geometry": encode_polyline(coords),
            "legs": [{"annotation": {"distance": [seg, seg], "duration": [seg / 40, seg / 20]}}],  # ~90 and ~45 mph
        })
        mph_first = (route.cum_miles[1]) / (route.cum_seconds[1] / 3600)
        mph_second = (route.cum_miles[2] - route.cum_miles[1]) / ((route.cum_seconds[2] - route.cum_seconds[1]) / 3600)
        self.assertAlmostEqual(mph_first, 65, places=3)
        self.assertAlmostEqual(mph_second, 44.7, delta=0.5)


class AlternativeRouteTests(SimpleTestCase):
    def test_creates_extra_options_when_engine_returns_one(self):
        base = straight_route((32, -97), (35, -101))
        detours = iter([
            straight_route((32, -97), (35, -101)),             # same road: rejected as a duplicate
            routing.Route(*self._bent((32, -97), (34.2, -98.3), (35, -101)), "valhalla"),
            routing.Route(*self._bent((32, -97), (32.9, -99.9), (35, -101)), "valhalla"),
        ])

        def fake_valhalla(origin, destination, load_lb, via=None, alternates=2):
            return [base] if via is None else [next(detours)]

        with mock.patch.object(routing, "fetch_valhalla", side_effect=fake_valhalla):
            routes = routing.get_routes((32, -97), (35, -101), 30_000)
        self.assertEqual(len(routes), 3)
        self.assertEqual(routes[0].duration_s, min(r.duration_s for r in routes))

    def test_falls_back_to_osrm(self):
        with mock.patch.object(routing, "fetch_valhalla", side_effect=UpstreamError("down")), \
             mock.patch.object(routing, "fetch_osrm", return_value=[straight_route((32, -97), (33, -98))]) as osrm:
            routes = routing.get_routes((32, -97), (33, -98), 30_000, wanted=1)
        self.assertEqual(len(routes), 1)
        osrm.assert_called()

    @staticmethod
    def _bent(a, via, b):
        first = straight_route(a, via, steps=100)
        second = straight_route(via, b, steps=100)
        coords = first.coords + second.coords[1:]
        miles = geo.cumulative_miles(coords)
        return coords, miles, [m / 60 * 3600 for m in miles]


class OpenMeteoTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def _payload(self, n):
        hourly = {
            "time": ["2026-12-04T00:00", "2026-12-04T01:00", "2026-12-04T02:00"],
            "wind_speed_10m": [10, 20, 40], "wind_gusts_10m": [15, 30, 55],
            "rain": [0, 2.54, 12.7], "showers": [0, 0, 0], "snowfall": [0, 0, 2.54],
            "temperature_2m": [40, 41, 42], "weather_code": [0, 61, 71],
        }
        loc = {"latitude": 32.78, "longitude": -96.8, "hourly": hourly}
        return loc if n == 1 else [loc] * n

    @mock.patch("trips.services.weather.datetime")
    def test_parses_units_and_interpolates(self, fake_dt):
        fake_dt.now.return_value = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)
        with mock.patch.object(weather, "get_json", return_value=self._payload(1)):
            f = weather.fetch_forecast([(32.78, -96.8)], datetime(2026, 12, 4, 0, tzinfo=timezone.utc),
                                       datetime(2026, 12, 4, 2, tzinfo=timezone.utc))
        at = f.at_time(0, datetime(2026, 12, 4, 0, 30, tzinfo=timezone.utc))
        self.assertAlmostEqual(at.wind_mph, 15)          # halfway between 10 and 20
        self.assertAlmostEqual(at.rain_in, 0.1)          # 2.54 mm in the hour ending 01:00
        self.assertAlmostEqual(f.at_time(0, datetime(2026, 12, 4, 2, tzinfo=timezone.utc)).snow_in, 1.0)

    @mock.patch("trips.services.weather.datetime")
    def test_requests_whole_days_from_midnight_utc(self, fake_dt):
        fake_dt.now.return_value = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)
        with mock.patch.object(weather, "get_json", return_value=self._payload(1)) as get:
            f = weather.fetch_forecast([(32.78, -96.8)], datetime(2026, 12, 4, 13, 30, tzinfo=timezone.utc),
                                       datetime(2026, 12, 5, 20, tzinfo=timezone.utc))
        params = get.call_args.args[1]
        self.assertEqual(params["start_hour"], "2026-12-04T00:00")
        self.assertEqual(params["end_hour"], "2026-12-06T23:00")
        self.assertEqual(f.start, datetime(2026, 12, 4, tzinfo=timezone.utc))

    @mock.patch("trips.services.weather.datetime")
    def test_cached_locations_are_not_fetched_again(self, fake_dt):
        fake_dt.now.return_value = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)
        start = datetime(2026, 12, 4, 6, tzinfo=timezone.utc)
        end = datetime(2026, 12, 4, 20, tzinfo=timezone.utc)
        with mock.patch.object(weather, "get_json", side_effect=lambda url, params, **kw: self._payload(
                len(params["latitude"].split(",")))) as get:
            weather.fetch_forecast([(32.8, -96.8), (33.0, -97.0)], start, end)
            f = weather.fetch_forecast([(33.0, -97.0), (34.0, -98.0)], start, end)
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args.args[1]["latitude"], "34.000")  # only the new point
        self.assertEqual(len(f.series), 2)

    @mock.patch("trips.services.weather.datetime")
    def test_rejects_trips_beyond_the_forecast(self, fake_dt):
        fake_dt.now.return_value = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)
        with self.assertRaises(UpstreamError):
            weather.fetch_forecast([(32.78, -96.8)], datetime(2026, 12, 18, tzinfo=timezone.utc),
                                   datetime(2026, 12, 21, tzinfo=timezone.utc))

    def test_calm_series_helper_matches_forecast_shape(self):
        f = weather.Forecast(datetime(2026, 12, 4, tzinfo=timezone.utc), 3, [calm_series(3)])
        far_future = datetime(2026, 12, 9, tzinfo=timezone.utc)
        self.assertEqual(f.at_time(0, far_future).wind_mph, 5.0)  # clamped to the last hour

    def test_rate_limit_gives_a_readable_error(self):
        resp = mock.Mock(status_code=429, text="Daily API request limit exceeded")
        with mock.patch.object(http.session, "get", return_value=resp):
            with self.assertRaisesRegex(UpstreamError, "rate-limiting"):
                http.get_json("https://api.open-meteo.com/v1/forecast", {})
