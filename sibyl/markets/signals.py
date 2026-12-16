"""Descriptive statistics over the plotted closes. They describe the past; they are not predictions."""
from __future__ import annotations

import math


def _f(v: float) -> str:
    if v >= 1000:
        return f"{v:,.0f}"
    if v >= 10:
        return f"{v:,.2f}"
    if v >= 1:
        return f"{v:.3f}"
    return f"{v:.5g}"


def sma(values: list[float], n: int) -> list[float | None]:
    out: list[float | None] = []
    s = 0.0
    for i, v in enumerate(values):
        s += v
        if i >= n:
            s -= values[i - n]
        out.append(s / n if i >= n - 1 else None)
    return out


def ema(values: list[float], n: int) -> list[float | None]:
    out: list[float | None] = []
    k = 2 / (n + 1)
    e = None
    for i, v in enumerate(values):
        if i == n - 1:
            e = sum(values[:n]) / n
        elif i >= n:
            e = v * k + e * (1 - k)
        out.append(e)
    return out


def rsi(values: list[float], n: int = 14) -> float | None:
    if len(values) <= n:
        return None
    gains = losses = 0.0
    for i in range(1, n + 1):
        d = values[i] - values[i - 1]
        gains += max(d, 0)
        losses += max(-d, 0)
    ag, al = gains / n, losses / n
    for i in range(n + 1, len(values)):
        d = values[i] - values[i - 1]
        ag = (ag * (n - 1) + max(d, 0)) / n
        al = (al * (n - 1) + max(-d, 0)) / n
    if al == 0:
        return 100.0
    return 100 - 100 / (1 + ag / al)


def bollinger(values: list[float], n: int = 20, k: float = 2.0):
    mid = sma(values, n)
    up, lo = [], []
    for i, m in enumerate(mid):
        if m is None:
            up.append(None)
            lo.append(None)
            continue
        window = values[i - n + 1:i + 1]
        sd = math.sqrt(sum((x - m) ** 2 for x in window) / n)
        up.append(m + k * sd)
        lo.append(m - k * sd)
    return up, mid, lo


def summary(dates: list[str], closes: list[float], periods_per_year: float = 252) -> list[tuple[str, str, str]]:
    """(name, value, explanation) rows. Says 'not enough observations' rather than estimating."""
    rows = []
    n = len(closes)
    if n < 2:
        return [("Observations", str(n), "Not enough observations for statistics.")]
    span = f"{dates[0][:10]} to {dates[-1][:10]}"
    chg = closes[-1] / closes[0] - 1
    rows.append(("Change over range", f"{chg * 100:+.2f}%", f"From {_f(closes[0])} to {_f(closes[-1])}, {span}."))
    hi, lo = max(closes), min(closes)
    rows.append(("Range high / low", f"{_f(hi)} / {_f(lo)}",
                 f"Latest is {(closes[-1] / hi - 1) * 100:+.1f}% from the high."))
    peak, mdd = closes[0], 0.0
    for c in closes:
        peak = max(peak, c)
        mdd = min(mdd, c / peak - 1)
    rows.append(("Largest fall", f"{mdd * 100:.1f}%", "Worst peak-to-trough drop of the closes shown."))
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, n)]
    if len(rets) >= 10:
        mu = sum(rets) / len(rets)
        sd = math.sqrt(sum((r - mu) ** 2 for r in rets) / (len(rets) - 1))
        rows.append(("Volatility (annualised)", f"{sd * math.sqrt(periods_per_year) * 100:.1f}%",
                     "Standard deviation of returns, scaled to a year."))
    for k in (20, 50, 200):
        if n >= k:
            m = sum(closes[-k:]) / k
            rows.append((f"SMA {k}", _f(m), f"Latest is {'above' if closes[-1] > m else 'below'} the {k}-bar "
                                                  f"average by {abs(closes[-1] / m - 1) * 100:.1f}%."))
        else:
            rows.append((f"SMA {k}", "—", f"Not enough observations ({n} of {k})."))
    r = rsi(closes)
    rows.append(("RSI 14", f"{r:.0f}" if r is not None else "—",
                 ("Above 70 is often called overbought, below 30 oversold." if r is not None
                  else "Not enough observations.")))
    return rows
