"""Painted widgets for Home: the orrery, tarot cards, rune stones and sparklines."""
from __future__ import annotations

import math
from datetime import datetime, timezone

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QSizePolicy, QWidget

from sibyl.core import theme

# Mean orbital elements (J2000): period in days, mean longitude at epoch in degrees, display colour
PLANETS = [("Mercury", 87.969, 252.25, "#B8B2A7"), ("Venus", 224.701, 181.98, "#E8C27A"),
           ("Earth", 365.256, 100.46, "#5FA8F5"), ("Mars", 686.980, 355.45, "#E0704F"),
           ("Jupiter", 4332.59, 34.40, "#D9A86C"), ("Saturn", 10759.22, 49.94, "#E3D09B")]
J2000 = datetime(2000, 1, 1, 12, tzinfo=timezone.utc)
SYNODIC = 29.530588853
NEW_MOON_REF = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)


def moon_phase(now: datetime | None = None) -> tuple[float, str, float]:
    """(age in days, name, illuminated fraction) from the mean synodic month. Good to about a day."""
    now = now or datetime.now(timezone.utc)
    age = ((now - NEW_MOON_REF).total_seconds() / 86400) % SYNODIC
    illum = (1 - math.cos(2 * math.pi * age / SYNODIC)) / 2
    names = ["New moon", "Waxing crescent", "First quarter", "Waxing gibbous", "Full moon", "Waning gibbous",
             "Last quarter", "Waning crescent"]
    return age, names[int((age / SYNODIC) * 8 + 0.5) % 8], illum


def planet_longitudes(now: datetime | None = None) -> list[tuple[str, float, str]]:
    now = now or datetime.now(timezone.utc)
    d = (now - J2000).total_seconds() / 86400
    return [(n, math.radians((l0 + 360 * d / p) % 360), c) for n, p, l0, c in PLANETS]


class Orrery(QWidget):
    """The planets in their present heliocentric longitudes (mean motion), slowly drifting, with the moon's phase."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(260, 240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.offset_days = 0.0
        self.timer = QTimer(self, interval=50, timeout=self._step)

    def showEvent(self, e):
        self.timer.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def _step(self):
        self.offset_days += 0.6
        self.update()

    def paintEvent(self, _):
        t = theme.tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        c = QPointF(w / 2, h / 2)
        R = min(w, h) / 2 - 12
        now = datetime.now(timezone.utc)
        from datetime import timedelta
        when = now + timedelta(days=self.offset_days % 4000)
        for i, (name, ang, col) in enumerate(planet_longitudes(when)):
            r = R * (0.22 + 0.78 * (i + 1) / len(PLANETS))
            p.setPen(QPen(QColor(t.border), 1))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c, r, r)
            pos = QPointF(c.x() + r * math.cos(ang), c.y() - r * math.sin(ang))
            size = 3.5 + (3 if name in ("Jupiter", "Saturn") else 0) + (1 if name == "Earth" else 0)
            glow = QRadialGradient(pos, size * 3)
            gc = QColor(col)
            gc.setAlpha(90)
            glow.setColorAt(0, gc)
            glow.setColorAt(1, QColor(0, 0, 0, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(glow)
            p.drawEllipse(pos, size * 3, size * 3)
            p.setBrush(QColor(col))
            p.drawEllipse(pos, size, size)
            if name == "Saturn":
                p.setPen(QPen(QColor(col), 1.2))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(pos, size * 2, size * 0.7)
        sun = QRadialGradient(c, R * 0.16)
        sun.setColorAt(0, QColor("#FFF3C4"))
        sun.setColorAt(0.4, QColor("#F5B841"))
        sun.setColorAt(1, QColor(245, 184, 65, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(sun)
        p.drawEllipse(c, R * 0.16, R * 0.16)
        # moon phase glyph, bottom-left
        age, name, illum = moon_phase(now)
        mc, mr = QPointF(26, h - 26), 14
        p.setBrush(QColor(t.surface2))
        p.drawEllipse(mc, mr, mr)
        lit = QPainterPath()
        waxing = age < SYNODIC / 2
        k = 1 - 2 * illum
        lit.moveTo(mc.x(), mc.y() - mr)
        lit.arcTo(QRectF(mc.x() - mr, mc.y() - mr, 2 * mr, 2 * mr), 90, -180 if waxing else 180)
        lit.arcTo(QRectF(mc.x() - abs(k) * mr, mc.y() - mr, 2 * abs(k) * mr, 2 * mr), 270,
                  (-180 if k < 0 else 180) * (1 if waxing else -1))
        p.setBrush(QColor("#ECE7D8"))
        p.drawPath(lit)
        p.setPen(QColor(t.muted))
        p.drawText(QRectF(48, h - 36, w - 56, 20), Qt.AlignLeft | Qt.AlignVCenter, f"{name} · {illum * 100:.0f}% lit")
        p.end()


SUIT_GLYPH = {"Major": "✶", "Wands": "⟊", "Cups": "◡", "Swords": "†", "Pentacles": "⬠"}
SUIT_COLOUR = {"Major": "#8B7CF6", "Wands": "#E0704F", "Cups": "#4C9AF0", "Swords": "#A1A9BA", "Pentacles": "#E9A23B"}


class TarotCard(QWidget):
    def __init__(self):
        super().__init__()
        self.card: dict | None = None
        self.reversed = False
        self.position = ""
        self.setMinimumSize(120, 200)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_card(self, card, reversed_, position):
        self.card, self.reversed, self.position = card, reversed_, position
        self.update()

    def paintEvent(self, _):
        t = theme.tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height() - 4
        w = min(self.width() - 4, h * 0.6)
        r = QRectF((self.width() - w) / 2, 2, w, h)
        col = QColor(SUIT_COLOUR.get(self.card["suit"], t.accent) if self.card else t.border)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor(t.surface2))
        g.setColorAt(1, QColor(t.bg))
        p.setPen(QPen(col, 1.5))
        p.setBrush(g)
        p.drawRoundedRect(r, 10, 10)
        inner = r.adjusted(7, 7, -7, -7)
        p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), 90), 1))
        p.drawRoundedRect(inner, 6, 6)
        if not self.card:
            p.setPen(QColor(t.faint))
            p.drawText(r, Qt.AlignCenter, "✶")
            p.end()
            return
        p.save()
        if self.reversed:
            p.translate(r.center())
            p.rotate(180)
            p.translate(-r.center())
        f = QFont(self.font())
        f.setPointSizeF(max(8, w * 0.07))
        f.setBold(True)
        p.setFont(f)
        p.setPen(col)
        p.drawText(QRectF(inner.left(), inner.top() + 4, inner.width(), 20), Qt.AlignCenter, self.card["numeral"])
        gf = QFont(self.font())
        gf.setPointSizeF(max(14, w * 0.3))
        p.setFont(gf)
        p.drawText(inner, Qt.AlignCenter, SUIT_GLYPH.get(self.card["suit"], "✶"))
        f.setPointSizeF(max(7, w * 0.062))
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor(t.text))
        p.drawText(QRectF(inner.left() + 2, inner.bottom() - 40, inner.width() - 4, 36), Qt.AlignCenter | Qt.TextWordWrap,
                   self.card["name"])
        p.restore()
        p.end()


class RuneStone(QWidget):
    def __init__(self):
        super().__init__()
        self.rune = None
        self.setMinimumSize(90, 110)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_rune(self, rune):
        self.rune = rune
        self.update()

    def paintEvent(self, _):
        t = theme.tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = min(self.width(), self.height()) - 8
        r = QRectF((self.width() - s * 0.8) / 2, (self.height() - s) / 2, s * 0.8, s)
        g = QRadialGradient(r.center() - QPointF(s * 0.15, s * 0.2), s * 0.8)
        g.setColorAt(0, QColor("#6C6A73") if t.mode == "dark" else QColor("#C9C6CF"))
        g.setColorAt(1, QColor("#2A2930") if t.mode == "dark" else QColor("#8D8A94"))
        path = QPainterPath()
        path.addRoundedRect(r, s * 0.32, s * 0.38)
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawPath(path)
        if self.rune:
            f = QFont("Noto Sans Runic")
            f.setPointSizeF(s * 0.34)
            p.setFont(f)
            p.setPen(QColor("#F2D58A"))
            p.drawText(r, Qt.AlignCenter, self.rune[1])
        p.end()


class Sparkline(QWidget):
    def __init__(self):
        super().__init__()
        self.values: list[float] = []
        self.setMinimumSize(80, 28)

    def set_values(self, v):
        self.values = list(v)
        self.update()

    def paintEvent(self, _):
        if len(self.values) < 2:
            return
        t = theme.tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        lo, hi = min(self.values), max(self.values)
        span = hi - lo or 1
        w, h = self.width() - 2, self.height() - 4
        path = QPainterPath()
        for i, v in enumerate(self.values):
            pt = QPointF(1 + i * w / (len(self.values) - 1), 2 + h - (v - lo) / span * h)
            path.moveTo(pt) if i == 0 else path.lineTo(pt)
        up = self.values[-1] >= self.values[0]
        p.setPen(QPen(QColor(t.good if up else t.bad), 1.6))
        p.drawPath(path)
        p.end()
