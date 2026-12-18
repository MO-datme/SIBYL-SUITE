"""Crypto providers: parsers on replies shaped like the providers' documented samples, error paths and coverage."""
import unittest
from unittest import mock

from tests import helpers  # noqa: F401  (sets SIBYL_HOME and offline mode before imports)

from sibyl.core import net
from sibyl.markets import data
from sibyl.markets import providers_crypto as pc

BTC = data.Market("BTC-USD", "Bitcoin", "crypto")
GJ = "sibyl.core.net.get_json"


def ok(bars):
    """Every row must survive data.clean with its candle intact (catches swapped high/low/close columns)."""
    cleaned = data.clean(bars)
    return len(cleaned) == len(bars) and all(b.open is not None for b in cleaned)


class Parsers(unittest.TestCase):
    def test_binance(self):
        # sample row from developers.binance.com spot REST docs (GET /api/v3/klines)
        row = [1499040000000, "0.01634790", "0.80000000", "0.01575800", "0.01577100", "148976.11427815",
               1499644799999, "2434.19055334", 308, "1756.87402397", "28.46694368", "0"]
        unfinished = [9999999999000] + row[1:6] + [9999999999999] + row[7:]
        with mock.patch(GJ, return_value=[row, unfinished]) as g:
            bars, candles = pc.binance(BTC, "1d")
        self.assertIn("data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval=1d", g.call_args[0][0])
        self.assertTrue(candles)
        self.assertEqual(len(bars), 1)  # the candle whose close time is still ahead is skipped
        self.assertEqual((bars[0].t, bars[0].open, bars[0].high, bars[0].low, bars[0].close),
                         ("2017-07-03", "0.01634790", "0.80000000", "0.01575800", "0.01577100"))
        self.assertTrue(ok(bars))

    def test_binance_falls_back_to_main_host(self):
        row = [1499040000000, "1", "2", "0.5", "1.5", "10", 1499126399999, "0", 1, "0", "0", "0"]
        with mock.patch(GJ, side_effect=[net.NetError("network", "down"), [row]]) as g:
            bars, _ = pc.binance(BTC, "1h")
        self.assertTrue(g.call_args[0][0].startswith("https://api.binance.com/"))
        self.assertEqual(bars[0].t, "2017-07-03T00:00")

    def test_binance_unknown_symbol(self):
        with mock.patch(GJ, side_effect=net.NetError("http", "HTTP 400", 400)):
            with self.assertRaises(data.SourceError) as cm:
                pc.binance(data.Market("ZZZ-USD", "", "crypto"), "1d")
        self.assertEqual(cm.exception.kind, "unsupported")

    def test_okx(self):
        # documented row layout: [ts, o, h, l, c, vol, volCcy, volCcyQuote, confirm]
        reply = {"code": "0", "msg": "", "data": [
            ["1735776000000", "94591.8", "97839.5", "94392", "96886.8", "8000", "7.7e8", "7.7e8", "0"],
            ["1735689600000", "93576", "95151.1", "92888", "94591.8", "6000", "5.6e8", "5.6e8", "1"],
        ]}
        with mock.patch(GJ, return_value=reply) as g:
            bars, _ = pc.okx(BTC, "1d")
        self.assertIn("instId=BTC-USDT&bar=1Dutc", g.call_args[0][0])
        self.assertEqual(g.call_count, 1)  # short page: no further paging
        self.assertEqual([(b.t, b.close) for b in bars], [("2025-01-01", "94591.8")])  # unconfirmed dropped
        self.assertTrue(ok(bars))

    def test_okx_error(self):
        with mock.patch(GJ, return_value={"code": "51001", "msg": "Instrument ID does not exist", "data": []}):
            with self.assertRaises(data.SourceError) as cm:
                pc.okx(data.Market("ZZZ-USD", "", "crypto"), "1d")
        self.assertEqual(cm.exception.kind, "unsupported")

    def test_bybit(self):
        # candle from bybit-exchange.github.io/docs/v5/market/kline response example
        reply = {"retCode": 0, "retMsg": "OK", "result": {"symbol": "BTCUSDT", "category": "spot", "list": [
            ["1670608800000", "17071", "17073", "17027", "17055.5", "268611", "15.74462667"]]},
            "retExtInfo": {}, "time": 1672025956592}
        with mock.patch(GJ, return_value=reply) as g:
            bars, _ = pc.bybit(BTC, "1h")
        self.assertIn("category=spot&symbol=BTCUSDT&interval=60", g.call_args[0][0])
        self.assertEqual((bars[0].t, bars[0].high, bars[0].low, bars[0].close),
                         ("2022-12-09T18:00", "17073", "17027", "17055.5"))
        self.assertTrue(ok(bars))

    def test_bybit_wrong_symbol(self):
        reply = {"retCode": 0, "retMsg": "OK", "result": {"symbol": "ETHUSDT", "category": "spot", "list": []}}
        with mock.patch(GJ, return_value=reply):
            with self.assertRaises(data.SourceError) as cm:
                pc.bybit(BTC, "1d")
        self.assertEqual(cm.exception.kind, "invalid")
        with mock.patch(GJ, return_value={"retCode": 10001, "retMsg": "Not supported symbols", "result": {}}):
            with self.assertRaises(data.SourceError) as cm:
                pc.bybit(BTC, "1d")
        self.assertEqual(cm.exception.kind, "unsupported")

    def test_kucoin(self):
        # rows from the KuCoin "Get Klines" docs sample: [time, open, close, high, low, volume, turnover]
        reply = {"code": "200000", "data": [
            ["1566789720", "10411.5", "10401.9", "10411.5", "10396.3", "29.11357276", "302889.301529914"],
            ["1566789660", "10416", "10411.5", "10422.3", "10411.5", "15.61781842", "162703.708997029"]]}
        with mock.patch(GJ, return_value=reply) as g:
            bars, _ = pc.kucoin(BTC, "1h")
        self.assertIn("symbol=BTC-USDT&type=1hour", g.call_args[0][0])
        b = bars[0]
        self.assertEqual((b.open, b.high, b.low, b.close), ("10411.5", "10411.5", "10396.3", "10401.9"))
        self.assertTrue(ok(bars))
        with mock.patch(GJ, return_value={"code": "400100", "msg": "This pair is not provided at present"}):
            with self.assertRaises(data.SourceError) as cm:
                pc.kucoin(BTC, "1d")
        self.assertEqual(cm.exception.kind, "unsupported")

    def test_gemini(self):
        # row from developer.gemini.com market data docs: [ms, open, high, low, close, volume]
        with mock.patch(GJ, return_value=[[1559755800000, 7781.6, 7820.23, 7776.56, 7819.39, 34.7624802159]]) as g:
            bars, _ = pc.gemini(BTC, "1d")
        self.assertTrue(g.call_args[0][0].endswith("/v2/candles/btcusd/1day"))
        self.assertEqual((bars[0].t, bars[0].close), ("2019-06-05", 7819.39))
        self.assertTrue(ok(bars))
        # older time-frame spelling refused: the documented short one is tried next
        with mock.patch(GJ, side_effect=[net.NetError("http", "HTTP 400", 400), [[1559755800000, 1, 2, 0.5, 1.5, 3]]]) as g:
            pc.gemini(BTC, "1h")
        self.assertTrue(g.call_args[0][0].endswith("/btcusd/1h"))
        with mock.patch(GJ, return_value={"result": "error", "reason": "InvalidSymbol", "message": "bad symbol"}):
            with self.assertRaises(data.SourceError) as cm:
                pc.gemini(BTC, "1d")
        self.assertEqual(cm.exception.kind, "unsupported")

    def test_bitfinex(self):
        # documented layout: [MTS, OPEN, CLOSE, HIGH, LOW, VOLUME]
        with mock.patch(GJ, return_value=[[1735689600000, 93500, 94500, 95000, 92800, 1200.5]]) as g:
            bars, _ = pc.bitfinex(BTC, "1d")
        self.assertIn("/v2/candles/trade:1D:tBTCUSD/hist", g.call_args[0][0])
        b = bars[0]
        self.assertEqual((b.open, b.high, b.low, b.close), (93500, 95000, 92800, 94500))
        self.assertTrue(ok(bars))
        with mock.patch(GJ, return_value=[]) as g:
            with self.assertRaises(data.SourceError) as cm:
                pc.bitfinex(data.Market("DOGE-USD", "", "crypto"), "1d")
        self.assertIn("tDOGE:USD", g.call_args[0][0])
        self.assertEqual(cm.exception.kind, "unsupported")
        with mock.patch(GJ, return_value=["error", 10020, "time_interval: invalid"]):
            with self.assertRaises(data.SourceError) as cm:
                pc.bitfinex(BTC, "1h")
        self.assertEqual(cm.exception.kind, "invalid")

    def test_unsupported_interval_and_offline(self):
        for _, fn in pc.PROVIDERS.values():
            with self.assertRaises(data.SourceError) as cm:
                fn(BTC, "5m")
            self.assertEqual(cm.exception.kind, "unsupported")
            with self.assertRaises(data.SourceError) as cm:  # SIBYL_OFFLINE=1 in tests: real net is never used
                fn(BTC, "1d")
            self.assertEqual(cm.exception.kind, "disabled")


class Coverage(unittest.TestCase):
    def test_routes_known(self):
        known = set(pc.PROVIDERS) | {"coinbase", "kraken", "bitstamp", "coingecko"}
        route = pc.ROUTES["crypto"]
        self.assertEqual(set(route), known)
        self.assertEqual(len(route), len(set(route)))
        self.assertLess(route.index("bitfinex"), route.index("binance"))  # USD before USDT

    def test_catalogue_routable(self):
        new = {m.symbol for m in pc.CATALOGUE}
        existing = {m.symbol for m in data.CATALOGUE if m.symbol not in new}
        for m in pc.CATALOGUE:
            self.assertEqual(m.kind, "crypto")
            self.assertRegex(m.symbol, r"^[A-Z0-9]+-USD$")
            self.assertNotIn(m.symbol, existing)
            base = m.symbol.split("-")[0]
            self.assertIn(base, pc.COINGECKO_IDS_EXTRA)
            n = sum(base in coins for key, coins in pc.LISTED.items() if key in pc.ROUTES["crypto"])
            self.assertGreaterEqual(n, 3, base)


if __name__ == "__main__":
    unittest.main()
