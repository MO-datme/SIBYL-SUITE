"""Keyless history sources for stocks, ETFs and indices, so the Markets view loads with no setup.

Every source here answers without an account or key. They are public web endpoints used by the sites' own charts,
not documented APIs, so each adapter checks the reply is for the symbol asked and raises SourceError with the cause
when anything looks wrong. Values are passed through as the source gave them; nothing is filled in.

Sources (checked December 2026):
- Yahoo chart v8, query1 and query2 hosts (two providers, so one host failing does not stop the other):
  https://query1.finance.yahoo.com/v8/finance/chart/{SYM}?period1=..&period2=..&interval=1d|60m
  Needs a browser-like User-Agent: it rejects default library agents. No cookie or crumb for v8 chart.
  Daily OHLC are split-adjusted; "adjclose" (dividend-adjusted) is not used, so candles and close agree.
- Nasdaq.com: https://api.nasdaq.com/api/quote/{SYM}/historical?assetclass=stocks|etf|index&fromdate=..&todate=..
  &limit=.. US listings and a few US indices only. Its edge drops requests without a browser User-Agent,
  Accept, Origin and Referer of www.nasdaq.com, so those are sent. Prices come as strings like "$1,234.56".
- CNBC: https://ts-api.cnbc.com/harmony/app/bars/{SYM}/1D/{YYYYMMDDhhmmss}/{YYYYMMDDhhmmss}/adjusted/EST5EDT.json
  Covers US, ASX (BHP-AU) and world indices (.SPX, .FTSE ...). Sent with a browser User-Agent.

Not used: Stooq's CSV download needs an API key since March 2026; MarketWatch/WSJ need a client key;
Financial Modeling Prep's demo key covers only a few symbols.
"""
from __future__ import annotations

import urllib.parse
from datetime import date, datetime, timedelta, timezone

from sibyl.core import net
from sibyl.markets.data import Bar, Market, SourceError, _iso, _num, _wrap

YEARS = 5
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0.0.0 Safari/537.36")
BROWSER_HEADERS = {"User-Agent": BROWSER_UA, "Accept": "application/json, text/plain, */*",
                   "Accept-Language": "en-US,en;q=0.9"}
NASDAQ_HEADERS = {**BROWSER_HEADERS, "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"}

CATALOGUE = [
    # large US stocks
    Market("BRK-B", "Berkshire Hathaway B", "stock"), Market("JPM", "JPMorgan Chase", "stock"),
    Market("V", "Visa", "stock"), Market("JNJ", "Johnson & Johnson", "stock"), Market("WMT", "Walmart", "stock"),
    Market("XOM", "Exxon Mobil", "stock"), Market("AVGO", "Broadcom", "stock"), Market("AMD", "AMD", "stock"),
    Market("NFLX", "Netflix", "stock"), Market("KO", "Coca-Cola", "stock"), Market("PEP", "PepsiCo", "stock"),
    Market("COST", "Costco", "stock"), Market("ORCL", "Oracle", "stock"), Market("INTC", "Intel", "stock"),
    Market("DIS", "Disney", "stock"),
    # ETFs
    Market("VOO", "Vanguard S&P 500 ETF", "etf"), Market("VTI", "Vanguard Total Market ETF", "etf"),
    Market("IWM", "Russell 2000 ETF", "etf"), Market("DIA", "Dow Jones ETF", "etf"),
    Market("EFA", "Developed ex-US ETF", "etf"), Market("EEM", "Emerging Markets ETF", "etf"),
    Market("TLT", "20+ Year Treasury ETF", "etf"), Market("SLV", "Silver ETF", "etf"),
    Market("VNQ", "Vanguard Real Estate ETF", "etf"),
    # ASX
    Market("BHP.AX", "BHP Group", "stock", "AUD"), Market("CBA.AX", "Commonwealth Bank", "stock", "AUD"),
    Market("CSL.AX", "CSL", "stock", "AUD"), Market("NAB.AX", "National Australia Bank", "stock", "AUD"),
    Market("WBC.AX", "Westpac", "stock", "AUD"), Market("WES.AX", "Wesfarmers", "stock", "AUD"),
    Market("FMG.AX", "Fortescue", "stock", "AUD"),
    # indices (values are index points; currency is the index's denomination)
    Market("^GSPC", "S&P 500", "index"), Market("^DJI", "Dow Jones Industrial", "index"),
    Market("^IXIC", "Nasdaq Composite", "index"), Market("^RUT", "Russell 2000", "index"),
    Market("^FTSE", "FTSE 100", "index", "GBP"), Market("^GDAXI", "DAX", "index", "EUR"),
    Market("^N225", "Nikkei 225", "index", "JPY"), Market("^AXJO", "S&P/ASX 200", "index", "AUD"),
    Market("^HSI", "Hang Seng", "index", "HKD"), Market("^VIX", "CBOE Volatility", "index"),
]

# Our index id -> each source's own code. Missing means the source does not carry it.
_CNBC_INDEX = {"^GSPC": ".SPX", "^DJI": ".DJI", "^IXIC": ".IXIC", "^RUT": ".RUT", "^FTSE": ".FTSE",
               "^GDAXI": ".GDAXI", "^N225": ".N225", "^AXJO": ".AXJO", "^HSI": ".HSI", "^VIX": ".VIX",
               "^NDX": ".NDX"}
_NASDAQ_INDEX = {"^GSPC": "SPX", "^IXIC": "COMP", "^RUT": "RUT", "^NDX": "NDX", "^VIX": "VIX"}
_SUFFIX_CNBC = {".AX": "-AU", ".L": "-GB", ".TO": "-CA"}


def symbol_for(provider_key: str, m: Market) -> str | None:
    """The symbol a source uses for our market, or None when the source does not carry it."""
    s = m.symbol.upper()
    if provider_key in ("yahoo_q1", "yahoo_q2") and m.kind == "fx" and "/" in s:
        return s.replace("/", "") + "=X"     # EUR/USD -> EURUSD=X
    if provider_key in ("yahoo_q1", "yahoo_q2") and m.kind == "commodity":
        from sibyl.markets.providers_macro import YAHOO_COMMODITY
        return YAHOO_COMMODITY.get(s)        # front-month futures (gold and silver are futures, not spot)
    if m.kind not in ("stock", "etf", "index"):
        return None
    if provider_key in ("yahoo_q1", "yahoo_q2"):
        return s  # our ids follow Yahoo's style (BRK-B, BHP.AX, ^GSPC)
    if provider_key == "nasdaq":
        if m.kind == "index":
            return _NASDAQ_INDEX.get(s)
        if "." in s or s.startswith("^"):
            return None  # US listings only
        return s.replace("-", ".")
    if provider_key == "cnbc":
        if m.kind == "index":
            return _CNBC_INDEX.get(s)
        for suf, cn in _SUFFIX_CNBC.items():
            if s.endswith(suf):
                return s[: -len(suf)] + cn
        if "." in s:
            return None
        return s.replace("-", ".")
    return None


def _need(provider_key: str, m: Market, name: str) -> str:
    sym = symbol_for(provider_key, m)
    if not sym:
        raise SourceError("unsupported", f"{name} does not carry {m.symbol}")
    return sym


# ------------------------------------------------------------------ Yahoo
def _yahoo(host: str, m: Market, interval: str) -> tuple[list[Bar], bool]:
    iv = {"1d": "1d", "1h": "60m"}.get(interval)
    if not iv:
        raise SourceError("unsupported", "Yahoo gives daily or hourly bars here")
    sym = _need("yahoo_q1", m, "Yahoo")
    now = datetime.now(timezone.utc)
    start = now - (timedelta(days=729) if interval == "1h" else timedelta(days=365 * YEARS + 2))
    q = urllib.parse.urlencode({"period1": int(start.timestamp()), "period2": int(now.timestamp()),
                                "interval": iv, "includePrePost": "false", "events": "div,splits"})
    data = net.get_json(f"https://{host}/v8/finance/chart/{urllib.parse.quote(sym)}?{q}", headers=BROWSER_HEADERS)
    chart = data.get("chart") or {}
    res = chart.get("result")
    if not res:
        err = chart.get("error") or {}
        raise SourceError("unsupported", (err.get("description") or "Yahoo returned no result")[:160])
    r = res[0]
    meta = r.get("meta") or {}
    if str(meta.get("symbol", "")).upper() != sym:
        raise SourceError("invalid", "Reply was for a different symbol")
    stamps = r.get("timestamp") or []
    if not stamps:
        raise SourceError("empty", "Yahoo has no history for this range")
    q0 = r["indicators"]["quote"][0]
    opens, highs, lows, closes = q0.get("open"), q0.get("high"), q0.get("low"), q0["close"]
    vols = q0.get("volume") or [None] * len(stamps)
    if len(closes) != len(stamps):
        raise SourceError("invalid", "Yahoo reply columns have different lengths")
    # Daily bars are stamped at the exchange's open; shift by its UTC offset so the date is the trading day
    # (an ASX session opening 10:00 AEDT is 23:00 UTC the day before).
    off = int(meta.get("gmtoffset") or 0) if interval == "1d" else 0
    out = []
    for i, ts in enumerate(stamps):
        c = closes[i]
        if c is None or ts is None:
            continue  # Yahoo pads holidays and unfinished sessions with nulls: skip, never fill
        o = opens[i] if opens else None
        h = highs[i] if highs else None
        lo = lows[i] if lows else None
        out.append(Bar(_iso(ts + off, interval == "1h"), o, h, lo, c, vols[i] if i < len(vols) else None))
    return out, True


@_wrap
def yahoo_q1(m: Market, interval: str) -> tuple[list[Bar], bool]:
    return _yahoo("query1.finance.yahoo.com", m, interval)


@_wrap
def yahoo_q2(m: Market, interval: str) -> tuple[list[Bar], bool]:
    return _yahoo("query2.finance.yahoo.com", m, interval)


# ------------------------------------------------------------------ Nasdaq.com
def _money(v) -> float | None:
    if v is None:
        return None
    s = str(v).strip().replace("$", "").replace(",", "")
    if s in ("", "N/A", "--", "-"):
        return None
    return _num(s)


@_wrap
def nasdaq(m: Market, interval: str) -> tuple[list[Bar], bool]:
    if interval != "1d":
        raise SourceError("unsupported", "Nasdaq.com gives daily bars only")
    sym = _need("nasdaq", m, "Nasdaq.com")
    cls = {"stock": "stocks", "etf": "etf", "index": "index"}[m.kind]
    today = date.today()
    q = urllib.parse.urlencode({"assetclass": cls, "fromdate": (today - timedelta(days=365 * YEARS)).isoformat(),
                                "todate": today.isoformat(), "limit": 9999})
    data = net.get_json(f"https://api.nasdaq.com/api/quote/{urllib.parse.quote(sym)}/historical?{q}",
                        headers=NASDAQ_HEADERS)
    status = data.get("status") or {}
    body = data.get("data")
    if not body:
        msgs = status.get("bCodeMessage") or []
        msg = "; ".join(str(x.get("errorMessage", "")) for x in msgs if isinstance(x, dict)) or "No data"
        raise SourceError("unsupported" if "not exist" in msg.lower() else "empty", msg[:160])
    if str(body.get("symbol", "")).upper() != sym:
        raise SourceError("invalid", "Reply was for a different symbol")
    rows = ((body.get("tradesTable") or {}).get("rows")) or []
    if not rows:
        raise SourceError("empty", "Nasdaq.com has no history for this range")
    out = []
    for r in rows:
        try:
            d = datetime.strptime(r["date"].strip(), "%m/%d/%Y").date().isoformat()
        except (KeyError, ValueError, AttributeError):
            continue
        c = _money(r.get("close"))
        if c is None:
            continue
        out.append(Bar(d, _money(r.get("open")), _money(r.get("high")), _money(r.get("low")), c,
                       _money(r.get("volume"))))
    return out, True


# ------------------------------------------------------------------ CNBC
@_wrap
def cnbc(m: Market, interval: str) -> tuple[list[Bar], bool]:
    if interval != "1d":
        raise SourceError("unsupported", "CNBC gives daily bars here")
    sym = _need("cnbc", m, "CNBC")
    today = date.today()
    start = (today - timedelta(days=365 * YEARS)).strftime("%Y%m%d") + "000000"
    end = today.strftime("%Y%m%d") + "235959"
    data = net.get_json(f"https://ts-api.cnbc.com/harmony/app/bars/{urllib.parse.quote(sym)}/1D/{start}/{end}"
                        f"/adjusted/EST5EDT.json", headers=BROWSER_HEADERS)
    bd = data.get("barData") if isinstance(data, dict) else None
    if not isinstance(bd, dict):
        raise SourceError("invalid", "CNBC reply had no bar data")
    got = bd.get("symbol") or data.get("symbol")
    if got and str(got).upper() != sym.upper():
        raise SourceError("invalid", "Reply was for a different symbol")
    rows = bd.get("priceBars") or []
    if not rows:
        raise SourceError("empty", "CNBC has no history for this symbol")
    out = []
    for r in rows:
        tt = str(r.get("tradeTime") or "")
        if len(tt) >= 8 and tt[:8].isdigit():
            d = f"{tt[:4]}-{tt[4:6]}-{tt[6:8]}"  # trading day as CNBC labels it
        elif r.get("tradeTimeinMills"):
            d = _iso(int(r["tradeTimeinMills"]) / 1000, False)
        else:
            continue
        c = _num(r.get("close"))
        if c is None:
            continue
        out.append(Bar(d, _num(r.get("open")), _num(r.get("high")), _num(r.get("low")), c, _num(r.get("volume"))))
    return out, True


PROVIDERS = {"yahoo_q1": ("Yahoo Finance (query1)", yahoo_q1), "yahoo_q2": ("Yahoo Finance (query2)", yahoo_q2),
             "nasdaq": ("Nasdaq.com", nasdaq), "cnbc": ("CNBC", cnbc)}
KEYLESS = ["yahoo_q1", "yahoo_q2", "nasdaq", "cnbc"]
_KEYED = ["stooq", "tiingo", "twelvedata", "alphavantage"]
# The keyed sources are built for US tickers (Stooq adds ".us"), so they are not offered for indices.
ROUTES = {"stock": KEYLESS + _KEYED, "etf": KEYLESS + _KEYED, "index": list(KEYLESS)}
