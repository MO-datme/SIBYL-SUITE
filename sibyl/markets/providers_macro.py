"""Keyless official sources for currencies, commodities and interest rates.

Same rules as data.py: only values a named source returned; derived crosses are labelled as derived;
every failure keeps its cause. Daily ("1d") history only; the router builds weekly/monthly bars."""
from __future__ import annotations

import csv
import io
import urllib.parse
from datetime import date, datetime, timedelta

from sibyl.core import net
from sibyl.markets.data import Bar, Market, SourceError, _num, _wrap

YEARS = 5
FAWAZ_WEEKS = 26        # dated snapshots: one request each, so keep the window short and bounded


def _start() -> str:
    return (date.today() - timedelta(days=365 * YEARS)).isoformat()


def _daily_only(interval: str, who: str) -> None:
    if interval != "1d":
        raise SourceError("unsupported", f"{who} gives daily values only")


def _pair(m: Market) -> tuple[str, str]:
    if m.symbol.count("/") != 1:
        raise SourceError("unsupported", "Not a currency pair")
    a, b = m.symbol.upper().split("/")
    return a, b


def _text(body: bytes) -> str:
    text = body.decode("utf-8-sig", "replace")
    if text.lstrip()[:1] == "<":
        raise SourceError("invalid", "Got a web page instead of data")
    return text


def _ratio(num: float, den: float) -> float:
    return round(num / den, 6)


# ------------------------------------------------------------------ Frankfurter (new official host)
FRANKFURTER_CURRENCIES = {"EUR", "USD", "JPY", "GBP", "AUD", "CAD", "CHF", "CNY", "NZD", "SGD", "HKD", "INR", "KRW",
                          "MXN", "BRL", "ZAR", "SEK", "NOK", "DKK", "PLN", "CZK", "HUF", "TRY", "ILS", "IDR", "MYR",
                          "PHP", "THB", "ISK", "RON", "BGN"}


@_wrap
def frankfurter_dev(m: Market, interval: str) -> tuple[list[Bar], bool]:
    _daily_only(interval, "Frankfurter")
    base, quote = _pair(m)
    data = net.get_json(f"https://api.frankfurter.dev/v1/{_start()}..?from={base}&to={quote}")
    if data.get("base") != base:
        raise SourceError("invalid", "Reply was for a different currency")
    return [Bar(d, None, None, None, v[quote]) for d, v in data["rates"].items() if quote in v], False


# ------------------------------------------------------------------ ECB Data Portal (SDMX REST, CSV)
ECB_CURRENCIES = FRANKFURTER_CURRENCIES  # same ECB euro reference rate basket


def ecb_series(currencies: list[str], start: str) -> dict[str, dict[str, float]]:
    """{currency: {date: units per 1 EUR}} from the ECB daily euro reference rates."""
    key = "+".join(sorted(set(currencies)))
    q = urllib.parse.urlencode({"startPeriod": start, "format": "csvdata", "detail": "dataonly"})
    text = _text(net.request(f"https://data-api.ecb.europa.eu/service/data/EXR/D.{key}.EUR.SP00.A?{q}"))
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        raise SourceError("empty", "ECB returned no observations")
    for col in ("CURRENCY", "TIME_PERIOD", "OBS_VALUE"):
        if col not in rows[0]:
            raise SourceError("invalid", f"ECB reply lacks the {col} column")
    out: dict[str, dict[str, float]] = {c: {} for c in currencies}
    for r in rows:
        cur = r["CURRENCY"]
        if cur not in out or r.get("CURRENCY_DENOM", "EUR") != "EUR" or r.get("FREQ", "D") != "D":
            raise SourceError("invalid", "ECB reply was for a different series")
        v = _num(r["OBS_VALUE"])
        if v is not None:
            out[cur][r["TIME_PERIOD"][:10]] = v
    return out


@_wrap
def ecb(m: Market, interval: str) -> tuple[list[Bar], bool]:
    _daily_only(interval, "ECB")
    base, quote = _pair(m)
    if not {base, quote} <= ECB_CURRENCIES | {"EUR"} or base == quote:
        raise SourceError("unsupported", "ECB has no reference rate for this currency")
    need = [c for c in (base, quote) if c != "EUR"]
    s = ecb_series(need, _start())
    if base == "EUR":            # EUR/X is the published rate itself
        return [Bar(d, None, None, None, v) for d, v in s[quote].items()], False
    if quote == "EUR":           # X/EUR = 1 / (X per EUR)
        return [Bar(d, None, None, None, _ratio(1.0, v)) for d, v in s[base].items()], False
    a, b = s[base], s[quote]     # B per A = (B per EUR) / (A per EUR), only on dates both were published
    return [Bar(d, None, None, None, _ratio(b[d], a[d])) for d in sorted(a.keys() & b.keys())], False


# ------------------------------------------------------------------ FRED (St. Louis Fed) keyless CSV
# H.10 noon buying rates. True: series is USD per unit of that currency; False: units per USD.
FRED_FX = {"EUR": ("DEXUSEU", True), "GBP": ("DEXUSUK", True), "AUD": ("DEXUSAL", True), "NZD": ("DEXUSNZ", True),
           "JPY": ("DEXJPUS", False), "CAD": ("DEXCAUS", False), "CHF": ("DEXSZUS", False),
           "CNY": ("DEXCHUS", False), "SGD": ("DEXSIUS", False), "HKD": ("DEXHKUS", False),
           "INR": ("DEXINUS", False), "KRW": ("DEXKOUS", False), "MXN": ("DEXMXUS", False),
           "BRL": ("DEXBZUS", False), "ZAR": ("DEXSFUS", False)}
FRED_COMMODITY = {"WTI": "DCOILWTICO", "BRENT": "DCOILBRENTEU", "NATGAS": "DHHNGSP"}
FRED_RATE = {"US10Y": "DGS10", "US2Y": "DGS2", "US5Y": "DGS5", "US30Y": "DGS30", "US3M": "DGS3MO", "FEDFUNDS": "DFF"}
FRED_INDEX = {"^GSPC": "SP500", "^IXIC": "NASDAQCOM", "^DJI": "DJIA", "^VIX": "VIXCLS"}
FRED_SERIES = {**FRED_COMMODITY, **FRED_RATE, **FRED_INDEX}
INDEX_FALLBACK = "fred"   # provider key that serves FRED_INDEX symbols (kind "index")


def fred_series(series: str, start: str) -> dict[str, float]:
    """{date: value}. Missing days come as "." (old format) or an empty cell (current format) and are skipped."""
    q = urllib.parse.urlencode({"id": series, "cosd": start})
    text = _text(net.request(f"https://fred.stlouisfed.org/graph/fredgraph.csv?{q}"))
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if not header or len(header) < 2 or header[1].strip().upper() != series.upper():
        raise SourceError("invalid", "FRED reply was for a different series")
    out = {}
    for row in reader:
        if len(row) < 2 or row[1].strip() in ("", "."):
            continue
        v = _num(row[1])
        if v is not None:
            out[row[0][:10]] = v
    return out


@_wrap
def fred(m: Market, interval: str) -> tuple[list[Bar], bool]:
    _daily_only(interval, "FRED")
    sid = FRED_SERIES.get(m.symbol)
    if not sid:
        raise SourceError("unsupported", "No FRED series for this market")
    return [Bar(d, None, None, None, v) for d, v in fred_series(sid, _start()).items()], False


def _usd_per(cur: str, start: str) -> dict[str, float] | None:
    """USD per 1 unit of cur from H.10 (None means USD itself)."""
    if cur == "USD":
        return None
    sid, direct = FRED_FX[cur]
    s = fred_series(sid, start)
    return s if direct else {d: 1.0 / v for d, v in s.items()}


@_wrap
def fred_fx(m: Market, interval: str) -> tuple[list[Bar], bool]:
    _daily_only(interval, "FRED")
    base, quote = _pair(m)
    if base == quote or not {base, quote} <= FRED_FX.keys() | {"USD"}:
        raise SourceError("unsupported", "No Fed H.10 rate for this currency")
    start = _start()
    # Use the published number untouched when the pair is exactly one H.10 series.
    if quote == "USD" and FRED_FX[base][1] or base == "USD" and not FRED_FX[quote][1]:
        sid = FRED_FX[base if quote == "USD" else quote][0]
        return [Bar(d, None, None, None, v) for d, v in fred_series(sid, start).items()], False
    a, b = _usd_per(base, start), _usd_per(quote, start)
    if a is None:
        return [Bar(d, None, None, None, _ratio(1.0, v)) for d, v in b.items()], False
    if b is None:
        return [Bar(d, None, None, None, round(v, 6)) for d, v in a.items()], False
    return [Bar(d, None, None, None, _ratio(a[d], b[d])) for d in sorted(a.keys() & b.keys())], False


# ------------------------------------------------------------------ US Treasury daily par yield curve
TREASURY_COL = {"US10Y": "10 Yr", "US2Y": "2 Yr", "US5Y": "5 Yr", "US30Y": "30 Yr", "US3M": "3 Mo"}


@_wrap
def treasury(m: Market, interval: str) -> tuple[list[Bar], bool]:
    _daily_only(interval, "US Treasury")
    col = TREASURY_COL.get(m.symbol)
    if not col:
        raise SourceError("unsupported", "Not a Treasury par yield")
    bars = []
    this_year = date.today().year
    for year in range(this_year - YEARS, this_year + 1):  # one CSV per calendar year
        url = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
               f"{year}/all?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv")
        rows = list(csv.DictReader(io.StringIO(_text(net.request(url)))))
        if rows and col not in rows[0]:
            raise SourceError("invalid", f"Treasury reply lacks the {col} column")
        for r in rows:
            d = datetime.strptime(r["Date"].strip(), "%m/%d/%Y").date()
            if d.year != year:
                raise SourceError("invalid", "Treasury reply was for a different year")
            v = _num(r[col])
            if v is not None:
                bars.append(Bar(d.isoformat(), None, None, None, v))
    return bars, False


# ------------------------------------------------------------------ New York Fed effective fed funds rate
@_wrap
def nyfed(m: Market, interval: str) -> tuple[list[Bar], bool]:
    _daily_only(interval, "New York Fed")
    if m.symbol != "FEDFUNDS":
        raise SourceError("unsupported", "New York Fed serves the effective fed funds rate here")
    q = urllib.parse.urlencode({"startDate": _start(), "endDate": date.today().isoformat()})
    data = net.get_json(f"https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json?{q}")
    rows = data["refRates"]
    if any(r.get("type") != "EFFR" for r in rows):
        raise SourceError("invalid", "Reply was for a different rate")
    return [Bar(r["effectiveDate"][:10], None, None, None, r["percentRate"]) for r in rows], False


# ------------------------------------------------------------------ fawazahmed0 exchange-api (daily snapshots)
FAWAZ_CODES = FRANKFURTER_CURRENCIES | {"XAU", "XAG"}


def _fawaz_get(base: str, day: str | None) -> dict:
    tag = day or "latest"
    urls = [f"https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@{tag}/v1/currencies/{base}.json",
            f"https://{tag}.currency-api.pages.dev/v1/currencies/{base}.json" if day
            else f"https://currency-api.pages.dev/v1/currencies/{base}.json"]
    err: net.NetError | None = None
    for u in urls:
        try:
            return net.get_json(u)
        except net.NetError as e:
            if e.kind == "disabled":
                raise
            err = e
    raise err


@_wrap
def fawaz(m: Market, interval: str) -> tuple[list[Bar], bool]:
    """Latest value plus weekly snapshots for FAWAZ_WEEKS weeks (one request each, so history is short)."""
    _daily_only(interval, "Exchange API")
    base, quote = _pair(m)
    if base == quote or not {base, quote} <= FAWAZ_CODES:
        raise SourceError("unsupported", "Not served by the exchange API")
    b, q = base.lower(), quote.lower()
    latest = _fawaz_get(b, None)
    days = [None] + [(date.fromisoformat(latest["date"]) - timedelta(weeks=w)).isoformat()
                     for w in range(1, FAWAZ_WEEKS + 1)]
    bars, first_err = [], None
    for day in days:
        try:
            data = latest if day is None else _fawaz_get(b, day)
        except net.NetError as e:
            first_err = first_err or e
            if e.kind in ("network", "rate_limited", "disabled"):
                break       # stop asking; keep what we have
            continue        # a missing snapshot (404) is a gap, not an error
        if day is not None and data.get("date") != day:
            continue        # snapshot for another date: do not relabel it
        if not isinstance(data.get(b), dict):
            raise SourceError("invalid", "Reply was for a different currency")
        v = data[b].get(q)
        if _num(v) is not None:
            bars.append(Bar(data["date"], None, None, None, v))
    if not bars and first_err:
        raise first_err
    return bars, False


# ------------------------------------------------------------------ registry
PROVIDERS = {
    "frankfurter_dev": ("Frankfurter v1 (ECB rates)", frankfurter_dev),
    "ecb": ("ECB Data Portal (crosses derived from ECB reference rates)", ecb),
    "fred_fx": ("FRED / Fed H.10 (crosses derived)", fred_fx),
    "fred": ("FRED (St. Louis Fed)", fred),
    "treasury": ("US Treasury par yields", treasury),
    "nyfed": ("New York Fed (EFFR)", nyfed),
    "fawaz": ("Exchange API (weekly snapshots)", fawaz),
}
# "yahoo_q1" belongs to another module (Yahoo futures). Drop it when merging if it is not in PROVIDERS.
YAHOO_COMMODITY = {"XAU/USD": "GC=F", "XAG/USD": "SI=F", "WTI": "CL=F", "BRENT": "BZ=F", "NATGAS": "NG=F"}
ROUTES = {
    "fx": ["frankfurter", "frankfurter_dev", "ecb", "fred_fx", "fawaz", "yahoo_q1", "yahoo_q2"],
    "commodity": ["fred", "fawaz", "yahoo_q1", "yahoo_q2"],
    "rate": ["fred", "treasury", "nyfed"],
}
STALE_DAYS = {"commodity": 6, "rate": 6}

_FX_SET = {"frankfurter": FRANKFURTER_CURRENCIES, "frankfurter_dev": FRANKFURTER_CURRENCIES,
           "ecb": ECB_CURRENCIES | {"EUR"}, "fred_fx": FRED_FX.keys() | {"USD"}, "fawaz": FAWAZ_CODES}


def serves(key: str, m: Market) -> bool:
    """Whether provider `key` has data for market m (static check, no network)."""
    if key in _FX_SET:
        if "/" not in m.symbol:
            return False
        a, b = m.symbol.upper().split("/", 1)
        return a != b and {a, b} <= _FX_SET[key]
    if key == "fred":
        return m.symbol in FRED_SERIES
    if key == "treasury":
        return m.symbol in TREASURY_COL
    if key == "nyfed":
        return m.symbol == "FEDFUNDS"
    if key in ("yahoo_q1", "yahoo_q2"):
        return m.symbol in YAHOO_COMMODITY or m.kind == "fx"
    return False


CATALOGUE = [
    Market("NZD/USD", "Kiwi / US dollar", "fx"), Market("USD/SGD", "US dollar / Singapore", "fx", "SGD"),
    Market("USD/HKD", "US dollar / Hong Kong", "fx", "HKD"), Market("USD/INR", "US dollar / Rupee", "fx", "INR"),
    Market("USD/KRW", "US dollar / Won", "fx", "KRW"), Market("USD/MXN", "US dollar / Peso", "fx", "MXN"),
    Market("USD/BRL", "US dollar / Real", "fx", "BRL"), Market("USD/ZAR", "US dollar / Rand", "fx", "ZAR"),
    Market("EUR/JPY", "Euro / Yen", "fx", "JPY"), Market("GBP/JPY", "Pound / Yen", "fx", "JPY"),
    Market("AUD/JPY", "Aussie / Yen", "fx", "JPY"), Market("EUR/CHF", "Euro / Franc", "fx", "CHF"),
    Market("EUR/AUD", "Euro / Aussie", "fx", "AUD"), Market("GBP/AUD", "Pound / Aussie", "fx", "AUD"),
    Market("AUD/NZD", "Aussie / Kiwi", "fx", "NZD"),
    Market("XAU/USD", "Gold (troy oz)", "commodity"), Market("XAG/USD", "Silver (troy oz)", "commodity"),
    Market("WTI", "WTI crude (bbl)", "commodity"), Market("BRENT", "Brent crude (bbl)", "commodity"),
    Market("NATGAS", "Henry Hub gas (MMBtu)", "commodity"),
    Market("US3M", "US 3-month bill yield", "rate", "%"), Market("US2Y", "US 2-year yield", "rate", "%"),
    Market("US5Y", "US 5-year yield", "rate", "%"), Market("US10Y", "US 10-year yield", "rate", "%"),
    Market("US30Y", "US 30-year yield", "rate", "%"), Market("FEDFUNDS", "Fed funds (effective)", "rate", "%"),
]
