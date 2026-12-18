"""Extra keyless crypto history sources, so crypto loads even when one or two exchanges are down or blocked.

Each provider returns real exchange candles for the requested pair, or raises SourceError with the cause.
USD-quoted exchanges (Gemini, Bitfinex) come before USDT-quoted ones (Binance, OKX, Bybit, KuCoin); USDT
sources say so in their display name, because USDT is a stablecoin and not exactly the US dollar.

data.py imports this module at its very bottom, so only names defined before that point are imported here."""
from __future__ import annotations

import time

from sibyl.core import net
from sibyl.markets.data import Bar, Market, SourceError, _iso, _num, _wrap

DAYS = 1000      # about 2.7 years of daily candles
HOURS = 1000     # about 6 weeks of hourly candles


def _base(m: Market) -> str:
    return m.symbol.split("-")[0].upper()


def _usdt(m: Market) -> str:
    return _base(m) + "USDT"


def _now_ms() -> int:
    return int(time.time() * 1000)


# ------------------------------------------------------------------ USD-quoted exchanges
@_wrap
def gemini(m: Market, interval: str) -> tuple[list[Bar], bool]:
    """GET https://api.gemini.com/v2/candles/{symbol}/{time_frame}; rows [ms, open, high, low, close, volume]."""
    frames = {"1d": ("1day", "1d"), "1h": ("1hr", "1h")}.get(interval)
    if not frames:
        raise SourceError("unsupported", "Gemini gives daily or hourly candles")
    sym = _base(m).lower() + "usd"
    rows = None
    for i, tf in enumerate(frames):  # the docs list both spellings; the older one is the long-standing one
        try:
            rows = net.get_json(f"https://api.gemini.com/v2/candles/{sym}/{tf}")
            break
        except net.NetError as e:
            if e.kind != "http" or i == len(frames) - 1:
                if e.kind == "http" and e.status in (400, 404):
                    raise SourceError("unsupported", f"Gemini does not list {sym.upper()}") from None
                raise
    if isinstance(rows, dict):
        raise SourceError("unsupported" if "symbol" in str(rows.get("reason", "")).lower() else "invalid",
                          str(rows.get("message") or rows.get("reason") or "Rejected")[:160])
    return [Bar(_iso(r[0] / 1000, interval != "1d"), r[1], r[2], r[3], r[4], _num(r[5])) for r in rows], True


_BITFINEX = {"ATOM": "ATO", "BCH": "BCHN"}


@_wrap
def bitfinex(m: Market, interval: str) -> tuple[list[Bar], bool]:
    """GET https://api-pub.bitfinex.com/v2/candles/trade:{tf}:t{PAIR}/hist; rows [ms, open, CLOSE, HIGH, LOW, vol]."""
    tf = {"1d": "1D", "1h": "1h"}.get(interval)
    if not tf:
        raise SourceError("unsupported", "Bitfinex gives daily or hourly candles")
    base = _BITFINEX.get(_base(m), _base(m))
    pair = f"t{base}:USD" if len(base) > 3 else f"t{base}USD"
    key = f"trade:{tf}:{pair}"  # colons are legal in a URL path and are what the docs show
    rows = net.get_json(f"https://api-pub.bitfinex.com/v2/candles/{key}/hist?limit={DAYS if interval == '1d' else HOURS}")
    if rows and rows[0] == "error":
        raise SourceError("invalid", f"Bitfinex: {rows[2] if len(rows) > 2 else rows}"[:160])
    if not rows:
        raise SourceError("unsupported", f"Bitfinex has no candles for {pair[1:]}")
    return [Bar(_iso(r[0] / 1000, interval != "1d"), r[1], r[3], r[4], r[2], _num(r[5])) for r in rows], True


# ------------------------------------------------------------------ USDT-quoted exchanges
BINANCE_HOSTS = ("https://data-api.binance.vision", "https://api.binance.com")


@_wrap
def binance(m: Market, interval: str) -> tuple[list[Bar], bool]:
    """GET {host}/api/v3/klines; host is the market-data-only mirror first, then the main API.
    Rows [openMs, o, h, l, c, vol, closeMs, ...]; a row whose close time is still ahead is the unfinished candle."""
    if interval not in ("1d", "1h"):
        raise SourceError("unsupported", "Binance gives daily or hourly candles here")
    sym = _usdt(m)
    rows, last = None, None
    for host in BINANCE_HOSTS:
        try:
            rows = net.get_json(f"{host}/api/v3/klines?symbol={sym}&interval={interval}&limit=1000")
            break
        except net.NetError as e:
            if e.status == 400:  # Binance answers 400 (code -1121) for a symbol it does not list
                raise SourceError("unsupported", f"Binance does not list {sym}") from None
            if e.kind == "disabled":
                raise
            last = e
    if rows is None:
        raise last
    if isinstance(rows, dict):
        raise SourceError("unsupported" if rows.get("code") == -1121 else "invalid", str(rows.get("msg", ""))[:160])
    now = _now_ms()
    return [Bar(_iso(r[0] / 1000, interval != "1d"), r[1], r[2], r[3], r[4], _num(r[5])) for r in rows
            if int(r[6]) < now], True


@_wrap
def okx(m: Market, interval: str) -> tuple[list[Bar], bool]:
    """GET https://www.okx.com/api/v5/market/candles?instId=X-USDT&bar=1Dutc|1H&limit=300[&after=ms].
    Rows [ms, o, h, l, c, vol, volCcy, volCcyQuote, confirm], newest first; confirm "0" marks the unfinished candle."""
    bar = {"1d": "1Dutc", "1h": "1H"}.get(interval)
    if not bar:
        raise SourceError("unsupported", "OKX gives daily or hourly candles here")
    inst = f"{_base(m)}-USDT"
    bars: list[Bar] = []
    after = ""
    for _ in range(4 if interval == "1d" else 2):  # 300 candles per request
        q = f"instId={inst}&bar={bar}&limit=300" + (f"&after={after}" if after else "")
        data = net.get_json(f"https://www.okx.com/api/v5/market/candles?{q}")
        if str(data.get("code")) != "0":
            msg = str(data.get("msg") or "Rejected")[:160]
            raise SourceError("unsupported" if str(data.get("code")) == "51001" else "invalid", f"OKX: {msg}")
        rows = data["data"]
        if not rows:
            break
        for r in rows:
            if len(r) > 8 and str(r[8]) == "0":
                continue
            bars.append(Bar(_iso(int(r[0]) / 1000, interval != "1d"), r[1], r[2], r[3], r[4], _num(r[5])))
        after = rows[-1][0]
        if len(rows) < 300:
            break
    return bars, True


@_wrap
def bybit(m: Market, interval: str) -> tuple[list[Bar], bool]:
    """GET https://api.bybit.com/v5/market/kline?category=spot; list rows [ms, o, h, l, c, vol, turnover]."""
    iv = {"1d": "D", "1h": "60"}.get(interval)
    if not iv:
        raise SourceError("unsupported", "Bybit gives daily or hourly candles here")
    sym = _usdt(m)
    data = net.get_json(f"https://api.bybit.com/v5/market/kline?category=spot&symbol={sym}&interval={iv}&limit=1000")
    if data.get("retCode") != 0:
        msg = str(data.get("retMsg") or "Rejected")[:160]
        raise SourceError("unsupported" if "symbol" in msg.lower() else "invalid", f"Bybit: {msg}")
    res = data["result"]
    if res.get("symbol", sym).upper() != sym:
        raise SourceError("invalid", "Reply was for a different pair")
    return [Bar(_iso(int(r[0]) / 1000, interval != "1d"), r[1], r[2], r[3], r[4], _num(r[5]))
            for r in res["list"]], True


@_wrap
def kucoin(m: Market, interval: str) -> tuple[list[Bar], bool]:
    """GET https://api.kucoin.com/api/v1/market/candles?symbol=X-USDT&type=1day|1hour&startAt&endAt (seconds).
    Rows [s, open, CLOSE, HIGH, LOW, volume, turnover]; up to 1500 per request."""
    typ, step = {"1d": ("1day", 86400), "1h": ("1hour", 3600)}.get(interval, (None, 0))
    if not typ:
        raise SourceError("unsupported", "KuCoin gives daily or hourly candles here")
    end = int(time.time())
    start = end - step * (DAYS if interval == "1d" else HOURS)
    sym = f"{_base(m)}-USDT"
    data = net.get_json(f"https://api.kucoin.com/api/v1/market/candles?symbol={sym}&type={typ}"
                        f"&startAt={start}&endAt={end}")
    if str(data.get("code")) != "200000":
        raise SourceError("unsupported" if str(data.get("code")) == "400100" else "invalid",
                          f"KuCoin: {str(data.get('msg') or 'Rejected')[:150]}")
    return [Bar(_iso(int(r[0]), interval != "1d"), r[1], r[3], r[4], r[2], _num(r[5])) for r in data["data"]], True


# ------------------------------------------------------------------ exports for data.py
PROVIDERS = {
    "gemini": ("Gemini", gemini),
    "bitfinex": ("Bitfinex", bitfinex),
    "binance": ("Binance (USDT)", binance),
    "okx": ("OKX (USDT)", okx),
    "bybit": ("Bybit (USDT)", bybit),
    "kucoin": ("KuCoin (USDT)", kucoin),
}

ROUTES = {"crypto": ["coinbase", "kraken", "bitstamp", "gemini", "bitfinex",
                     "binance", "okx", "bybit", "kucoin", "coingecko"]}

CATALOGUE = [
    Market("BNB-USD", "BNB", "crypto"), Market("AVAX-USD", "Avalanche", "crypto"),
    Market("DOT-USD", "Polkadot", "crypto"), Market("TRX-USD", "Tron", "crypto"),
    Market("TON-USD", "Toncoin", "crypto"), Market("SHIB-USD", "Shiba Inu", "crypto"),
    Market("POL-USD", "Polygon (POL, ex-MATIC)", "crypto"), Market("XLM-USD", "Stellar", "crypto"),
    Market("BCH-USD", "Bitcoin Cash", "crypto"), Market("UNI-USD", "Uniswap", "crypto"),
    Market("ATOM-USD", "Cosmos", "crypto"), Market("NEAR-USD", "NEAR Protocol", "crypto"),
    Market("APT-USD", "Aptos", "crypto"), Market("ARB-USD", "Arbitrum", "crypto"),
    Market("SUI-USD", "Sui", "crypto"),
]

COINGECKO_IDS_EXTRA = {
    "BNB": "binancecoin", "AVAX": "avalanche-2", "DOT": "polkadot", "TRX": "tron", "TON": "the-open-network",
    "SHIB": "shiba-inu", "POL": "polygon-ecosystem-token", "XLM": "stellar", "BCH": "bitcoin-cash",
    "UNI": "uniswap", "ATOM": "cosmos", "NEAR": "near", "APT": "aptos", "ARB": "arbitrum", "SUI": "sui",
}

# Which of the new coins each source is known to list (as of late 2026); for documentation and tests only.
# The providers do not refuse other coins: an unlisted pair comes back as an "unsupported" reply from the source.
LISTED = {
    "binance": {"BNB", "AVAX", "DOT", "TRX", "TON", "SHIB", "POL", "XLM", "BCH", "UNI", "ATOM", "NEAR", "APT", "ARB",
                "SUI"},
    "okx": {"BNB", "AVAX", "DOT", "TRX", "TON", "SHIB", "POL", "XLM", "BCH", "UNI", "ATOM", "NEAR", "APT", "ARB",
            "SUI"},
    "bybit": {"BNB", "AVAX", "DOT", "TRX", "TON", "SHIB", "POL", "XLM", "BCH", "UNI", "ATOM", "NEAR", "APT", "ARB",
              "SUI"},
    "kucoin": {"BNB", "AVAX", "DOT", "TRX", "TON", "SHIB", "POL", "XLM", "BCH", "UNI", "ATOM", "NEAR", "APT", "ARB",
               "SUI"},
    "coinbase": {"AVAX", "DOT", "SHIB", "POL", "XLM", "BCH", "UNI", "ATOM", "NEAR", "APT", "ARB", "SUI"},
    "coingecko": set(COINGECKO_IDS_EXTRA),
}
