"""Tests for the speculative price projection (sibyl/markets/projection.py)."""
import math
import random
import unittest
from datetime import date, timedelta

from sibyl.markets import projection


def days(n, start=date(2025, 1, 6)):
    return [(start + timedelta(days=i)).isoformat() for i in range(n)]


class Projection(unittest.TestCase):
    def test_steady_uptrend_rises(self):
        rng = random.Random(1)
        closes = [100 * math.exp(0.002 * i + rng.gauss(0, 0.004)) for i in range(120)]
        pr = projection.project(closes, days(120), 20, "1d", "crypto")
        self.assertIsNotNone(pr)
        self.assertEqual(pr.horizon, 20)
        self.assertGreater(pr.median[-1], pr.median[0])
        self.assertGreater(pr.median[0], closes[-1])
        self.assertGreater(pr.drift_pct_year, 0)
        self.assertLessEqual(pr.drift_pct_year, 50.0 + 1e-6)   # capped
        self.assertEqual(closes[-1], pr.start_price)

    def test_bands_contain_median_and_widen(self):
        rng = random.Random(2)
        closes = [50.0]
        for _ in range(150):
            closes.append(closes[-1] * math.exp(rng.gauss(0.0005, 0.02)))
        pr = projection.project(closes, days(151), 30, "1d", "stock")
        narrow, wide = pr.bands
        self.assertEqual((narrow.prob, wide.prob), (0.5, 0.8))
        for k in range(pr.horizon):
            self.assertLess(wide.lower[k], narrow.lower[k])
            self.assertLess(narrow.lower[k], pr.median[k])
            self.assertLess(pr.median[k], narrow.upper[k])
            self.assertLess(narrow.upper[k], wide.upper[k])
        widths = [u / lo for u, lo in zip(wide.upper, wide.lower)]
        self.assertTrue(all(b > a for a, b in zip(widths, widths[1:])))
        self.assertIn("Not a forecast", pr.caption())

    def test_flat_noise_is_near_flat(self):
        rng = random.Random(3)
        closes = [100 * math.exp(rng.gauss(0, 0.01)) for _ in range(200)]   # mean-reverting noise, no trend
        pr = projection.project(closes, days(200), 40, "1d", "crypto", lookback=180)
        self.assertLess(abs(pr.median[-1] / closes[-1] - 1), 0.01)

    def test_too_few_bars(self):
        self.assertIsNone(projection.project([100.0 + i for i in range(20)], days(20), 10, "1d"))
        self.assertIsNone(projection.project([100.0] * 40, days(40), 0, "1d"))

    def test_does_not_alter_input(self):
        closes = [100.0 + i for i in range(60)]
        before = list(closes)
        projection.project(closes, days(60), 10, "1d")
        self.assertEqual(closes, before)

    def test_weekdays_for_stocks(self):
        out = projection.future_times("2025-01-10", 6, "1d", "stock")   # a Friday
        self.assertEqual(out, ["2025-01-13", "2025-01-14", "2025-01-15", "2025-01-16", "2025-01-17", "2025-01-20"])
        self.assertTrue(all(date.fromisoformat(d).weekday() < 5 for d in projection.future_times("2025-01-10", 30)))

    def test_crypto_every_day(self):
        out = projection.future_times("2025-01-10", 3, "1d", "crypto")
        self.assertEqual(out, ["2025-01-11", "2025-01-12", "2025-01-13"])

    def test_hourly_steps(self):
        out = projection.future_times("2025-01-10T22:00", 3, "1h", "crypto")
        self.assertEqual(out, ["2025-01-10T23:00", "2025-01-11T00:00", "2025-01-11T01:00"])
        self.assertEqual(projection.future_times("2025-01-10T23:00", 1, None, "stock"), ["2025-01-13T00:00"])

    def test_weekly_and_monthly_steps(self):
        self.assertEqual(projection.future_times("2025-01-10", 2, "1w"), ["2025-01-17", "2025-01-24"])
        self.assertEqual(projection.future_times("2025-01-31", 3, "1mo"), ["2025-02-28", "2025-03-31", "2025-04-30"])
        self.assertEqual(projection.future_times("2025-12-15", 1, "1mo"), ["2026-01-15"])

    def test_horizon_and_lookback(self):
        self.assertEqual(projection.horizon_for(10), 5)
        self.assertEqual(projection.horizon_for(260), 57)
        self.assertEqual(projection.lookback_for(22, 1000), 60)
        self.assertEqual(projection.lookback_for(2000, 3000), 250)
        self.assertEqual(projection.lookback_for(260, 100), 99)


if __name__ == "__main__":
    unittest.main()
