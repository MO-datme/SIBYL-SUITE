"""Router behaviour with fake sources: priority, parallel fallback, cross-checks, cache of any age."""
import os
import tempfile
import time
import unittest
from datetime import date, timedelta
from unittest import mock

os.environ.setdefault("SIBYL_HOME", tempfile.mkdtemp(prefix="sibyl-test-"))

from sibyl.markets import data  # noqa: E402


def bars(scale=1.0, n=40):
    start = date.today() - timedelta(days=n)
    return [data.Bar((start + timedelta(days=i)).isoformat(), None, None, None, (100 + i) * scale) for i in range(n)]


def ok(scale=1.0, delay=0.0):
    def fn(m, iv):
        time.sleep(delay)
        return bars(scale), False
    return fn


def fail(kind="network"):
    def fn(m, iv):
        raise data.SourceError(kind, "boom")
    return fn


def crash(m, iv):
    raise RuntimeError("parser bug")


class RouterTests(unittest.TestCase):
    def route(self, **fns):
        provs = {k: (k.upper(), f) for k, f in fns.items()}
        return mock.patch.multiple(data, PROVIDERS={**data.PROVIDERS, **provs},
                                   ROUTES={**data.ROUTES, "crypto": list(fns)})

    def router(self):
        r = data.Router()
        r.cache_dir = __import__("pathlib").Path(tempfile.mkdtemp())
        r.CHECK_WAIT = 2.0
        return r

    def test_best_ranked_source_wins_and_is_cross_checked(self):
        with self.route(a=ok(delay=0.3), b=ok(1.001), c=ok()):
            s = self.router().history(data.Market("X-USD", "", "crypto"))
        self.assertEqual(s.source, "A")
        self.assertIn("agree", s.note)
        self.assertEqual(s.status, "")

    def test_falls_through_failures_and_crashes(self):
        with self.route(a=fail(), b=crash, c=fail("rate_limited"), d=ok(), e=ok()):
            r = self.router()
            s = r.history(data.Market("X-USD", "", "crypto"))
        self.assertEqual(s.source, "D")
        kinds = {a.source: a.kind for a in s.attempts}
        self.assertEqual(kinds["A"], "network")
        self.assertEqual(kinds["B"], "invalid")
        self.assertIn("c", r.cooldown)

    def test_disagreement_is_flagged(self):
        with self.route(a=ok(), b=ok(1.10)):
            s = self.router().history(data.Market("X-USD", "", "crypto"))
        self.assertTrue(s.ok)
        self.assertEqual(s.status, "disputed")
        self.assertEqual(s.headline, "Sources disagree")

    def test_single_source_says_not_cross_checked(self):
        with self.route(a=ok(), b=fail()):
            s = self.router().history(data.Market("X-USD", "", "crypto"))
        self.assertIn("Not cross-checked", s.note)

    def test_old_cache_used_when_every_source_fails(self):
        r = self.router()
        m = data.Market("X-USD", "", "crypto")
        with self.route(a=ok()):
            r.history(m)
        p = r._cache_path(m, "1d")
        d = __import__("json").loads(p.read_text())
        d["fetched_at"] -= 30 * 86400
        p.write_text(__import__("json").dumps(d))
        with self.route(a=fail(), b=fail("server")):
            s = r.history(m)
        self.assertTrue(s.ok)
        self.assertEqual(s.status, "cached")

    def test_unofficial_sources_can_be_turned_off(self):
        with self.route(yahoo_q1=ok(), b=fail()), mock.patch.dict(data._session_keys, {"unofficial": "0"}):
            s = self.router().history(data.Market("X-USD", "", "crypto"))
        self.assertFalse(s.ok)
        self.assertEqual(s.attempts[0].kind, "setup")

    def test_every_catalogue_market_has_a_route(self):
        for m in data.CATALOGUE:
            keys = data.ROUTES.get(m.kind, [])
            self.assertGreaterEqual(len(keys), 2, m.symbol)
            self.assertTrue(all(k in data.PROVIDERS for k in keys), m.symbol)

    def test_rates_compare_in_points(self):
        a = [data.Bar("2025-01-02", None, None, None, 4.50)]
        b = [data.Bar("2025-01-02", None, None, None, 4.52)]
        n, gap = data.compare(a, b, "rate")
        self.assertEqual(n, 1)
        self.assertAlmostEqual(gap, 0.02)

    def test_string_volumes_are_cleaned(self):
        out = data.clean([data.Bar("2025-01-01", "1", "2", "0.5", "1.5", "12")])
        self.assertEqual(out[0].volume, 12.0)


if __name__ == "__main__":
    unittest.main()
