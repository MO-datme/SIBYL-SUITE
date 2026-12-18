"""Widgets for Home: the orrery, tarot cards and rune stones (bundled art, drawn fallback) and sparklines."""
from __future__ import annotations

import math
import time
from datetime import datetime, timezone

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QSizePolicy, QWidget

from sibyl.core import theme
from sibyl.home import content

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


_PIXMAPS: dict[str, QPixmap] = {}


def _art(path) -> QPixmap | None:
    """Load a bundled image once. Returns None when the file is missing, so callers can fall back to drawing."""
    key = str(path)
    if key not in _PIXMAPS:
        _PIXMAPS[key] = QPixmap(key)
    pm = _PIXMAPS[key]
    return None if pm.isNull() else pm


class _ScaledArt:
    """Keeps one smoothly scaled copy of an image for the widget's current size and screen scale."""

    def __init__(self, fill: bool = False):
        self.key = None
        self.pixmap = None
        self.mode = Qt.KeepAspectRatioByExpanding if fill else Qt.KeepAspectRatio

    def get(self, widget: QWidget, path, w: float, h: float) -> QPixmap | None:
        src = _art(path)
        if src is None:
            return None
        dpr = widget.devicePixelRatioF()
        key = (str(path), round(w), round(h), dpr)
        if key != self.key:
            pm = src.scaled(max(1, round(w * dpr)), max(1, round(h * dpr)), self.mode, Qt.SmoothTransformation)
            pm.setDevicePixelRatio(dpr)
            self.key, self.pixmap = key, pm
        return self.pixmap


def _soft_shadow(p: QPainter, r: QRectF, radius: float, offset: QPointF, alpha: int):
    """A few stacked translucent rounded rects: a cheap blur-like shadow."""
    p.save()
    p.setPen(Qt.NoPen)
    for i in range(6, 0, -1):
        grow = i * 1.6
        p.setBrush(QColor(0, 0, 0, max(1, alpha // (i + 2))))
        p.drawRoundedRect(r.translated(offset).adjusted(-grow, -grow, grow, grow), radius + grow, radius + grow)
    p.restore()


def clock() -> float:
    """Seconds on a steady clock. Animations read time through this, so tools/dev can step it frame by frame."""
    return time.monotonic()


def _ease_in_out(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


class _Reveal:
    """Timing for one widget's draw animation: a shuffle (or shake) from 0 s, then a flip starting at flip_at."""

    def __init__(self, widget: QWidget):
        self.widget = widget
        self.start = None
        self.shuffle = self.flip_at = self.flip = 0.0
        self.on_done = None
        self.timer = QTimer(widget)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self._tick)

    def run(self, shuffle: float, flip_at: float, flip: float, on_done=None):
        self.start, self.shuffle, self.flip_at, self.flip, self.on_done = clock(), shuffle, flip_at, flip, on_done
        self.timer.start()
        self.widget.update()

    def stop(self):
        self.timer.stop()
        self.start = None

    @property
    def active(self) -> bool:
        return self.start is not None

    def elapsed(self) -> float:
        return clock() - self.start if self.start is not None else 1e9

    def _tick(self):
        if self.elapsed() >= self.flip_at + self.flip:
            done, self.on_done = self.on_done, None
            self.stop()
            if done:
                done()
        self.widget.update()

    def state(self):
        """('shuffle', 0..1), ('wait', None) or ('flip', 0..1), or None when idle."""
        if not self.active:
            return None
        e = self.elapsed()
        if e < self.shuffle:
            return "shuffle", e / self.shuffle
        if e < self.flip_at:
            return "wait", None
        return "flip", min(1.0, (e - self.flip_at) / self.flip)


def _flip_scale(f: float) -> tuple[bool, float, float]:
    """For flip progress f: (face showing?, horizontal scale, lift scale). The card turns about its vertical axis."""
    a = _ease_in_out(f) * math.pi
    return a > math.pi / 2, abs(math.cos(a)), 1 + 0.08 * math.sin(a)


class TarotCard(QWidget):
    """A Rider-Waite-Smith card (1909 art), turned 180 degrees when reversed. Shows the card back before a draw.

    reveal() plays the draw: the deck is shuffled as a small overhand stack of card backs, then the top card flips
    over to show its face.
    """

    def __init__(self):
        super().__init__()
        self.card: dict | None = None
        self.reversed = False
        self.position = ""
        self.deck = "rider-waite-smith"
        # Fill the card shape: the Oswald Wirth scans are a touch narrower than 0.6, so a sliver of margin is cropped.
        self._scaled = _ScaledArt(fill=True)
        self._scaled_back = _ScaledArt(fill=True)
        self._reveal = _Reveal(self)
        self.setMinimumSize(120, 200)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_card(self, card, reversed_, position, deck="rider-waite-smith"):
        self._reveal.stop()
        self.card, self.reversed, self.position, self.deck = card, reversed_, position, deck
        name = card["name"] + (" (reversed)" if reversed_ else "")
        self.setToolTip(name)
        self.setAccessibleName(f"{position}: {name}" if position else name)
        self.update()

    def reveal(self, card, reversed_, position, deck="rider-waite-smith", shuffle=1.1, flip_at=1.3, flip=0.55,
               on_done=None):
        self.set_card(card, reversed_, position, deck)
        self._reveal.run(shuffle, flip_at, flip, on_done)

    def _geometry(self):
        h = self.height() - 10
        w = min(self.width() - 10, h * 0.6)
        h = w / 0.6
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2 - 2, w, h)

    def paintEvent(self, _):
        t = theme.tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = self._geometry()
        w, h = r.width(), r.height()
        face = self._scaled.get(self, content.tarot_image(self.card, self.deck), w, h) if self.card else None
        back = self._scaled_back.get(self, content.tarot_back(), w, h)
        if (face if self.card else back) is None:
            self._paint_drawn(p, t, r, w)
            p.end()
            return
        state = self._reveal.state()
        if state is None:
            self._paint_card(p, t, r, face if self.card else back, self.reversed if self.card else False)
        elif state[0] == "shuffle":
            self._paint_shuffle(p, t, r, back, state[1])
        elif state[0] == "wait" or back is None:
            self._paint_card(p, t, r, back or face, False)
        else:
            shows_face, sx, lift = _flip_scale(state[1])
            self._paint_card(p, t, r, face if shows_face else back, self.reversed and shows_face, sx, lift)
        p.end()

    def _paint_shuffle(self, p, t, r, back, s):
        """An overhand shuffle: three backs take turns sliding out to the side and tucking under the stack."""
        spare = max(0.0, (self.width() - r.width()) / 2 - 6)
        reach = min(r.width() * 0.34, spare + r.width() * 0.1)
        settle = 1 - _ease_in_out((s - 0.8) / 0.2)  # the stack squares up over the last fifth
        cards = []
        for k in range(3):
            ph = (s * 2.0 + k / 3) % 1.0
            out = math.sin(ph * math.pi) * settle
            side = -1 if k % 2 else 1
            # Coming back in, a card goes under the stack, so depth flips halfway through its swing.
            depth = (1 - ph) if ph > 0.5 else 1 + ph
            cards.append((depth, side * out * reach, side * out * 7, out))
        for depth, dx, angle, out in sorted(cards):
            self._paint_card(p, t, r.translated(dx, -out * r.height() * 0.03), back, False, 1.0, 1.0, angle, shade=0.4)

    def _paint_card(self, p, t, r, pm, upside_down, sx=1.0, lift=1.0, angle=0.0, shade=1.0):
        radius = max(4.0, r.width() * 0.045)
        p.save()
        p.translate(r.center())
        if angle:
            p.rotate(angle)
        p.scale(sx * lift, lift)
        p.translate(-r.center())
        if sx > 0.02:
            _soft_shadow(p, r, radius, QPointF(0, 3 + (lift - 1) * 60), int((110 if t.mode == "dark" else 60) * shade))
            clip = QPainterPath()
            clip.addRoundedRect(r, radius, radius)
            p.setClipPath(clip)
            if upside_down:
                p.translate(r.center())
                p.rotate(180)
                p.translate(-r.center())
            pr = QRectF(0, 0, pm.width() / pm.devicePixelRatio(), pm.height() / pm.devicePixelRatio())
            pr.moveCenter(r.center())
            p.drawPixmap(pr.topLeft(), pm)
            p.setClipping(False)
            p.setPen(QPen(QColor(0, 0, 0, 90) if t.mode == "dark" else QColor(t.border), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        p.restore()

    def _paint_drawn(self, p, t, r, w):
        """Fallback when the art files are missing: the original drawn card."""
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


class RuneStone(QWidget):
    """A carved Elder Futhark stone (photographed art with a transparent background) with a soft shadow.

    reveal() plays the cast: an uncarved-side-up stone tumbles in the bag, lands, then turns over to show its rune.
    """

    def __init__(self):
        super().__init__()
        self.rune = None
        self.reversed = False
        self._scaled = _ScaledArt()
        self._scaled_blank = _ScaledArt()
        self._reveal = _Reveal(self)
        self.seed = 0
        self.setMinimumSize(90, 110)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_rune(self, rune, reversed_=False):
        self._reveal.stop()
        self.rune, self.reversed = rune, reversed_
        name = f"{rune[0]}{' (reversed)' if reversed_ else ''}"
        self.setToolTip(f"{name} {rune[1]}")
        self.setAccessibleName(name)
        self.update()

    def reveal(self, rune, reversed_=False, seed=0, shake=1.0, flip_at=1.15, flip=0.5, on_done=None):
        self.set_rune(rune, reversed_)
        self.seed = seed
        self._reveal.run(shake, flip_at, flip, on_done)

    def paintEvent(self, _):
        t = theme.tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        bw, bh = self.width() - 12, self.height() - 22
        face = self._scaled.get(self, content.rune_image(self.rune, self.reversed), bw, bh) if self.rune else None
        blank = self._scaled_blank.get(self, content.rune_image(("blank",)), bw, bh)
        if face is None:
            self._paint_drawn(p, t)
            p.end()
            return
        state = self._reveal.state()
        if state is None:
            self._paint_stone(p, t, face)
        elif state[0] == "shuffle":
            s = state[1]
            # Tumbling: hops that shrink as the stone settles, with a wobble that doesn't line up between stones.
            decay = 1 - _ease_in_out(s)
            ph = s * 3.2 + self.seed * 0.37
            hop = abs(math.sin(ph * math.pi)) * decay
            angle = math.sin((s * 4.4 + self.seed * 0.53) * math.pi) * 22 * decay
            self._paint_stone(p, t, blank or face, hop=hop, angle=angle,
                              dx=math.sin((s * 2.1 + self.seed * 0.29) * math.pi) * 6 * decay)
        elif state[0] == "wait":
            self._paint_stone(p, t, blank or face)
        else:
            shows_face, sx, lift = _flip_scale(state[1])
            self._paint_stone(p, t, face if shows_face or blank is None else blank, sx=sx, hop=(lift - 1) * 2.5)
        p.end()

    def _paint_stone(self, p, t, pm, sx=1.0, hop=0.0, angle=0.0, dx=0.0):
        w, h = pm.width() / pm.devicePixelRatio(), pm.height() / pm.devicePixelRatio()
        lift = hop * h * 0.12
        r = QRectF((self.width() - w) / 2 + dx, (self.height() - h) / 2 + 2 - lift, w, h)
        # The stones are lit from the upper left, so the shadow falls down and to the right; it spreads and fades
        # as the stone lifts.
        base = QRectF((self.width() - w) / 2 + dx, (self.height() - h) / 2 + 2, w, h)
        shadow = base.adjusted(w * 0.10, h * 0.12, -w * 0.04, h * 0.02).translated(w * 0.04, h * 0.05)
        shadow = QRectF(shadow.center().x() - shadow.width() * max(sx, 0.35) / 2, shadow.top(),
                        shadow.width() * max(sx, 0.35), shadow.height())
        g = QRadialGradient(shadow.center(), max(shadow.width(), shadow.height()) * 0.55)
        a = int((150 if t.mode == "dark" else 90) * (1 - 0.5 * min(1.0, hop)))
        g.setColorAt(0, QColor(0, 0, 0, a))
        g.setColorAt(0.75, QColor(0, 0, 0, a // 3))
        g.setColorAt(1, QColor(0, 0, 0, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawEllipse(shadow.adjusted(-6, -6, 6, 6))
        if sx <= 0.02:
            return
        p.save()
        p.translate(r.center())
        if angle:
            p.rotate(angle)
        p.scale(sx, 1)
        p.translate(-r.center())
        p.drawPixmap(r.topLeft(), pm)
        p.restore()

    def _paint_drawn(self, p, t):
        """Fallback when the art files are missing: a drawn stone with the glyph in text."""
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
            if self.reversed:
                p.translate(r.center())
                p.rotate(180)
                p.translate(-r.center())
            p.drawText(r, Qt.AlignCenter, self.rune[1])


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
