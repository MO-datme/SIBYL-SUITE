import unittest
from unittest import mock

from tests import helpers  # noqa: F401  (sets SIBYL_HOME before imports)

from sibyl.core import net
from sibyl.markets import data as md
from sibyl.markets import providers_equity as pe

# Shapes follow the real replies (Yahoo v8 chart, Nasdaq.com historical, CNBC harmony bars).
YAHOO_AAPL = {"chart": {"result": [{
    "meta": {"currency": "USD", "symbol": "AAPL", "exchangeName": "NMS", "instrumentType": "EQUITY",
             "gmtoffset": -18000, "timezone": "EST", "exchangeTimezoneName": "America/New_York",
             "regularMarketPrice": 251.2, "dataGranularity": "1d", "range": ""},
    "timestamp": [1765204200, 1765290600, 1765377000],
    "indicators": {"quote": [{"open": [250.1, None, 252.0], "high": [253.0, None, 254.5],
                              "low": [249.0, None, 250.75], "close": [252.4, None, 251.2],
                              "volume": [41234500, None, 38900100]}],
                   "adjclose": [{"adjclose": [252.15, None, 251.2]}]}}], "error": None}}

YAHOO_BHP = {"chart": {"result": [{
    "meta": {"currency": "AUD", "symbol": "BHP.AX", "gmtoffset": 39600, "timezone": "AEDT"},
    "timestamp": [1765407600],  # 2025-12-10 23:00 UTC = 2025-12-11 10:00 AEDT
    "indicators": {"quote": [{"open": [40.1], "high": [40.9], "low": [39.8], "close": [40.5],
                              "volume": [7012345]}]}}], "error": None}}

YAHOO_ERR = {"chart": {"result": None, "error": {"code": "Not Found",
                                                 "description": "No data found, symbol may be delisted"}}}

NASDAQ_AAPL = {"data": {"symbol": "AAPL", "totalRecords": 2, "tradesTable": {
    "asOf": None, "headers": {"date": "Date", "close": "Close/Last", "volume": "Volume", "open": "Open",
                              "high": "High", "low": "Low"},
    "rows": [{"date": "12/10/2025", "close": "$251.20", "volume": "38,900,100", "open": "$252.00",
              "high": "$254.50", "low": "$250.75"},
             {"date": "12/08/2025", "close": "$252.40", "volume": "41,234,500", "open": "$250.10",
              "high": "$253.00", "low": "$249.00"}]}},
    "message": None, "status": {"rCode": 200, "bCodeMessage": None, "developerMessage": None}}

NASDAQ_SPX = {"data": {"symbol": "SPX", "totalRecords": 1, "tradesTable": {"rows": [
    {"date": "12/10/2025", "close": "6,886.68", "volume": "--", "open": "6,850.20", "high": "6,899.10",
     "low": "6,841.00"}]}}, "message": None, "status": {"rCode": 200}}

NASDAQ_BAD = {"data": None, "message": None, "status": {
    "rCode": 400, "bCodeMessage": [{"code": 1001, "errorMessage": "Symbol not exists"}], "developerMessage": None}}

CNBC_AAPL = {"barData": {"symbol": "AAPL", "priceBars": [
    {"open": "250.1", "high": "253.0", "low": "249.0", "close": "252.4", "volume": "41234500",
     "tradeTime": "20251208000000", "tradeTimeinMills": "1765170000000"},
    {"open": "252.0", "high": "254.5", "low": "250.75", "close": "251.2", "volume": None,
     "tradeTime": "20251210000000", "tradeTimeinMills": "1765342800000"},
    {"open": None, "high": None, "low": None, "close": None, "volume": None,
     "tradeTime": "20251211000000", "tradeTimeinMills": "1765429200000"}]}}


def M(sym):
    return next(c for c in pe.CATALOGUE + md.CATALOGUE if c.symbol == sym)


class YahooTests(unittest.TestCase):
    def test_parses_and_skips_null_rows(self):
        with mock.patch.object(net, "get_json", return_value=YAHOO_AAPL) as g:
            bars, candles = pe.yahoo_q1(M("AAPL"), "1d")
        self.assertIn("query1.finance.yahoo.com/v8/finance/chart/AAPL", g.call_args[0][0])
        self.assertIn("Mozilla", g.call_args[1]["headers"]["User-Agent"])
        self.assertTrue(candles)
        self.assertEqual([b.t for b in bars], ["2025-12-08", "2025-12-10"])
        self.assertEqual(bars[1].close, 251.2)  # close, not adjclose
        self.assertEqual(bars[0].volume, 41234500)

    def test_query2_host_and_exchange_date(self):
        with mock.patch.object(net, "get_json", return_value=YAHOO_BHP) as g:
            bars, _ = pe.yahoo_q2(M("BHP.AX"), "1d")
        self.assertIn("query2.finance.yahoo.com/v8/finance/chart/BHP.AX", g.call_args[0][0])
        self.assertEqual(bars[0].t, "2025-12-11")  # ASX trading day, not the UTC date

    def test_hourly_uses_utc(self):
        with mock.patch.object(net, "get_json", return_value=YAHOO_AAPL) as g:
            bars, _ = pe.yahoo_q1(M("AAPL"), "1h")
        self.assertIn("interval=60m", g.call_args[0][0])
        self.assertEqual(bars[0].t, "2025-12-08T14:30")

    def test_symbol_mismatch(self):
        with mock.patch.object(net, "get_json", return_value=YAHOO_AAPL):
            with self.assertRaises(md.SourceError) as cm:
                pe.yahoo_q1(M("MSFT"), "1d")
        self.assertEqual(cm.exception.kind, "invalid")

    def test_error_reply_and_unsupported_interval(self):
        with mock.patch.object(net, "get_json", return_value=YAHOO_ERR):
            with self.assertRaises(md.SourceError) as cm:
                pe.yahoo_q1(M("^GSPC"), "1d")
        self.assertEqual(cm.exception.kind, "unsupported")
        with self.assertRaises(md.SourceError) as cm:
            pe.yahoo_q1(M("AAPL"), "1w")
        self.assertEqual(cm.exception.kind, "unsupported")

    def test_net_error_kind_kept(self):
        with mock.patch.object(net, "get_json", side_effect=net.NetError("rate_limited", "HTTP 429")):
            with self.assertRaises(md.SourceError) as cm:
                pe.yahoo_q2(M("AAPL"), "1d")
        self.assertEqual(cm.exception.kind, "rate_limited")


class NasdaqTests(unittest.TestCase):
    def test_parses_money_strings(self):
        with mock.patch.object(net, "get_json", return_value=NASDAQ_AAPL) as g:
            bars, candles = pe.nasdaq(M("AAPL"), "1d")
        url, hdrs = g.call_args[0][0], g.call_args[1]["headers"]
        self.assertIn("api.nasdaq.com/api/quote/AAPL/historical?assetclass=stocks", url)
        self.assertEqual(hdrs["Referer"], "https://www.nasdaq.com/")
        b = {x.t: x for x in bars}["2025-12-10"]
        self.assertEqual((b.open, b.high, b.low, b.close, b.volume), (252.0, 254.5, 250.75, 251.2, 38900100.0))
        self.assertTrue(candles)
        self.assertEqual(len(md.clean(bars)), 2)

    def test_index_without_volume(self):
        with mock.patch.object(net, "get_json", return_value=NASDAQ_SPX) as g:
            bars, _ = pe.nasdaq(M("^GSPC"), "1d")
        self.assertIn("/SPX/historical?assetclass=index", g.call_args[0][0])
        self.assertEqual(bars[0].close, 6886.68)
        self.assertIsNone(bars[0].volume)

    def test_etf_assetclass_and_dotted_symbol(self):
        with mock.patch.object(net, "get_json", return_value=NASDAQ_AAPL) as g:
            with self.assertRaises(md.SourceError):
                pe.nasdaq(M("VOO"), "1d")  # mismatch: reply was AAPL
        self.assertIn("assetclass=etf", g.call_args[0][0])
        self.assertEqual(pe.symbol_for("nasdaq", M("BRK-B")), "BRK.B")

    def test_symbol_mismatch_and_errors(self):
        with mock.patch.object(net, "get_json", return_value=NASDAQ_AAPL):
            with self.assertRaises(md.SourceError) as cm:
                pe.nasdaq(M("MSFT"), "1d")
        self.assertEqual(cm.exception.kind, "invalid")
        with mock.patch.object(net, "get_json", return_value=NASDAQ_BAD):
            with self.assertRaises(md.SourceError) as cm:
                pe.nasdaq(M("MSFT"), "1d")
        self.assertEqual(cm.exception.kind, "unsupported")
        with mock.patch.object(net, "get_json") as g:
            with self.assertRaises(md.SourceError) as cm:
                pe.nasdaq(M("BHP.AX"), "1d")
            g.assert_not_called()
        self.assertEqual(cm.exception.kind, "unsupported")
        with self.assertRaises(md.SourceError):
            pe.nasdaq(M("AAPL"), "1h")


class CnbcTests(unittest.TestCase):
    def test_parses_and_skips_null_rows(self):
        with mock.patch.object(net, "get_json", return_value=CNBC_AAPL) as g:
            bars, candles = pe.cnbc(M("AAPL"), "1d")
        self.assertRegex(g.call_args[0][0],
                         r"ts-api\.cnbc\.com/harmony/app/bars/AAPL/1D/\d{14}/\d{14}/adjusted/EST5EDT\.json$")
        self.assertEqual([b.t for b in bars], ["2025-12-08", "2025-12-10"])
        self.assertEqual(bars[1].close, 251.2)
        self.assertIsNone(bars[1].volume)
        self.assertTrue(candles)

    def test_symbol_mismatch(self):
        with mock.patch.object(net, "get_json", return_value=CNBC_AAPL):
            with self.assertRaises(md.SourceError) as cm:
                pe.cnbc(M("^GSPC"), "1d")
        self.assertEqual(cm.exception.kind, "invalid")

    def test_symbol_maps(self):
        self.assertEqual(pe.symbol_for("cnbc", M("BHP.AX")), "BHP-AU")
        self.assertEqual(pe.symbol_for("cnbc", M("^AXJO")), ".AXJO")
        self.assertEqual(pe.symbol_for("cnbc", M("BRK-B")), "BRK.B")
        self.assertEqual(pe.symbol_for("yahoo_q1", M("BRK-B")), "BRK-B")
        self.assertIsNone(pe.symbol_for("nasdaq", M("^FTSE")))

    def test_empty(self):
        with mock.patch.object(net, "get_json", return_value={"barData": {"priceBars": []}}):
            with self.assertRaises(md.SourceError) as cm:
                pe.cnbc(M("AAPL"), "1d")
        self.assertEqual(cm.exception.kind, "empty")


class CatalogueTests(unittest.TestCase):
    def test_new_entries_unique_and_kinds(self):
        syms = [m.symbol for m in pe.CATALOGUE]
        old = {m.symbol for m in md.CATALOGUE if m.symbol not in syms}
        self.assertEqual(len(syms), len(set(syms)))
        self.assertFalse(old & set(syms))
        for m in pe.CATALOGUE:
            self.assertIn(m.kind, pe.ROUTES)
            if m.symbol.endswith(".AX") or m.symbol == "^AXJO":
                self.assertEqual(m.currency, "AUD")

    def test_every_market_routable_by_two_keyless(self):
        for m in pe.CATALOGUE + [c for c in md.CATALOGUE if c.kind in ("stock", "etf", "index")]:
            route = pe.ROUTES[m.kind]
            ok = [k for k in route if k in pe.KEYLESS and pe.symbol_for(k, m)]
            self.assertGreaterEqual(len(ok), 2, m.symbol)
            # at least two distinct companies, not just two Yahoo hosts
            self.assertGreaterEqual(len({k.split("_")[0] for k in ok}), 2, m.symbol)

    def test_routes_order(self):
        for kind in ("stock", "etf"):
            r = pe.ROUTES[kind]
            self.assertEqual(r[:4], pe.KEYLESS)
            self.assertEqual(r[4:], ["stooq", "tiingo", "twelvedata", "alphavantage"])
        for k in pe.KEYLESS:
            self.assertTrue(callable(pe.PROVIDERS[k][1]))


if __name__ == "__main__":
    unittest.main()
