"""Painted widgets for Home: tarot cards, rune stones and sparklines."""
from __future__ import annotations


from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QSizePolicy, QWidget

from sibyl.core import theme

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
