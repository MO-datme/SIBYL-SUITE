"""Currency, commodity and rate providers (sibyl.markets.providers_macro), with the network mocked.

Fixtures are cut from real replies fetched in December 2026 (the ECB CSV layout is the documented SDMX csvdata
layout; its values are the ECB reference rates for those days)."""
import unittest
from unittest import mock

from tests import helpers  # noqa: F401  (sets SIBYL_HOME before imports)

FRANKFURTER_USDJPY = {"amount": 1.0, "base": "USD", "start_date": "2026-12-01", "end_date": "2026-12-03",
                      "rates": {"2026-12-01": {"JPY": 159.87}, "2026-12-02": {"JPY": 161.36},
                                "2026-12-03": {"JPY": 160.35}}}
FRED_DGS10 = b"observation_date,DGS10\n1985-11-08,9.84\n1985-11-11,\n1985-11-12,9.81\n"
FRED_WTI_OLD = b"DATE,DCOILWTICO\n2026-11-25,84.02\n2026-11-26,.\n2026-11-27,83.44\n"
ECB_CSV = (b"KEY,FREQ,CURRENCY,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX,TIME_PERIOD,OBS_VALUE\n"
           b"EXR.D.JPY.EUR.SP00.A,D,JPY,EUR,SP00,A,2026-12-14,175.40\n"
           b"EXR.D.JPY.EUR.SP00.A,D,JPY,EUR,SP00,A,2026-12-15,175.60\n"
           b"EXR.D.JPY.EUR.SP00.A,D,JPY,EUR,SP00,A,2026-12-16,176.00\n"
           b"EXR.D.USD.EUR.SP00.A,D,USD,EUR,SP00,A,2026-12-14,1.0840\n"
           b"EXR.D.USD.EUR.SP00.A,D,USD,EUR,SP00,A,2026-12-16,1.0860\n")
TREASURY_CSV = (b'Date,"1 Mo","1.5 Month","2 Mo","3 Mo","4 Mo","6 Mo","1 Yr","2 Yr","3 Yr","5 Yr","7 Yr","10 Yr",'
                b'"20 Yr","30 Yr"\n'
                b"12/16/2026,4.30,4.34,4.40,4.39,4.50,4.58,4.69,4.71,4.70,4.73,4.80,4.90,5.33,5.30\n"
                b"12/15/2026,4.30,4.34,4.39,4.39,4.49,4.58,4.67,4.67,4.66,4.66,4.73,4.84,5.27,5.24\n")
NYFED = {"refRates": [
    {"effectiveDate": "2026-12-16", "type": "EFFR", "percentRate": 4.14, "percentPercentile1": 4.11,
     "percentPercentile25": 4.13, "percentPercentile75": 4.15, "percentPercentile99": 4.20, "targetRateFrom": 4.00,
     "targetRateTo": 4.25, "volumeInBillions": 82, "revisionIndicator": ""},
    {"effectiveDate": "2026-12-15", "type": "EFFR", "percentRate": 4.14, "percentPercentile1": 4.11,
     "percentPercentile25": 4.13, "percentPercentile75": 4.15, "percentPercentile99": 4.20, "targetRateFrom": 4.00,
     "targetRateTo": 4.25, "volumeInBillions": 87, "revisionIndicator": ""}]}


def mk(symbol, kind="fx"):
    from sibyl.markets.data import Market
    return Market(symbol, symbol, kind)


class Parsers(unittest.TestCase):
    def setUp(self):
        from sibyl.markets import providers_macro as pm
        self.pm = pm

    def test_frankfurter_dev_host_and_parse(self):
        with mock.patch("sibyl.core.net.get_json", return_value=FRANKFURTER_USDJPY) as g:
            bars, candles = self.pm.frankfurter_dev(mk("USD/JPY"), "1d")
        self.assertIn("https://api.frankfurter.dev/v1/", g.call_args[0][0])
        self.assertEqual([(b.t, b.close) for b in bars][0], ("2026-12-01", 159.87))
        self.assertFalse(candles)
        with mock.patch("sibyl.core.net.get_json", return_value={**FRANKFURTER_USDJPY, "base": "EUR"}):
            with self.assertRaises(self.pm.SourceError) as cm:
                self.pm.frankfurter_dev(mk("USD/JPY"), "1d")
        self.assertEqual(cm.exception.kind, "invalid")

    def test_daily_only(self):
        for fn in (self.pm.frankfurter_dev, self.pm.ecb, self.pm.fred_fx, self.pm.fawaz):
            with self.assertRaises(self.pm.SourceError) as cm:
                fn(mk("EUR/USD"), "1h")
            self.assertEqual(cm.exception.kind, "unsupported")

    def test_fred_skips_blank_and_dot_rows(self):
        with mock.patch("sibyl.core.net.request", return_value=FRED_DGS10) as r:
            bars, _ = self.pm.fred(mk("US10Y", "rate"), "1d")
        self.assertIn("fredgraph.csv?id=DGS10", r.call_args[0][0])
        self.assertEqual([(b.t, b.close) for b in bars], [("1985-11-08", 9.84), ("1985-11-12", 9.81)])
        with mock.patch("sibyl.core.net.request", return_value=FRED_WTI_OLD):
            bars, _ = self.pm.fred(mk("WTI", "commodity"), "1d")
        self.assertEqual([b.t for b in bars], ["2026-11-25", "2026-11-27"])

    def test_fred_mismatch_and_html(self):
        with mock.patch("sibyl.core.net.request", return_value=FRED_DGS10):
            with self.assertRaises(self.pm.SourceError) as cm:
                self.pm.fred(mk("US2Y", "rate"), "1d")
        self.assertEqual(cm.exception.kind, "invalid")
        with mock.patch("sibyl.core.net.request", return_value=b"<!DOCTYPE html><html>busy</html>"):
            with self.assertRaises(self.pm.SourceError) as cm:
                self.pm.fred(mk("US10Y", "rate"), "1d")
        self.assertEqual(cm.exception.kind, "invalid")

    def test_fred_index_map(self):
        self.assertEqual(self.pm.FRED_INDEX["^GSPC"], "SP500")
        body = b"observation_date,SP500\n2026-12-15,6100.5\n2026-12-16,\n"
        with mock.patch("sibyl.core.net.request", return_value=body):
            bars, _ = self.pm.PROVIDERS[self.pm.INDEX_FALLBACK][1](mk("^GSPC", "index"), "1d")
        self.assertEqual([(b.t, b.close) for b in bars], [("2026-12-15", 6100.5)])

    def test_fred_fx_direct_inverted_and_cross(self):
        eur = b"observation_date,DEXUSEU\n2026-12-14,1.0840\n2026-12-15,1.0850\n"
        jpy = b"observation_date,DEXJPUS\n2026-12-14,161.87\n2026-12-16,162.01\n"
        with mock.patch("sibyl.core.net.request", return_value=eur):
            bars, _ = self.pm.fred_fx(mk("EUR/USD"), "1d")
        self.assertEqual(bars[0].close, 1.0840)                      # published value untouched
        with mock.patch("sibyl.core.net.request", return_value=jpy):
            bars, _ = self.pm.fred_fx(mk("USD/JPY"), "1d")
        self.assertEqual(bars[0].close, 161.87)
        with mock.patch("sibyl.core.net.request", return_value=eur):
            bars, _ = self.pm.fred_fx(mk("USD/EUR"), "1d")
        self.assertAlmostEqual(bars[0].close, 1 / 1.0840, places=6)

        def fake(url, **kw):
            return eur if "DEXUSEU" in url else jpy
        with mock.patch("sibyl.core.net.request", side_effect=fake):
            bars, _ = self.pm.fred_fx(mk("EUR/JPY"), "1d")
        self.assertEqual([b.t for b in bars], ["2026-12-14"])          # matching dates only
        self.assertAlmostEqual(bars[0].close, 1.0840 * 161.87, places=4)
        with self.assertRaises(self.pm.SourceError):
            self.pm.fred_fx(mk("USD/TRY"), "1d")

    def test_ecb_cross_on_matching_dates(self):
        with mock.patch("sibyl.core.net.request", return_value=ECB_CSV) as r:
            bars, _ = self.pm.ecb(mk("USD/JPY"), "1d")
        url = r.call_args[0][0]
        self.assertIn("data-api.ecb.europa.eu/service/data/EXR/D.JPY+USD.EUR.SP00.A?", url)
        self.assertIn("format=csvdata", url)
        self.assertEqual([b.t for b in bars], ["2026-12-14", "2026-12-16"])
        self.assertAlmostEqual(bars[0].close, 175.40 / 1.0840, places=5)
        self.assertIn("derived from ECB reference rates", self.pm.PROVIDERS["ecb"][0])

    def test_ecb_direct_and_mismatch(self):
        jpy_only = b"\n".join(x for x in ECB_CSV.split(b"\n") if b"USD" not in x)
        with mock.patch("sibyl.core.net.request", return_value=jpy_only):
            bars, _ = self.pm.ecb(mk("EUR/JPY"), "1d")
        self.assertEqual(bars[-1].close, 176.00)
        with mock.patch("sibyl.core.net.request", return_value=ECB_CSV):
            with self.assertRaises(self.pm.SourceError) as cm:
                self.pm.ecb(mk("EUR/GBP"), "1d")                      # reply holds JPY/USD rows
        self.assertEqual(cm.exception.kind, "invalid")
        with mock.patch("sibyl.core.net.request", return_value=b"KEY,FREQ\n"):
            with self.assertRaises(self.pm.SourceError) as cm:
                self.pm.ecb(mk("EUR/USD"), "1d")
        self.assertEqual(cm.exception.kind, "empty")

    def test_treasury(self):
        with mock.patch("sibyl.core.net.request", return_value=TREASURY_CSV), \
                mock.patch.object(self.pm, "YEARS", 0), \
                mock.patch.object(self.pm, "date", wraps=self.pm.date) as d:
            d.today.return_value = self.pm.date(2026, 12, 18)
            bars, _ = self.pm.treasury(mk("US10Y", "rate"), "1d")
        self.assertEqual(sorted((b.t, b.close) for b in bars), [("2026-12-15", 4.84), ("2026-12-16", 4.90)])
        with mock.patch("sibyl.core.net.request", return_value=TREASURY_CSV), \
                mock.patch.object(self.pm, "YEARS", 0), \
                mock.patch.object(self.pm, "date", wraps=self.pm.date) as d:
            d.today.return_value = self.pm.date(2025, 6, 1)
            with self.assertRaises(self.pm.SourceError) as cm:      # 2026 rows in the 2025 file
                self.pm.treasury(mk("US10Y", "rate"), "1d")
        self.assertEqual(cm.exception.kind, "invalid")

    def test_nyfed(self):
        with mock.patch("sibyl.core.net.get_json", return_value=NYFED):
            bars, _ = self.pm.nyfed(mk("FEDFUNDS", "rate"), "1d")
        self.assertEqual({b.close for b in bars}, {4.14})
        bad = {"refRates": [{**NYFED["refRates"][0], "type": "SOFR"}]}
        with mock.patch("sibyl.core.net.get_json", return_value=bad):
            with self.assertRaises(self.pm.SourceError):
                self.pm.nyfed(mk("FEDFUNDS", "rate"), "1d")

    def test_fawaz_weekly_snapshots_bounded(self):
        from sibyl.core import net
        calls = []

        def fake(url, **kw):
            calls.append(url)
            if "@latest" in url:
                return {"date": "2026-12-17", "xau": {"usd": 3680.893073, "eur": 3447.17577663}}
            day = url.split("@")[1].split("/")[0] if "@" in url else url.split("//")[1].split(".")[0]
            if day == "2026-12-10":
                return {"date": "2026-12-10", "xau": {"usd": 3783.6}}
            if day == "2026-12-03":
                return {"date": "2026-12-02", "xau": {"usd": 1.0}}          # wrong date: skipped
            raise net.NetError("http", "HTTP 404")
        with mock.patch("sibyl.core.net.get_json", side_effect=fake):
            bars, _ = self.pm.fawaz(mk("XAU/USD", "commodity"), "1d")
        self.assertEqual(sorted((b.t, b.close) for b in bars), [("2026-12-10", 3783.6), ("2026-12-17", 3680.893073)])
        self.assertLessEqual(len(calls), 1 + 2 * self.pm.FAWAZ_WEEKS)
        self.assertTrue(any("currency-api.pages.dev" in c for c in calls))   # mirror tried on misses

    def test_fawaz_network_failure_kept(self):
        from sibyl.core import net
        with mock.patch("sibyl.core.net.get_json", side_effect=net.NetError("network", "down")):
            with self.assertRaises(self.pm.SourceError) as cm:
                self.pm.fawaz(mk("EUR/USD"), "1d")
        self.assertEqual(cm.exception.kind, "network")
        with mock.patch("sibyl.core.net.get_json", return_value={"date": "2026-12-17", "usd": {"eur": 0.9}}):
            with self.assertRaises(self.pm.SourceError) as cm:
                self.pm.fawaz(mk("EUR/USD"), "1d")
        self.assertEqual(cm.exception.kind, "invalid")


class Catalogue(unittest.TestCase):
    def test_every_new_market_routable(self):
        from sibyl.markets import data
        from sibyl.markets import providers_macro as pm
        self.assertEqual(len({m.symbol for m in pm.CATALOGUE}), len(pm.CATALOGUE))
        keyless = {"frankfurter", "frankfurter_dev", "ecb", "fred_fx", "fred", "treasury", "nyfed", "fawaz"}
        # Commodities have one keyless source; the second is Yahoo futures (unofficial web source).
        single_keyless = {"XAU/USD", "XAG/USD", "WTI", "BRENT", "NATGAS"}
        for m in pm.CATALOGUE:
            keys = [k for k in pm.ROUTES[m.kind] if pm.serves(k, m)]
            self.assertGreaterEqual(len(keys), 2, m.symbol)
            n_keyless = len([k for k in keys if k in keyless])
            self.assertEqual(n_keyless == 1, m.symbol in single_keyless, m.symbol)
            if m.kind == "rate":
                self.assertEqual(m.currency, "%")
        for k in {k for v in pm.ROUTES.values() for k in v}:
            self.assertTrue(k in pm.PROVIDERS or k in data.PROVIDERS or k in ("yahoo_q1", "yahoo_q2"), k)

    def test_existing_fx_served_by_new_sources(self):
        from sibyl.markets import providers_macro as pm
        for sym in ("EUR/USD", "GBP/USD", "USD/JPY", "AUD/USD", "USD/CAD", "USD/CHF", "EUR/GBP", "USD/CNY"):
            n = [k for k in ("ecb", "fred_fx", "fawaz", "frankfurter_dev") if pm.serves(k, mk(sym))]
            self.assertEqual(len(n), 4, sym)


if __name__ == "__main__":
    unittest.main()
