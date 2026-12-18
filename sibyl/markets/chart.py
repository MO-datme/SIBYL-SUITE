"""A price chart drawn with QPainter: line or candles, volume, overlays, crosshair, zoom and pan."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from sibyl.core import theme
from sibyl.markets import projection, signals
from sibyl.markets.data import Series


def nice_ticks(lo: float, hi: float, n: int = 5) -> list[float]:
    if hi <= lo:
        return [lo]
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = min((s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= raw), default=raw)
    start = math.ceil(lo / step) * step
    out = []
    v = start
    while v <= hi + 1e-12:
        out.append(v)
        v += step
    return out


def fmt_price(v: float) -> str:
    if v >= 1000:
        return f"{v:,.0f}"
    if v >= 10:
        return f"{v:,.2f}"
    if v >= 1:
        return f"{v:.3f}"
    return f"{v:.5g}"


class PriceChart(QWidget):
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.series: Series | None = None
        self.title = ""
        self.subtitle = ""
        self.style = "line"
        self.overlays = {"sma20": True, "sma50": False, "bollinger": False, "volume": True, "projection": False}
        self.kind = "stock"       # market kind, for the projection's calendar (weekends) and periods a year
        self._proj_key = None
        self._proj: projection.Projection | None = None
        self.visible = 0          # bars visible (0 = all)
        self.offset = 0           # bars hidden on the right (pan)
        self.hover: QPointF | None = None
        self.badge = ""
        self.selected = False
        self.setMouseTracking(True)
        self.setMinimumSize(260, 180)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._drag_x = None

    def set_series(self, s: Series | None, title: str, subtitle: str = "", badge: str = ""):
        self.series, self.title, self.subtitle, self.badge = s, title, subtitle, badge
        self.offset = 0
        self.update()

    def set_range(self, bars: int):
        self.visible = bars
        self.offset = 0
        self.update()

    def _window(self):
        bars = self.series.bars if self.series else []
        if not bars:
            return [], 0
        n = len(bars)
        vis = n if not self.visible else min(self.visible, n)
        end = max(vis, n - self.offset)
        start = max(0, end - vis)
        return bars[start:end], start

    def projection(self, bars, start) -> projection.Projection | None:
        """The speculative projection for the current view, or None (off, panned back, or too little history)."""
        s = self.series
        if not (self.overlays.get("projection") and s and s.bars) or start + len(bars) != len(s.bars):
            return None
        key = (id(s), len(s.bars), s.bars[-1].t, s.bars[-1].close, len(bars), s.interval, self.kind)
        if key != self._proj_key:
            closes = [b.close for b in s.bars]
            self._proj = projection.project(closes, [b.t for b in s.bars], projection.horizon_for(len(bars)),
                                            s.interval, self.kind, projection.lookback_for(len(bars), len(closes)))
            self._proj_key = key
        return self._proj

    # interaction
    def mouseMoveEvent(self, e):
        if self._drag_x is not None and self.series:
            bars, _ = self._window()
            plot_w = max(1, self.width() - 80)
            per = plot_w / max(1, len(bars))
            moved = int((e.position().x() - self._drag_x) / per)
            if moved:
                self.offset = max(0, min(len(self.series.bars) - len(bars), self.offset + moved))
                self._drag_x = e.position().x()
        self.hover = e.position()
        self.update()

    def mousePressEvent(self, e):
        self._drag_x = e.position().x()
        self.clicked.emit()

    def mouseReleaseEvent(self, e):
        self._drag_x = None

    def leaveEvent(self, e):
        self.hover = None
        self.update()

    def wheelEvent(self, e):
        if not self.series or not self.series.bars:
            return
        n = len(self.series.bars)
        cur = self.visible or n
        factor = 0.85 if e.angleDelta().y() > 0 else 1.18
        self.visible = max(10, min(n, int(cur * factor)))
        self.update()

    def mouseDoubleClickEvent(self, e):
        self.offset = 0
        self.update()

    # drawing
    def paintEvent(self, _):
        t = theme.tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(t.accent if self.selected else t.border), 1.2 if self.selected else 1))
        p.setBrush(QColor(t.surface))
        p.drawRoundedRect(r, 12, 12)
        f = QFont(self.font())
        f.setPointSizeF(10.5)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(t.text))
        p.drawText(QRectF(14, 8, r.width() - 28, 20), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        small = QFont(self.font())
        small.setPointSizeF(8.5)
        p.setFont(small)
        p.setPen(QColor(t.faint))
        p.drawText(QRectF(14, 27, r.width() - 28, 16), Qt.AlignLeft | Qt.AlignVCenter, self.subtitle)
        bars, start = self._window()
        if self.badge:
            tone = t.bad if not bars else t.warn
            fm = p.fontMetrics()
            bw = fm.horizontalAdvance(self.badge) + 16
            br = QRectF(r.right() - bw - 12, 10, bw, 20)
            c = QColor(tone)
            c.setAlpha(40)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(br, 10, 10)
            p.setPen(QColor(tone))
            p.drawText(br, Qt.AlignCenter, self.badge)
        if len(bars) < 2:
            p.setPen(QColor(t.muted))
            msg = "Loading…" if self.series is None else (self.series.headline or "No data") + \
                ("\nOpen Source details to see what each source said." if self.series and self.series.attempts else "")
            p.drawText(r.adjusted(10, 40, -10, -10), Qt.AlignCenter, msg)
            p.end()
            return

        proj = self.projection(bars, start)
        top = 50
        if proj:
            fm = p.fontMetrics()
            full = proj.caption()
            short = (f"Projection: trend {proj.drift_pct_year:+.1f}%/yr · vol {proj.vol_pct_year:.0f}%/yr · "
                     f"last {proj.lookback} bars · not a forecast")
            avail = r.width() - 28
            cap = full if fm.horizontalAdvance(full) <= avail else fm.elidedText(short, Qt.ElideRight, int(avail))
            p.setPen(QColor(t.muted))
            p.drawText(QRectF(14, 43, avail, 16), Qt.AlignLeft | Qt.AlignVCenter, cap)
            top = 64
        show_vol = self.overlays.get("volume") and any(b.volume for b in bars)
        plot = QRectF(14, top, r.width() - 84, r.height() - top - 30)
        vol_h = plot.height() * 0.16 if show_vol else 0
        head = 18 if proj else 0     # room for the "Projection (speculative)" label above the bands
        price_rect = QRectF(plot.left(), plot.top() + head, plot.width(),
                            plot.height() - head - vol_h - (6 if vol_h else 0))
        closes = [b.close for b in self.series.bars]
        candles = self.style == "candles" and self.series.candles
        lows = [b.low if candles and b.low else b.close for b in bars]
        highs = [b.high if candles and b.high else b.close for b in bars]
        lo, hi = min(lows), max(highs)
        if proj:
            # include the widest band, but never let it squash the real prices into a sliver
            wide = proj.bands[-1]
            span = (hi - lo) or hi * 0.02
            lo = max(min(lo, min(wide.lower)), lo - span * 0.75)
            hi = min(max(hi, max(wide.upper)), hi + span * 0.75)
        pad = (hi - lo) * 0.06 or hi * 0.01
        lo, hi = lo - pad, hi + pad
        n = len(bars)
        h = proj.horizon if proj else 0
        step = price_rect.width() / (n + h)
        X = lambda i: price_rect.left() + (i + 0.5) * step
        Y = lambda v: price_rect.bottom() - (v - lo) / (hi - lo) * price_rect.height()

        # grid + y labels
        p.setFont(small)
        y_last = Y(bars[-1].close)
        for v in nice_ticks(lo, hi):
            y = Y(v)
            p.setPen(QPen(QColor(t.border), 1, Qt.DotLine))
            p.drawLine(QPointF(price_rect.left(), y), QPointF(price_rect.right(), y))
            if abs(y - y_last) < 14:
                continue    # the last-price tag sits here
            p.setPen(QColor(t.faint))
            p.drawText(QRectF(price_rect.right() + 6, y - 8, 64, 16), Qt.AlignLeft | Qt.AlignVCenter, fmt_price(v))
        # x labels
        times = [b.t for b in bars] + (proj.times if proj else [])
        labels = max(2, int(price_rect.width() / 110))
        # keep the first label clear of the chart's left edge, then space the rest evenly to the last bar
        first = min(len(times) - 1, max(0, math.ceil((plot.left() + 46 - price_rect.left()) / step - 0.5)))
        p.setPen(QColor(t.faint))
        for k in range(labels):
            i = round(first + k * (len(times) - 1 - first) / (labels - 1))
            txt = times[i][:10] if "T" not in times[i] else times[i][5:16].replace("T", " ")
            p.drawText(QRectF(X(i) - 50, plot.bottom() + 6, 100, 16), Qt.AlignCenter, txt)

        up_c, dn_c = QColor(t.good), QColor(t.bad)
        if candles:
            w = max(1.0, step * 0.65)
            for i, b in enumerate(bars):
                if not (b.open and b.high and b.low):
                    continue
                col = up_c if b.close >= b.open else dn_c
                p.setPen(QPen(col, 1))
                p.drawLine(QPointF(X(i), Y(b.high)), QPointF(X(i), Y(b.low)))
                top, bot = Y(max(b.open, b.close)), Y(min(b.open, b.close))
                p.fillRect(QRectF(X(i) - w / 2, top, w, max(1.0, bot - top)), col)
        else:
            path = QPainterPath()
            for i, b in enumerate(bars):
                pt = QPointF(X(i), Y(b.close))
                path.moveTo(pt) if i == 0 else path.lineTo(pt)
            rising = bars[-1].close >= bars[0].close
            col = QColor(t.accent)
            area = QPainterPath(path)
            area.lineTo(X(n - 1), price_rect.bottom())
            area.lineTo(X(0), price_rect.bottom())
            area.closeSubpath()
            g = QLinearGradient(0, price_rect.top(), 0, price_rect.bottom())
            c1 = QColor(col)
            c1.setAlpha(70)
            c2 = QColor(col)
            c2.setAlpha(0)
            g.setColorAt(0, c1)
            g.setColorAt(1, c2)
            p.fillPath(area, g)
            p.setPen(QPen(col, 1.8))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            _ = rising

        if proj:
            self._draw_projection(p, t, proj, price_rect, plot, X, Y, n, step, bars[-1].close)

        # overlays use all closes so averages at the left edge are real
        def overlay(values, colour, dash=False):
            path, started = QPainterPath(), False
            for i in range(n):
                v = values[start + i]
                if v is None:
                    started = False
                    continue
                pt = QPointF(X(i), Y(v))
                if not started:
                    path.moveTo(pt)
                    started = True
                else:
                    path.lineTo(pt)
            pen = QPen(QColor(colour), 1.3)
            if dash:
                pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)

        if self.overlays.get("sma20"):
            overlay(signals.sma(closes, 20), "#E9A23B")
        if self.overlays.get("sma50"):
            overlay(signals.sma(closes, 50), "#4C9AF0")
        if self.overlays.get("bollinger"):
            up, _mid, dn = signals.bollinger(closes)
            overlay(up, t.muted, True)
            overlay(dn, t.muted, True)

        if vol_h:
            vr = QRectF(plot.left(), plot.bottom() - vol_h, plot.width(), vol_h)
            vmax = max((b.volume or 0) for b in bars) or 1
            for i, b in enumerate(bars):
                if b.volume:
                    h = b.volume / vmax * vr.height()
                    c = QColor(up_c if (i == 0 or b.close >= bars[i - 1].close) else dn_c)
                    c.setAlpha(90)
                    p.fillRect(QRectF(X(i) - max(0.5, step * 0.35), vr.bottom() - h, max(1.0, step * 0.7), h), c)

        # crosshair
        if self.hover and plot.contains(self.hover):
            i = max(0, min(n + h - 1, int((self.hover.x() - price_rect.left()) / step)))
        else:
            i = None
        if i is not None and i >= n:
            k = i - n
            x, y = X(i), Y(proj.median[k])
            p.setPen(QPen(QColor(t.faint), 1, Qt.DashLine))
            p.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
            p.drawLine(QPointF(plot.left(), y), QPointF(price_rect.right(), y))
            p.setPen(QPen(QColor(t.accent), 1.4))
            p.setBrush(QColor(t.surface))
            p.drawEllipse(QPointF(x, y), 3.5, 3.5)
            lines = [f"{proj.times[k].replace('T', ' ')} · projection", f"Median {fmt_price(proj.median[k])}"]
            for band in proj.bands:
                lines.append(f"{band.prob * 100:.0f}% range {fmt_price(band.lower[k])} – {fmt_price(band.upper[k])}")
            lines.append(f"{(proj.median[k] / proj.start_price - 1) * 100:+.2f}% vs last close")
            lines.append("Speculative, not a price")
            self._tooltip(p, t, lines, x, price_rect.top() + 6, r, first_muted=True)
            i = None
        if i is not None:
            b = bars[i]
            x = X(i)
            p.setPen(QPen(QColor(t.faint), 1, Qt.DashLine))
            p.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
            y = Y(b.close)
            p.drawLine(QPointF(plot.left(), y), QPointF(price_rect.right(), y))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t.accent))
            p.drawEllipse(QPointF(x, y), 3.5, 3.5)
            prev = self.series.bars[start + i - 1].close if start + i > 0 else None
            lines = [b.t.replace("T", " ")]
            if b.open and b.high and b.low:
                lines += [f"O {fmt_price(b.open)}  H {fmt_price(b.high)}", f"L {fmt_price(b.low)}  C {fmt_price(b.close)}"]
            else:
                lines.append(f"Close {fmt_price(b.close)}")
            if prev:
                lines.append(f"Change {(b.close / prev - 1) * 100:+.2f}%")
            if b.volume:
                lines.append(f"Volume {b.volume:,.0f}")
            self._tooltip(p, t, lines, x, price_rect.top() + 6, r)
        # last price tag
        last = bars[-1].close
        y = Y(last)
        tag = QRectF(price_rect.right() + 2, y - 9, 70, 18)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t.accent))
        p.drawRoundedRect(tag, 4, 4)
        p.setPen(QColor(t.on_accent))
        p.drawText(tag, Qt.AlignCenter, fmt_price(last))
        p.end()

    @staticmethod
    def _tooltip(p, t, lines, x, top, r, first_muted=False):
        fm = p.fontMetrics()
        bw = max(fm.horizontalAdvance(l) for l in lines) + 18
        bh = len(lines) * (fm.height() + 1) + 12
        bx = x + 12 if x + 12 + bw < r.right() - 8 else x - 12 - bw
        box = QRectF(bx, top, bw, bh)
        p.setBrush(QColor(t.surface2))
        p.setPen(QPen(QColor(t.accent if first_muted else t.border), 1))
        p.drawRoundedRect(box, 8, 8)
        for k, l in enumerate(lines):
            muted = first_muted and (k == len(lines) - 1)
            p.setPen(QColor(t.muted if muted else t.text))
            p.drawText(QPointF(box.left() + 9, box.top() + 6 + fm.ascent() + k * (fm.height() + 1)), l)

    def _draw_projection(self, p, t, proj, price_rect, plot, X, Y, n, step, last):
        """Shaded bands, dashed median, a divider at the last real bar and a label. Never touches the real bars."""
        acc = QColor(t.accent)
        x0 = X(n - 1)
        p.save()
        p.setClipRect(price_rect)
        # faint tint over the future part so it reads as a separate zone
        tint = QColor(t.text)
        tint.setAlpha(8 if t.mode == "dark" else 10)
        p.fillRect(QRectF(x0, plot.top(), price_rect.right() - x0, plot.height()), tint)
        xs = [x0] + [X(n + k) for k in range(proj.horizon)]
        for band, alpha in zip(reversed(proj.bands), (34, 62)):      # widest first, lighter
            path = QPainterPath(QPointF(x0, Y(last)))
            for x, v in zip(xs[1:], band.upper):
                path.lineTo(QPointF(x, Y(v)))
            for x, v in zip(reversed(xs[1:]), reversed(band.lower)):
                path.lineTo(QPointF(x, Y(v)))
            path.closeSubpath()
            c = QColor(acc)
            c.setAlpha(alpha)
            p.fillPath(path, c)
            edge = QColor(acc)
            edge.setAlpha(alpha + 30)
            p.setPen(QPen(edge, 0.8))
            p.setBrush(Qt.NoBrush)
            outline = QPainterPath(QPointF(x0, Y(last)))
            for x, v in zip(xs[1:], band.upper):
                outline.lineTo(QPointF(x, Y(v)))
            outline.moveTo(QPointF(x0, Y(last)))
            for x, v in zip(xs[1:], band.lower):
                outline.lineTo(QPointF(x, Y(v)))
            p.drawPath(outline)
        med = QPainterPath(QPointF(x0, Y(last)))
        for x, v in zip(xs[1:], proj.median):
            med.lineTo(QPointF(x, Y(v)))
        pen = QPen(acc, 1.7)
        pen.setStyle(Qt.CustomDashLine)
        pen.setDashPattern([4, 3])
        p.setPen(pen)
        p.drawPath(med)
        p.restore()
        # divider at "now"
        div = QColor(t.muted)
        div.setAlpha(110)
        p.setPen(QPen(div, 1, Qt.DotLine))
        p.drawLine(QPointF(x0, plot.top()), QPointF(x0, plot.bottom()))
        # label at the top of the projected zone
        fm = p.fontMetrics()
        zone = price_rect.right() - x0 - 8
        label = next((s for s in ("Projection (speculative)", "Projection", "Proj.")
                      if fm.horizontalAdvance(s) <= zone), "")
        if label:
            p.setPen(QColor(t.muted))
            p.drawText(QRectF(x0 + 6, plot.top(), zone, 16), Qt.AlignLeft | Qt.AlignVCenter, label)
