from django.test import SimpleTestCase

from trips import risk
from trips.risk import HIGH, LOW, MODERATE, NO_TRAVEL, SEVERE


class ThresholdTests(SimpleTestCase):
    def test_wind_bands(self):
        cases = [(0, LOW), (24.9, LOW), (25, MODERATE), (34.9, MODERATE), (35, HIGH), (44.9, HIGH),
                 (45, SEVERE), (54.9, SEVERE), (55, NO_TRAVEL), (80, NO_TRAVEL)]
        for mph, expected in cases:
            with self.subTest(mph=mph):
                self.assertEqual(risk.wind_level(mph), expected)

    def test_rain_bands(self):
        cases = [(0, LOW), (0.09, LOW), (0.10, MODERATE), (0.25, HIGH), (0.49, HIGH),
                 (0.50, SEVERE), (1.00, SEVERE), (1.01, NO_TRAVEL)]
        for inches, expected in cases:
            with self.subTest(inches=inches):
                self.assertEqual(risk.rain_level(inches), expected)

    def test_snow_bands(self):
        cases = [(0.4, LOW), (0.5, MODERATE), (1.0, HIGH), (2.0, SEVERE), (3.0, SEVERE), (3.1, NO_TRAVEL)]
        for inches, expected in cases:
            with self.subTest(inches=inches):
                self.assertEqual(risk.snow_level(inches), expected)


class LoadRuleTests(SimpleTestCase):
    def test_55_mph_is_no_travel_for_any_load(self):
        self.assertEqual(risk.wind_level_for_load(55, 5_000), NO_TRAVEL)

    def test_45_to_54_mph_heavy_load_is_no_travel(self):
        self.assertEqual(risk.wind_level_for_load(50, 30_001), NO_TRAVEL)
        self.assertEqual(risk.wind_level_for_load(50, 30_000), SEVERE)  # rule says "more than"

    def test_35_to_44_mph_very_heavy_load_is_severe(self):
        self.assertEqual(risk.wind_level_for_load(40, 40_001), SEVERE)
        self.assertEqual(risk.wind_level_for_load(40, 40_000), HIGH)

    def test_load_never_lowers_risk(self):
        for mph in range(0, 70, 3):
            for load in (1_000, 35_000, 80_000):
                self.assertGreaterEqual(risk.wind_level_for_load(mph, load), risk.wind_level(mph))


class AssessTests(SimpleTestCase):
    def test_worst_condition_wins(self):
        a = risk.assess(wind_mph=10, rain_in=0.3, snow_in=1.2, load_lb=20_000)
        self.assertEqual(a.level, HIGH)
        self.assertEqual(a.driver, "snow")

    def test_calm_weather(self):
        a = risk.assess(5, 0, 0, 80_000)
        self.assertEqual((a.level, a.driver, a.name), (LOW, "none", "Low"))

    def test_load_adjustment_is_explained(self):
        a = risk.assess(48, 0, 0, 36_000)
        self.assertEqual(a.level, NO_TRAVEL)
        self.assertTrue(a.load_adjusted)
        self.assertIn("36,000 lb", a.notes[0])


class HeatScoreTests(SimpleTestCase):
    def test_band_boundaries_line_up_with_levels(self):
        self.assertAlmostEqual(risk.heat_scores(35, 0, 0, 1_000)["wind"], 0.5)
        self.assertAlmostEqual(risk.heat_scores(0, 0.5, 0, 1_000)["rain"], 0.75)
        self.assertEqual(risk.heat_scores(0, 0, 9, 1_000)["snow"], 1.0)

    def test_overall_includes_load_rule(self):
        light = risk.heat_scores(46, 0, 0, 10_000)["overall"]
        heavy = risk.heat_scores(46, 0, 0, 35_000)["overall"]
        self.assertLess(light, 1.0)
        self.assertEqual(heavy, 1.0)
