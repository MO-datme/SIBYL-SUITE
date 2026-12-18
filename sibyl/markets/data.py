"""Market history: the watchlist catalogue, provider adapters, caching and the router.

Rules: only draw what a named source returned; never invent a value; keep the cause of every failure."""
from __future__ import annotations

import csv
import io
import json
import os
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import urllib.parse
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sibyl.core import net, paths

ERROR_TEXT = {
    "setup": "Data source setup needed", "auth": "API key or plan rejected", "rate_limited": "Source limited",
    "network": "Network problem", "disabled": "Network turned off", "unsupported": "Not supported by source",
    "empty": "No history from source", "invalid": "Reply rejected", "server": "Source fault", "http": "Source error",
    "cooldown": "Waiting before asking again",
}


@dataclass(frozen=True)
class Market:
    symbol: str          # our id, e.g. BTC-USD, EUR/USD, AAPL
    label: str
    kind: str            # crypto, fx, stock, etf, index
    currency: str = "USD"

    @property
    def key(self) -> str:
        return self.symbol


CATALOGUE = [
    Market("BTC-USD", "Bitcoin", "crypto"), Market("ETH-USD", "Ether", "crypto"), Market("SOL-USD", "Solana", "crypto"),
    Market("XRP-USD", "XRP", "crypto"), Market("DOGE-USD", "Dogecoin", "crypto"), Market("ADA-USD", "Cardano", "crypto"),
    Market("LTC-USD", "Litecoin", "crypto"), Market("LINK-USD", "Chainlink", "crypto"),
    Market("EUR/USD", "Euro / US dollar", "fx"), Market("GBP/USD", "Pound / US dollar", "fx"),
    Market("USD/JPY", "US dollar / Yen", "fx", "JPY"), Market("AUD/USD", "Aussie / US dollar", "fx"),
    Market("USD/CAD", "US dollar / Canadian", "fx", "CAD"), Market("USD/CHF", "US dollar / Franc", "fx", "CHF"),
    Market("EUR/GBP", "Euro / Pound", "fx", "GBP"), Market("USD/CNY", "US dollar / Yuan", "fx", "CNY"),
    Market("AAPL", "Apple", "stock"), Market("MSFT", "Microsoft", "stock"), Market("NVDA", "Nvidia", "stock"),
    Market("AMZN", "Amazon", "stock"), Market("GOOGL", "Alphabet", "stock"), Market("TSLA", "Tesla", "stock"),
    Market("META", "Meta", "stock"), Market("SPY", "S&P 500 ETF", "etf"), Market("QQQ", "Nasdaq-100 ETF", "etf"),
    Market("GLD", "Gold ETF", "etf"),
]
DEFAULT_WATCHLIST = ["BTC-USD", "ETH-USD", "EUR/USD", "GBP/USD", "USD/JPY", "AAPL", "MSFT", "SPY"]

KEY_ENV = {"stooq": "SIBYL_STOOQ_KEY", "tiingo": "SIBYL_TIINGO_KEY", "alphavantage": "SIBYL_ALPHAVANTAGE_KEY",
           "twelvedata": "SIBYL_TWELVEDATA_KEY"}
KEY_HELP = {
    "stooq": "Free. Open stooq.com/q/d/?s=aapl.us&get_apikey in a browser, pass the check and copy the key.",
    "tiingo": "Free account at tiingo.com. Personal use only under its terms.",
    "alphavantage": "Free key at alphavantage.co (25 requests a day).",
    "twelvedata": "Free key at twelvedata.com (US stocks on the free plan).",
}
_session_keys: dict[str, str] = {}


def api_key(name: str) -> str:
    if name in _session_keys:
        return _session_keys[name]
    v = os.environ.get(KEY_ENV[name], "")
    if v:
        return v
    try:
        import keyring  # optional: the OS keychain (Windows Credential Manager, KWallet)
        return keyring.get_password("SibylSuite", name) or ""
    except Exception:
        return ""


def set_api_key(name: str, value: str, remember: bool) -> str:
    _session_keys[name] = value.strip()
    if remember:
        try:
            import keyring
            keyring.set_password("SibylSuite", name, value.strip())
            return "Saved in your system keychain."
        except Exception as exc:
            return f"Kept for this session only (keychain unavailable: {exc})."
    return "Kept for this session only."


@dataclass
class Bar:
    t: str          # ISO date or datetime (UTC)
    open: float | None
    high: float | None
    low: float | None
    close: float
    volume: float | None = None


@dataclass
class Attempt:
    source: str
    kind: str        # ok or an ERROR_TEXT key
    message: str


@dataclass
class Series:
    market: str
    interval: str
    bars: list[Bar] = field(default_factory=list)
    source: str = ""
    candles: bool = False
    status: str = ""          # "", stale, cached, unverified, or an error kind
    attempts: list[Attempt] = field(default_factory=list)
    fetched_at: float = 0.0
    note: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.bars)

    @property
    def headline(self) -> str:
        if self.bars:
            return {"stale": "Stale", "cached": "Cached", "unverified": "Date unverified",
                    "disputed": "Sources disagree"}.get(self.status, "")
        return ERROR_TEXT.get(self.status, "No data")


class SourceError(Exception):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


def _wrap(fn):
    def inner(*a, **kw):
        try:
            return fn(*a, **kw)
        except net.NetError as e:
            raise SourceError(e.kind, str(e)) from None
        except SourceError:
            raise
        except (KeyError, ValueError, TypeError, IndexError) as e:
            raise SourceError("invalid", f"Unexpected reply: {e}") from None
    return inner


def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f > 0 and f == f and f != float("inf") else None


def clean(bars: list[Bar]) -> list[Bar]:
    """Drop impossible rows, sort, de-duplicate. Never fills gaps."""
    out = {}
    today = datetime.now(timezone.utc).date().isoformat()
    for b in bars:
        c = _num(b.close)
        if c is None or not b.t:
            continue
        o, h, l = _num(b.open), _num(b.high), _num(b.low)
        if None not in (o, h, l) and not (l <= min(o, c) and h >= max(o, c)):
            o = h = l = None  # inconsistent candle: keep the close only
        if b.t[:10] > today:
            continue
        v = _num(b.volume)
        out[b.t] = Bar(b.t, o, h, l, c, v)
    return [out[k] for k in sorted(out)]


def _iso(ts: float, intraday: bool) -> str:
    d = datetime.fromtimestamp(ts, timezone.utc)
    return d.strftime("%Y-%m-%dT%H:%M") if intraday else d.date().isoformat()


# ------------------------------------------------------------------ providers
@_wrap
def coinbase(m: Market, interval: str) -> tuple[list[Bar], bool]:
    gran = {"1d": 86400, "1h": 3600}.get(interval)
    if not gran:
        raise SourceError("unsupported", "Coinbase gives daily or hourly candles")
    bars = []
    end = datetime.now(timezone.utc)
    for _ in range(4 if interval == "1d" else 2):  # 300 candles per request
        start = end - timedelta(seconds=gran * 300)
        q = urllib.parse.urlencode({"granularity": gran, "start": start.isoformat(), "end": end.isoformat()})
        rows = net.get_json(f"https://api.exchange.coinbase.com/products/{m.symbol}/candles?{q}")
        if isinstance(rows, dict):
            raise SourceError("unsupported", rows.get("message", "Unknown product"))
        if not rows:
            break
        for t, lo, hi, op, cl, vol in rows:
            bars.append(Bar(_iso(t, interval != "1d"), op, hi, lo, cl, vol))
        end = start
    return bars, True


@_wrap
def kraken(m: Market, interval: str) -> tuple[list[Bar], bool]:
    mins = {"1d": 1440, "1h": 60}.get(interval)
    if not mins:
        raise SourceError("unsupported", "Kraken gives daily or hourly candles")
    base = m.symbol.split("-")[0]
    pair = ("XBT" if base == "BTC" else "XDG" if base == "DOGE" else base) + "USD"
    data = net.get_json(f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval={mins}")
    if data.get("error"):
        msg = "; ".join(data["error"])
        raise SourceError("unsupported" if "Unknown asset" in msg else "invalid", msg)
    result = data["result"]
    key = next(k for k in result if k != "last")
    return [Bar(_iso(r[0], interval != "1d"), r[1], r[2], r[3], r[4], r[6]) for r in result[key]], True


@_wrap
def bitstamp(m: Market, interval: str) -> tuple[list[Bar], bool]:
    step = {"1d": 86400, "1h": 3600}.get(interval)
    if not step:
        raise SourceError("unsupported", "Bitstamp gives daily or hourly candles")
    pair = m.symbol.replace("-", "").lower()
    data = net.get_json(f"https://www.bitstamp.net/api/v2/ohlc/{pair}/?step={step}&limit=1000")
    rows = data["data"]["ohlc"]
    if data["data"].get("pair", "").replace("/", "").lower() not in ("", pair):
        raise SourceError("invalid", "Reply was for a different pair")
    return [Bar(_iso(int(r["timestamp"]), interval != "1d"), r["open"], r["high"], r["low"], r["close"], r["volume"])
            for r in rows], True


COINGECKO_IDS = {"BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana", "XRP": "ripple", "DOGE": "dogecoin",
                 "ADA": "cardano", "LTC": "litecoin", "LINK": "chainlink", "BNB": "binancecoin"}


@_wrap
def coingecko(m: Market, interval: str) -> tuple[list[Bar], bool]:
    if interval != "1d":
        raise SourceError("unsupported", "CoinGecko (free) gives daily values here")
    cid = COINGECKO_IDS.get(m.symbol.split("-")[0])
    if not cid:
        raise SourceError("unsupported", "Unknown coin for CoinGecko")
    data = net.get_json(f"https://api.coingecko.com/api/v3/coins/{cid}/market_chart?vs_currency=usd&days=365")
    return [Bar(_iso(ms / 1000, False), None, None, None, p) for ms, p in data["prices"]], False


@_wrap
def frankfurter(m: Market, interval: str) -> tuple[list[Bar], bool]:
    if interval != "1d":
        raise SourceError("unsupported", "Reference rates are daily only")
    base, quote = m.symbol.split("/")
    start = (date.today() - timedelta(days=365 * 5)).isoformat()
    data = net.get_json(f"https://api.frankfurter.app/{start}..?from={base}&to={quote}")
    if data.get("base") != base:
        raise SourceError("invalid", "Reply was for a different currency")
    return [Bar(d, None, None, None, v[quote]) for d, v in data["rates"].items() if quote in v], False


@_wrap
def stooq(m: Market, interval: str) -> tuple[list[Bar], bool]:
    key = api_key("stooq")
    if not key:
        raise SourceError("setup", "Stooq needs a free key")
    i = {"1d": "d", "1w": "w", "1mo": "m"}.get(interval)
    if not i:
        raise SourceError("unsupported", "Stooq gives daily, weekly or monthly bars")
    sym = m.symbol.lower() + ".us"
    body = net.request(f"https://stooq.com/q/d/l/?s={urllib.parse.quote(sym)}&i={i}&apikey={urllib.parse.quote(key)}")
    text = body.decode("utf-8", "replace")
    if "apikey" in text.lower() and "Date" not in text[:40]:
        raise SourceError("auth", "Stooq did not accept the key")
    if text.strip().lower().startswith("no data"):
        raise SourceError("empty", "Stooq has no data for this symbol")
    rows = list(csv.DictReader(io.StringIO(text)))
    return [Bar(r["Date"], r.get("Open"), r.get("High"), r.get("Low"), r["Close"], _num(r.get("Volume")))
            for r in rows], True


@_wrap
def tiingo(m: Market, interval: str) -> tuple[list[Bar], bool]:
    key = api_key("tiingo")
    if not key:
        raise SourceError("setup", "Tiingo needs a free key")
    if interval != "1d":
        raise SourceError("unsupported", "Daily bars only here")
    start = (date.today() - timedelta(days=365 * 5)).isoformat()
    rows = net.get_json(f"https://api.tiingo.com/tiingo/daily/{urllib.parse.quote(m.symbol.lower())}/prices?"
                        f"startDate={start}", headers={"Authorization": f"Token {key}"})
    if isinstance(rows, dict):
        raise SourceError("auth" if "token" in json.dumps(rows).lower() else "invalid", rows.get("detail", "Rejected"))
    return [Bar(r["date"][:10], r.get("adjOpen"), r.get("adjHigh"), r.get("adjLow"), r["adjClose"], r.get("adjVolume"))
            for r in rows], True


@_wrap
def alphavantage(m: Market, interval: str) -> tuple[list[Bar], bool]:
    key = api_key("alphavantage")
    if not key:
        raise SourceError("setup", "Alpha Vantage needs a free key")
    fn = {"1d": "TIME_SERIES_DAILY", "1w": "TIME_SERIES_WEEKLY", "1mo": "TIME_SERIES_MONTHLY"}.get(interval)
    if not fn:
        raise SourceError("unsupported", "Daily, weekly or monthly only")
    data = net.get_json(f"https://www.alphavantage.co/query?function={fn}&symbol={urllib.parse.quote(m.symbol)}"
                        f"&apikey={urllib.parse.quote(key)}")
    if "Note" in data or "Information" in data:
        msg = data.get("Note") or data.get("Information")
        raise SourceError("rate_limited" if "frequency" in msg.lower() or "limit" in msg.lower() else "auth", msg[:160])
    if "Error Message" in data:
        raise SourceError("unsupported", data["Error Message"][:160])
    series = next(v for k, v in data.items() if "Time Series" in k)
    return [Bar(d, v["1. open"], v["2. high"], v["3. low"], v["4. close"], _num(v.get("5. volume")))
            for d, v in series.items()], True


@_wrap
def twelvedata(m: Market, interval: str) -> tuple[list[Bar], bool]:
    key = api_key("twelvedata")
    if not key:
        raise SourceError("setup", "Twelve Data needs a free key")
    iv = {"1d": "1day", "1w": "1week", "1mo": "1month", "1h": "1h"}[interval]
    data = net.get_json(f"https://api.twelvedata.com/time_series?symbol={urllib.parse.quote(m.symbol)}&interval={iv}"
                        f"&outputsize=5000&apikey={urllib.parse.quote(key)}")
    if data.get("status") == "error":
        code = data.get("code")
        raise SourceError("rate_limited" if code == 429 else "auth" if code in (401, 403) else "unsupported",
                          data.get("message", "Error")[:160])
    if data.get("meta", {}).get("symbol", m.symbol).upper() != m.symbol.upper():
        raise SourceError("invalid", "Reply was for a different symbol")
    return [Bar(v["datetime"].replace(" ", "T")[:16], v["open"], v["high"], v["low"], v["close"], _num(v.get("volume")))
            for v in data["values"]], True


PROVIDERS = {"coinbase": ("Coinbase", coinbase), "kraken": ("Kraken", kraken), "bitstamp": ("Bitstamp", bitstamp),
             "coingecko": ("CoinGecko", coingecko), "frankfurter": ("Frankfurter (ECB rates)", frankfurter),
             "stooq": ("Stooq", stooq), "tiingo": ("Tiingo", tiingo), "alphavantage": ("Alpha Vantage", alphavantage),
             "twelvedata": ("Twelve Data", twelvedata)}
ROUTES: dict[str, list[str]] = {}   # filled from the providers_* modules at the bottom of this file
STALE_DAYS = {"crypto": 3, "fx": 6, "stock": 6, "etf": 6, "index": 6, "commodity": 6, "rate": 6}
# Undocumented web endpoints (keyless). On by default; can be turned off in Data sources.
UNOFFICIAL = {"yahoo_q1", "yahoo_q2", "nasdaq", "cnbc"}


def unofficial_allowed() -> bool:
    return os.environ.get("SIBYL_NO_UNOFFICIAL") != "1" and _session_keys.get("unofficial") != "0"


# ------------------------------------------------------------------ import / export
IMPORT_DIR = paths.folder("config", "markets", "imports")


def import_csv(symbol: str, src: Path) -> int:
    """Read a daily history CSV (Date, Open, High, Low, Close, Volume in any order/case). Returns row count."""
    text = src.read_text(encoding="utf-8-sig", errors="replace")
    sample = text[:2048]
    dialect = csv.Sniffer().sniff(sample, delimiters=",;\t") if sample else csv.excel
    rows = list(csv.DictReader(io.StringIO(text), dialect=dialect))
    if not rows:
        raise ValueError("The file has no rows.")
    cols = {c.lower().strip(): c for c in rows[0].keys() if c}
    dcol = cols.get("date") or cols.get("datetime") or cols.get("time")
    ccol = cols.get("close") or cols.get("adj close") or cols.get("price")
    if not dcol or not ccol:
        raise ValueError("Needs a Date column and a Close (or Price) column.")
    bars = []
    for r in rows:
        d = (r.get(dcol) or "").strip()
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d", "%d.%m.%Y"):
            try:
                d = datetime.strptime(d[:10], fmt).date().isoformat()
                break
            except ValueError:
                continue
        else:
            continue
        g = lambda k: (r.get(cols[k]) or "").replace(",", "") if k in cols else None
        bars.append(Bar(d, g("open"), g("high"), g("low"), (r.get(ccol) or "").replace(",", ""), _num(g("volume"))))
    bars = clean(bars)
    if not bars:
        raise ValueError("No usable rows (dates and positive prices are needed).")
    dest = IMPORT_DIR / (symbol.replace("/", "_") + ".json")
    dest.write_text(json.dumps([asdict(b) for b in bars]), encoding="utf-8")
    return len(bars)


def imported(symbol: str) -> list[Bar] | None:
    p = IMPORT_DIR / (symbol.replace("/", "_") + ".json")
    if not p.exists():
        return None
    try:
        return [Bar(**b) for b in json.loads(p.read_text(encoding="utf-8"))]
    except (OSError, ValueError, TypeError):
        return None


def remove_import(symbol: str) -> bool:
    p = IMPORT_DIR / (symbol.replace("/", "_") + ".json")
    if p.exists():
        p.unlink()
        return True
    return False


def _cell(v) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s


def export_csv(series_list: list[Series], dest: Path) -> int:
    n = 0
    with open(dest, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["market", "interval", "source", "date", "open", "high", "low", "close", "volume"])
        for s in series_list:
            for b in s.bars:
                w.writerow([_cell(s.market), s.interval, _cell(s.source), b.t, b.open or "", b.high or "",
                            b.low or "", b.close, b.volume or ""])
                n += 1
    return n


# ------------------------------------------------------------------ aggregation
def resample(bars: list[Bar], interval: str) -> list[Bar]:
    """Build weekly or monthly bars from real daily bars only."""
    groups: dict[str, list[Bar]] = {}
    for b in bars:
        d = date.fromisoformat(b.t[:10])
        key = (d - timedelta(days=d.weekday())).isoformat() if interval == "1w" else d.replace(day=1).isoformat()
        groups.setdefault(key, []).append(b)
    out = []
    for key in sorted(groups):
        g = groups[key]
        full = all(x.open and x.high and x.low for x in g)
        out.append(Bar(g[-1].t[:10], g[0].open if full else None, max(x.high for x in g) if full else None,
                       min(x.low for x in g) if full else None, g[-1].close,
                       sum(x.volume or 0 for x in g) or None))
    return out


# ------------------------------------------------------------------ router
def compare(a: list[Bar], b: list[Bar], kind: str, last: int = 5) -> tuple[int, float] | None:
    """Compare the latest closes two sources share. Returns (dates compared, worst gap) or None with no overlap.
    The gap is relative (0.01 = 1%), except for rates, where it is in percentage points."""
    bm = {x.t[:16]: x.close for x in b}
    common = [(x.close, bm[x.t[:16]]) for x in a if x.t[:16] in bm][-last:]
    if not common:
        return None
    if kind == "rate":
        gap = max(abs(float(x) - float(y)) for x, y in common)
    else:
        gap = max(abs(float(x) - float(y)) / max(float(x), float(y)) for x, y in common)
    return len(common), gap


# Sources that serve the same underlying data: one cannot confirm the other.
FAMILY = {"yahoo_q2": "yahoo_q1", "frankfurter_dev": "frankfurter"}
AGREE = {"crypto": 0.015, "fx": 0.006, "stock": 0.01, "etf": 0.01, "index": 0.01, "commodity": 0.03, "rate": 0.06}


class Router:
    """Asks several sources at once (in priority order), takes the best one that answers, cross-checks its latest
    closes against a second independent source, and falls back to the disk cache of any age before giving up."""

    CACHE_TTL = {"1h": 15 * 60, "1d": 3 * 3600, "1w": 3 * 3600, "1mo": 3 * 3600}
    COOLDOWN = 15 * 60
    PARALLEL = 3          # sources asked at the same time
    CHECK_WAIT = 6.0      # seconds to wait for a second source to confirm the first

    def __init__(self):
        self.cache_dir = paths.folder("cache", "markets")
        self.cooldown: dict[str, float] = {}
        self.lock = threading.Lock()
        self.last_call: dict[str, float] = {}

    def _cache_path(self, m: Market, interval: str) -> Path:
        return self.cache_dir / f"{m.symbol.replace('/', '_')}_{interval}.json"

    def _read_cache(self, m: Market, interval: str) -> Series | None:
        p = self._cache_path(m, interval)
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            return Series(d["market"], d["interval"], [Bar(**b) for b in d["bars"]], d["source"], d["candles"],
                          fetched_at=d["fetched_at"], note=d.get("note", ""))
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _write_cache(self, s: Series) -> None:
        d = {"market": s.market, "interval": s.interval, "bars": [asdict(b) for b in s.bars], "source": s.source,
             "candles": s.candles, "fetched_at": s.fetched_at, "note": s.note}
        m = next((c for c in CATALOGUE if c.symbol == s.market), Market(s.market, s.market, "stock"))
        try:
            self._cache_path(m, s.interval).write_text(json.dumps(d), encoding="utf-8")
        except OSError:
            pass
        files = sorted(self.cache_dir.glob("*.json"), key=lambda p: p.stat().st_mtime)
        for old in files[:-600]:
            old.unlink(missing_ok=True)

    def _call(self, key: str, m: Market, interval: str):
        """One source, with at least a second between calls to it. Returns (bars, candles) or a SourceError."""
        with self.lock:
            wait = max(0.0, 1.0 - (time.time() - self.last_call.get(key, 0)))
            self.last_call[key] = time.time() + wait
        if wait:
            time.sleep(wait)
        try:
            bars, candles = PROVIDERS[key][1](m, interval)
            bars = clean(bars)
            if not bars:
                raise SourceError("empty", "The source answered with no usable rows")
            return bars, candles
        except SourceError as e:
            if e.kind in ("rate_limited", "auth"):
                self.cooldown[key] = time.time() + self.COOLDOWN
            return e
        except Exception as e:  # a parser bug in one source must never stop the others
            return SourceError("invalid", f"Unexpected reply: {e}")

    def history(self, m: Market, interval: str = "1d", force: bool = False, cached_only: bool = False) -> Series:
        base_iv = "1d" if interval in ("1w", "1mo") else interval
        imp = imported(m.symbol) if base_iv == "1d" else None
        if imp:
            s = Series(m.symbol, interval, imp, "Your imported CSV", all(b.open for b in imp), fetched_at=time.time())
            return self._finish(m, s, interval)
        cached = self._read_cache(m, base_iv)
        if cached and (cached_only or (not force and time.time() - cached.fetched_at < self.CACHE_TTL[base_iv])):
            return self._finish(m, cached, interval)
        if cached_only:
            return Series(m.symbol, interval, status="empty", note="Not loaded yet")

        attempts: dict[str, Attempt] = {}
        order: list[str] = []
        for key in ROUTES.get(m.kind, []):
            name = PROVIDERS[key][0]
            if key in UNOFFICIAL and not unofficial_allowed():
                attempts[key] = Attempt(name, "setup", "Unofficial web sources are turned off in Data sources")
            elif self.cooldown.get(key, 0) > time.time():
                left = int(self.cooldown[key] - time.time())
                attempts[key] = Attempt(name, "cooldown", f"Asked too recently; waiting {left // 60 + 1} more minutes")
            else:
                order.append(key)
        results: dict[str, object] = {}
        winner = None
        pool = ThreadPoolExecutor(max_workers=self.PARALLEL, thread_name_prefix="markets")
        running = {}
        nxt = 0

        def top_up(limit: int = self.PARALLEL):
            nonlocal nxt
            while len(running) < limit and nxt < len(order):
                k = order[nxt]
                nxt += 1
                running[pool.submit(self._call, k, m, base_iv)] = k

        def collect(timeout=None) -> bool:
            done, _ = wait(list(running), timeout=timeout, return_when=FIRST_COMPLETED)
            for f in done:
                results[running.pop(f)] = f.result()
            return bool(done)

        try:
            top_up()
            while running:
                collect()
                if any(isinstance(r, SourceError) and r.kind == "disabled" for r in results.values()):
                    break
                for k in order:  # the best-ranked source that answered, once every better one has failed
                    if k not in results:
                        break
                    if not isinstance(results[k], SourceError):
                        winner = k
                        break
                if winner:
                    break
                top_up()
            check = None
            if winner:  # cross-check with a second source; give it a few seconds at most
                deadline = time.time() + self.CHECK_WAIT
                while True:
                    others = [k for k in order if FAMILY.get(k, k) != FAMILY.get(winner, winner) and k in results
                              and not isinstance(results[k], SourceError)
                              and compare(results[winner][0], results[k][0], m.kind)]
                    if others:
                        check = others[0]
                        break
                    top_up(1 if not running else len(running))
                    left = deadline - time.time()
                    if not running or left <= 0 or not collect(left):
                        break
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

        for k in order:
            if k not in results:
                continue
            r = results[k]
            name = PROVIDERS[k][0]
            attempts[k] = (Attempt(name, r.kind, str(r)) if isinstance(r, SourceError)
                           else Attempt(name, "ok", f"{len(r[0])} observations"))
        listed = [attempts[k] for k in ROUTES.get(m.kind, []) if k in attempts]

        if winner:
            bars, candles = results[winner]
            s = Series(m.symbol, base_iv, bars, PROVIDERS[winner][0], candles and all(b.open for b in bars[-50:]),
                       attempts=listed, fetched_at=time.time())
            if check:
                n, gap = compare(bars, results[check][0], m.kind)
                shown = f"{gap:.2f} points" if m.kind == "rate" else f"{gap * 100:.2f}%"
                if gap <= AGREE.get(m.kind, 0.015):
                    s.note = f"Checked against {PROVIDERS[check][0]}: last {n} closes agree within {shown}"
                else:
                    s.note = f"{PROVIDERS[check][0]} differs by up to {shown} on the last {n} closes"
                    s.status = "disputed"
            else:
                s.note = "Not cross-checked: no second source answered"
            self._write_cache(s)
            s.interval = interval
            return self._finish(m, s, interval, keep_status=s.status == "disputed")
        if cached:
            cached.attempts = listed
            cached.status = "cached"
            cached.note = "Every source failed; showing the last saved copy"
            return self._finish(m, cached, interval, keep_status=True)
        kinds = [a.kind for a in listed]
        status = next((k for k in ("auth", "rate_limited", "network", "disabled", "invalid", "server", "empty",
                                   "unsupported", "setup", "cooldown") if k in kinds), "setup")
        if all(k in ("setup", "cooldown") for k in kinds):
            status = "setup"
        return Series(m.symbol, interval, status=status, attempts=listed)

    def _finish(self, m: Market, s: Series, interval: str, keep_status: bool = False) -> Series:
        if interval in ("1w", "1mo") and s.bars:
            s.bars = resample(s.bars, interval)
            s.interval = interval
        if s.bars and not keep_status:
            last = s.bars[-1].t[:10]
            try:
                age = (date.today() - date.fromisoformat(last)).days
                s.status = "stale" if age > STALE_DAYS.get(m.kind, 6) + (31 if interval == "1mo" else 7 if interval == "1w" else 0) else ""
            except ValueError:
                s.status = "unverified"
        return s

    def clear_cooldowns(self) -> None:
        self.cooldown.clear()


# ------------------------------------------------------------------ the provider modules
# Imported last: they use Bar, Market, SourceError and _wrap from this module.
from sibyl.markets import providers_crypto, providers_equity, providers_macro  # noqa: E402

for _mod in (providers_crypto, providers_equity, providers_macro):
    PROVIDERS.update(_mod.PROVIDERS)
    for _sym in _mod.CATALOGUE:
        if all(c.symbol != _sym.symbol for c in CATALOGUE):
            CATALOGUE.append(_sym)
COINGECKO_IDS.update(providers_crypto.COINGECKO_IDS_EXTRA)
ROUTES.update(providers_crypto.ROUTES)
ROUTES.update(providers_equity.ROUTES)
ROUTES.update(providers_macro.ROUTES)
ROUTES["index"] = ROUTES["index"] + [providers_macro.INDEX_FALLBACK]
