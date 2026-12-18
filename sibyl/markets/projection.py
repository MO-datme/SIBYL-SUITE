"""A speculative projection of future prices from the recent trend and volatility. Pure logic, no Qt.

Method (kept simple so it can be explained in one sentence on the chart):

* Take the log returns of the last ``lookback`` bars.
* Trend: the slope of a straight line fitted to log price over that window (less sensitive to the two end points
  than the plain mean return). It is then shrunk toward zero by how uncertain it is
  by a reliability weight ``w = t^2 / (1 + t^2)``, where ``t = slope / se`` and ``se = sigma / sqrt(n)``
  (a trend as big as its own standard error keeps half its size, a clear trend nearly all of it, pure noise almost
  none), and capped at +50% / -33% a year, so a short noisy run-up is not extrapolated as if it were certain.
* Volatility: half the sample variance of the returns plus half an EWMA variance (lambda 0.94), so recent calm or
  turbulence counts more without ignoring the rest of the window.
* Prices are treated as lognormal: after ``t`` bars the median is ``P0 * exp(mu * t)`` and a central band of
  probability ``p`` is ``P0 * exp(mu * t +/- z_p * sigma * sqrt(t))``. Bands therefore widen with the square root of
  time.

This describes what the recent past would imply if it simply continued. It is not a forecast or advice. The real
series is never changed.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

MIN_BARS = 30
EWMA_LAMBDA = 0.94
MAX_ANNUAL_DRIFT = math.log(1.5)          # cap the trend at +50% / -33% a year
BANDS = ((0.5, 0.6744897501960817), (0.8, 1.2815515655446004))   # (central probability, z)
WEEKDAY_KINDS = ("stock", "etf", "index", "fx")


@dataclass
class Band:
    prob: float                  # central probability, e.g. 0.8
    lower: list[float] = field(default_factory=list)
    upper: list[float] = field(default_factory=list)


@dataclass
class Projection:
    times: list[str]             # one per future bar, same format as the series' timestamps
    median: list[float]
    bands: list[Band]            # narrowest first
    start_price: float
    drift_pct_year: float        # median growth a year, in percent (after shrinkage and cap)
    raw_drift_pct_year: float    # the fitted trend before shrinkage, in percent a year
    vol_pct_year: float          # volatility a year, in percent
    lookback: int                # bars the estimate is based on
    periods_per_year: float

    @property
    def horizon(self) -> int:
        return len(self.median)

    def band(self, prob: float) -> Band | None:
        return next((b for b in self.bands if abs(b.prob - prob) < 1e-9), None)

    def caption(self) -> str:
        damped = (f" (fitted {self.raw_drift_pct_year:+.0f}%/yr, damped for noise)"
                  if abs(self.raw_drift_pct_year - self.drift_pct_year) >= 1 else "")
        return (f"Projection: trend {self.drift_pct_year:+.1f}%/yr{damped}, volatility {self.vol_pct_year:.0f}%/yr, "
                f"based on the last {self.lookback} bars. Not a forecast or advice.")


def periods_per_year(interval: str, kind: str = "stock") -> float:
    crypto = kind == "crypto"
    return {"1h": 365 * 24 if crypto else 252 * 7, "1d": 365 if crypto else 252, "1w": 52,
            "1mo": 12}.get(interval, 365 if crypto else 252)


def _parse(t: str) -> datetime:
    if "T" in t:
        return datetime.fromisoformat(t[:16])
    return datetime.combine(date.fromisoformat(t[:10]), datetime.min.time())


def _infer_interval(times: list[str]) -> str:
    if len(times) < 2:
        return "1d"
    if any("T" in t for t in times[-3:]):
        return "1h"
    gaps = sorted((_parse(b) - _parse(a)).days for a, b in zip(times[-12:], times[-11:]))
    g = gaps[len(gaps) // 2]
    return "1mo" if g >= 25 else "1w" if g >= 6 else "1d"


def _add_month(d: date, k: int) -> date:
    m = d.month - 1 + k
    y, m = d.year + m // 12, m % 12 + 1
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return date(y, m, min(d.day, (nxt - timedelta(days=1)).day))


def future_times(last: str, n: int, interval: str | None = None, kind: str = "stock") -> list[str]:
    """``n`` timestamps after ``last``, stepping like the series: trading weekdays for non-crypto daily bars."""
    interval = interval or ("1h" if "T" in last else "1d")
    skip_weekends = kind in WEEKDAY_KINDS
    cur = _parse(last)
    out: list[str] = []
    if interval == "1mo":
        return [_add_month(cur.date(), k).isoformat() for k in range(1, n + 1)]
    step = {"1h": timedelta(hours=1), "1w": timedelta(days=7)}.get(interval, timedelta(days=1))
    while len(out) < n:
        cur += step
        if skip_weekends and interval in ("1d", "1h") and cur.weekday() >= 5:
            continue
        out.append(cur.strftime("%Y-%m-%dT%H:%M") if interval == "1h" else cur.date().isoformat())
    return out


def estimate(closes: list[float], lookback: int, ppy: float) -> tuple[float, float, float, int] | None:
    """(shrunk drift per bar, raw drift per bar, volatility per bar, bars used) from the last ``lookback`` closes."""
    xs = [c for c in closes if c and c > 0]
    window = xs[-(max(MIN_BARS, lookback) + 1):]
    if len(window) < MIN_BARS:
        return None
    logs = [math.log(c) for c in window]
    rets = [b - a for a, b in zip(logs, logs[1:])]
    n = len(rets)
    mean_r = sum(rets) / n
    var = sum((r - mean_r) ** 2 for r in rets) / max(1, n - 1)
    ew = var
    for r in rets:
        ew = EWMA_LAMBDA * ew + (1 - EWMA_LAMBDA) * (r - mean_r) ** 2
    sigma = math.sqrt(max(0.0, 0.5 * var + 0.5 * ew))
    # least-squares slope of log price against bar index
    m = len(logs)
    tx = (m - 1) / 2
    ty = sum(logs) / m
    sxx = sum((i - tx) ** 2 for i in range(m))
    slope = sum((i - tx) * (y - ty) for i, y in enumerate(logs)) / sxx if sxx else 0.0
    se = sigma / math.sqrt(n)
    tt = (slope / se) ** 2 if se > 0 else (1e12 if slope else 0.0)
    w = tt / (1.0 + tt)
    cap = MAX_ANNUAL_DRIFT / ppy
    mu = max(-cap, min(cap, slope * w))
    return mu, slope, sigma, n


def project(closes: list[float], times: list[str], horizon: int, interval: str | None = None,
            kind: str = "stock", lookback: int = 90) -> Projection | None:
    """Median path and central bands for ``horizon`` bars after the last close, or None with too little history."""
    if horizon < 1 or len(closes) < MIN_BARS or len(times) != len(closes):
        return None
    interval = interval or _infer_interval(times)
    ppy = periods_per_year(interval, kind)
    est = estimate(closes, lookback, ppy)
    if est is None:
        return None
    mu, raw, sigma, used = est
    p0 = closes[-1]
    median = [p0 * math.exp(mu * t) for t in range(1, horizon + 1)]
    bands = []
    for prob, z in BANDS:
        b = Band(prob)
        for t in range(1, horizon + 1):
            spread = z * sigma * math.sqrt(t)
            b.lower.append(p0 * math.exp(mu * t - spread))
            b.upper.append(p0 * math.exp(mu * t + spread))
        bands.append(b)
    return Projection(future_times(times[-1], horizon, interval, kind), median, bands, p0,
                      (math.exp(mu * ppy) - 1) * 100, (math.exp(raw * ppy) - 1) * 100,
                      sigma * math.sqrt(ppy) * 100, used, ppy)


def horizon_for(visible: int) -> int:
    """How many bars to project for a chart showing ``visible`` bars: about a fifth of the view, at least 5."""
    return max(5, round(visible * 0.22))


def lookback_for(visible: int, available: int) -> int:
    """Estimate from the visible range, but never fewer than 60 or more than 250 bars when they exist."""
    return max(MIN_BARS, min(available - 1, max(60, min(250, visible))))
