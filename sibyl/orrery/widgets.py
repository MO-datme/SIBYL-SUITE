"""Qt drawing for the Gilded Orrery: bundled fonts, the sprites and the orrery itself."""
from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import QApplication, QSizePolicy, QWidget

from sibyl.core.paths import data_file
from sibyl.orrery import core

P = core.PALETTE
SKY, GOLD, VERMILION, PARCHMENT = QColor(P["sky"]), QColor(P["gold"]), QColor(P["vermilion"]), QColor(P["parchment"])


def rgba(hex_: str, a: float) -> QColor:
    c = QColor(hex_)
    c.setAlphaF(a)
    return c


# ---------------------------------------------------------------- fonts
_FONTS: dict[str, str] = {}
# Static instances cut from the Google Fonts variable files (Cinzel 400/700, Cormorant Garamond 500/700/500 italic,
# renamed "Sibyl Cormorant" so it never clashes with a system copy). All OFL 1.1; licences sit beside them.
_FONT_FILES = {
    "display": ["Cinzel-Regular.ttf", "Cinzel-Bold.ttf"],
    "lore": ["CormorantGaramond-Medium.ttf", "CormorantGaramond-Bold.ttf", "CormorantGaramond-MediumItalic.ttf"],
    "latin": ["UnifrakturMaguntia-Book.ttf"],
    "symbols": ["NotoSansSymbols-Regular.ttf", "NotoSansSymbols2-Regular.ttf"],
}
_FALLBACK = {"display": "serif", "lore": "serif", "latin": "serif", "symbols": ""}


def families() -> dict[str, str]:
    """Load the bundled OFL fonts once. Returns role -> family name (display, lore, latin, symbols, symbols2)."""
    if _FONTS:
        return _FONTS
    for role, files in _FONT_FILES.items():
        for i, f in enumerate(files):
            fid = QFontDatabase.addApplicationFont(str(data_file(f"fonts/{f}")))
            fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
            if role == "symbols" and i:
                _FONTS["symbols2"] = fams[0] if fams else ""
            elif i == 0 or role not in _FONTS:  # later files add weights and styles to the same family
                _FONTS[role] = fams[0] if fams else _FALLBACK[role]
    return _FONTS


def font(role: str, px: float, weight: int = 400, italic: bool = False, spacing_em: float = 0.0) -> QFont:
    fam = families()
    f = QFont(fam.get(role, ""))
    if role == "symbols":
        f.setFamilies([fam["symbols"], fam.get("symbols2", ""), QApplication.font().family()])
    f.setPixelSize(max(6, round(px)))
    f.setWeight(QFont.Weight(weight))
    f.setItalic(italic)
    if spacing_em:
        f.setLetterSpacing(QFont.PercentageSpacing, 100 + spacing_em * 100)
    return f


# ---------------------------------------------------------------- sprites
_SRC: dict[tuple[int, str], QPixmap] = {}
_SCALED: dict[tuple[str, int], QPixmap] = {}


def sprite(name: str, device_px: int) -> QPixmap:
    """The sprite at device_px, from the smallest bundled set (128, 256, 512) that is at least that big."""
    device_px = max(4, int(device_px))
    key = (name, device_px)
    if key not in _SCALED:
        size = next((s for s in (128, 256, 512) if s >= device_px), 512)
        src = _SRC.get((size, name))
        if src is None:
            src = _SRC[(size, name)] = QPixmap(str(data_file(f"orrery/{size}/{name}")))
        if len(_SCALED) > 400:
            _SCALED.clear()
        _SCALED[key] = src.scaled(device_px, device_px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return _SCALED[key]


def draw_sprite(p: QPainter, name: str, centre: QPointF, size: float, dpr: float) -> None:
    pm = sprite(name, round(size * dpr))
    p.drawPixmap(QRectF(centre.x() - size / 2, centre.y() - size / 2, size, size), pm, QRectF(pm.rect()))


def draw_shadow(p: QPainter, centre: QPointF, size: float, angle_deg: float, inset: float) -> None:
    """The night side: CSS linear-gradient(angle, transparent 40%, rgba(5,8,20,.82) 74%) in an inset circle."""
    r = size * (0.5 - inset)
    if r <= 0:
        return
    a = math.radians(angle_deg)
    d = QPointF(math.sin(a), -math.cos(a))  # CSS: 0deg points up, clockwise
    half = r * (abs(math.sin(a)) + abs(math.cos(a)))
    g = QLinearGradient(centre - d * half, centre + d * half)
    g.setColorAt(0.40, QColor(5, 8, 20, 0))
    g.setColorAt(0.74, QColor(5, 8, 20, 209))
    g.setColorAt(1.0, QColor(5, 8, 20, 209))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawEllipse(centre, r, r)


# ---------------------------------------------------------------- the orrery
class OrreryView(QWidget):
    """The orrery: zodiac ring, even orbits, Sun, planets at their true directions, the Moon, shadows and labels.

    compact=True is the Home card version: no labels, lighter rings, the whole widget clickable."""

    selected_changed = Signal(str)
    clicked = Signal()

    def __init__(self, compact: bool = False, parent=None):
        super().__init__(parent)
        self.compact = compact
        self.view = "whole"
        self.selected = "jupiter" if not compact else ""
        self.time_ms = time.time() * 1000
        self.sky = core.compute_sky(self.time_ms)
        self.layout_: core.Layout | None = None
        self._stars: list[tuple[float, float, float, QColor]] = []
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(220 if compact else 320, 220 if compact else 320)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.NoFocus if compact else Qt.StrongFocus)
        self.setAccessibleName("Orrery")
        if compact:
            self.setCursor(Qt.PointingHandCursor)
            self.setToolTip("Open the orrery")
            # Positions change slowly: once a minute is plenty for the Home card.
            self._timer = QTimer(self, interval=60_000, timeout=lambda: self.set_time(time.time() * 1000))

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return w

    def showEvent(self, e):
        if self.compact:
            self.set_time(time.time() * 1000)
            self._timer.start()
        super().showEvent(e)

    def hideEvent(self, e):
        if self.compact:
            self._timer.stop()
        super().hideEvent(e)

    # state -------------------------------------------------------------
    def set_time(self, ms: float) -> None:
        self.time_ms = ms
        self.sky = core.compute_sky(ms)
        self.update()

    def set_view(self, view: str) -> None:
        self.view = view
        if view == "inner" and self.selected in ("jupiter", "saturn", "uranus", "neptune"):
            self.select("sun")
        self.update()

    def select(self, key: str) -> None:
        if key != self.selected:
            self.selected = key
            self.setAccessibleDescription(f"{core.BODIES[key].name} selected")
            self.selected_changed.emit(key)
            self.update()

    def _side(self) -> float:
        return min(self.width(), self.height())

    def _origin(self) -> QPointF:
        s = self._side()
        return QPointF((self.width() - s) / 2, (self.height() - s) / 2)

    # input -------------------------------------------------------------
    def _hit(self, pos: QPointF) -> str | None:
        if not self.layout_:
            return None
        o = self._origin()
        best, best_d = None, 1e9
        for it in reversed(self.layout_.items):  # planets drawn last, so hit them first
            d = math.hypot(pos.x() - o.x() - it.x, pos.y() - o.y() - it.y)
            reach = it.size_px / 2 * (0.42 if it.key == "sun" else 1) + (4 if it.key != "sun" else 0)
            if it.key == "moon":
                reach = max(reach, 9)
            if d <= reach and (it.key != "sun" or best is None) and d < best_d:
                best, best_d = it.key, d
        return best

    def mouseMoveEvent(self, e):
        if not self.compact:
            self.setCursor(Qt.PointingHandCursor if self._hit(e.position()) else Qt.ArrowCursor)
        super().mouseMoveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            if self.compact:
                self.clicked.emit()
            else:
                k = self._hit(e.position())
                if k:
                    self.select(k)
        super().mousePressEvent(e)

    def keyPressEvent(self, e):
        if self.compact or not self.layout_:
            return super().keyPressEvent(e)
        keys = [it.key for it in self.layout_.items]
        if e.key() in (Qt.Key_Right, Qt.Key_Down, Qt.Key_Left, Qt.Key_Up):
            step = 1 if e.key() in (Qt.Key_Right, Qt.Key_Down) else -1
            i = keys.index(self.selected) if self.selected in keys else 0
            self.select(keys[(i + step) % len(keys)])
        else:
            super().keyPressEvent(e)

    # drawing -----------------------------------------------------------
    def _make_stars(self, side: float):
        rnd = random.Random(1781)  # fixed sky, so the stars don't jump between frames
        cols = [rgba(P["parchment"], .55), rgba(P["parchment"], .35), rgba(P["parchmentDim"], .45), rgba(P["gold"], .5)]
        n = int(side * side / 5200)
        self._stars = [(rnd.random(), rnd.random(), rnd.choice((0.5, 0.6, 0.8, 1.0)), rnd.choice(cols))
                       for _ in range(n)]

    def paintEvent(self, _):
        side = self._side()
        if side < 40:
            return
        o = self._origin()
        dpr = self.devicePixelRatioF()
        L = self.layout_ = core.layout_orrery(self.sky, self.view, side)
        u = side / core.LAYOUT["designSize"]
        s = side / core.LAYOUT["referenceContainerPx"]
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        p.translate(o)
        c = QPointF(side / 2, side / 2)
        if self.compact:  # a night-sky medallion on the Home card, whatever the app theme
            p.setPen(Qt.NoPen)
            p.setBrush(SKY)
            p.drawEllipse(c, side / 2, side / 2)
        else:
            p.fillRect(QRectF(-o.x(), -o.y(), self.width(), self.height()), SKY)

        # stars inside the zodiac ring
        if len(self._stars) != int(side * side / 5200):
            self._make_stars(side)
        p.setPen(Qt.NoPen)
        rr = core.LAYOUT["zodiacOuterRingRadius"] * u
        for x, y, r, col in self._stars:
            pt = QPointF(x * side, y * side)
            if math.hypot(pt.x() - c.x(), pt.y() - c.y()) < rr - 4:
                p.setBrush(col)
                p.drawEllipse(pt, r, r)

        # zodiac rings and glyphs
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rgba(P["gold"], .55), 1))
        p.drawEllipse(c, rr, rr)
        ri = core.LAYOUT["zodiacInnerRingRadius"] * u
        p.setPen(QPen(rgba(P["gold"], .35), 1))
        p.drawEllipse(c, ri, ri)
        p.setFont(font("symbols", max(8.0, 19 * s)))
        p.setPen(GOLD)
        g = 40 * s
        for glyph, _name, x, y in L.zodiac:
            p.drawText(QRectF(x - g / 2, y - g / 2, g, g), Qt.AlignCenter, glyph)

        # dashed orbits
        for key, r in L.orbits:
            pen = QPen(rgba(P["gold"], .9 if key == self.selected else .32), 1)
            pen.setStyle(Qt.CustomDashLine)
            pen.setDashPattern([3, 3])
            p.setPen(pen)
            p.drawEllipse(c, r, r)

        # the Sun's glow
        gr = L.sun_glow_px / 2
        glow = QRadialGradient(c, gr)
        glow.setColorAt(0, QColor(232, 170, 60, 115))
        glow.setColorAt(.64, QColor(232, 170, 60, 31))  # the CSS 45% stop, measured to the corner
        glow.setColorAt(1, QColor(232, 170, 60, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(c, gr, gr)

        # bodies, Sun first
        for it in L.items:
            ctr = QPointF(it.x, it.y)
            draw_sprite(p, it.sprite, ctr, it.size_px, dpr)
            if it.shadow_angle_deg is not None:
                draw_shadow(p, ctr, it.size_px, it.shadow_angle_deg, it.shadow_inset)
            if it.key == self.selected:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(VERMILION, 2))
                sel_r = it.size_px * 0.36 if it.key == "sun" else it.size_px / 2 + 7 * max(.5, s)
                p.drawEllipse(ctr, sel_r, sel_r)

        # labels on dark pills
        if not self.compact:
            lf = font("display", max(9.0, 12 * s), 700, spacing_em=.08)
            fm = QFontMetricsF(lf)
            p.setFont(lf)
            for it in L.items:
                if not it.label:
                    continue
                w, h = fm.horizontalAdvance(it.label) + 16, fm.height() + 4
                r = QRectF(it.x - w / 2, it.y + it.label_below_px - h / 2, w, h)
                p.setBrush(QColor(11, 16, 32, 209))
                p.setPen(QPen(VERMILION if it.key == self.selected else rgba(P["gold"], .4), 1))
                p.drawRoundedRect(r, h / 2, h / 2)
                p.setPen(PARCHMENT)
                p.drawText(r, Qt.AlignCenter, it.label)
        p.end()


class MoonGlyph(QWidget):
    """A small lit-Moon disc drawn from the phase angle (elongation), for the Home card's caption."""

    def __init__(self, size: int = 26):
        super().__init__()
        self.setFixedSize(size, size)
        self.elongation = 90.0

    def set_elongation(self, e: float):
        self.elongation = e
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.width() / 2 - 1
        c = QPointF(self.width() / 2, self.height() / 2)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(30, 36, 54))
        p.drawEllipse(c, r, r)
        e = self.elongation % 360
        waxing = e < 180
        k = math.cos(math.radians(e))  # 1 new, -1 full
        lit = QPainterPath()
        lit.moveTo(c.x(), c.y() - r)
        lit.arcTo(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r), 90, -180 if waxing else 180)
        lit.arcTo(QRectF(c.x() - abs(k) * r, c.y() - r, 2 * abs(k) * r, 2 * r), 270,
                  (180 if k > 0 else -180) * (1 if waxing else -1))
        p.setBrush(QColor("#ECE7D8"))
        p.drawPath(lit)
        p.end()
