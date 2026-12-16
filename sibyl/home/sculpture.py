"""Rotating ASCII marble sculptures for Home.

Each sculpture is a handful of signed-distance primitives (spheres, capsules, ellipsoids, boxes and
cylinders) blended together. Frames are ray-marched with numpy in a background thread, shaded with a
key light, a rim light and procedural marble veining, then turned into characters. The widget paints
the characters with the theme's colours, veins in a cooler tint.
"""
from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from sibyl.core import theme

try:
    import numpy as np
except ImportError:  # the launchers install numpy; tolerate a stale environment
    np = None

COLS, ROWS = 60, 44
FRAMES = 96
FPS = 14
RAMP = " .,:;ir1tfLCG08@"
VIEW_H = 2.25          # world units covered by the rows
CENTRE_Y = 1.0         # world height the camera looks at
PITCH = math.radians(14)   # camera looks slightly down so tops of plinths and shoulders read


# --- signed distance primitives (vectorised over arrays x, y, z) ---------------------------------
def _len3(x, y, z):
    return np.sqrt(x * x + y * y + z * z)


def sphere(c, r):
    cx, cy, cz = c
    return lambda x, y, z: _len3(x - cx, y - cy, z - cz) - r


def ellipsoid(c, rad):
    cx, cy, cz = c
    rx, ry, rz = rad

    def f(x, y, z):
        px, py, pz = (x - cx), (y - cy), (z - cz)
        k0 = _len3(px / rx, py / ry, pz / rz)
        k1 = _len3(px / (rx * rx), py / (ry * ry), pz / (rz * rz))
        return k0 * (k0 - 1.0) / np.maximum(k1, 1e-6)
    return f


def capsule(a, b, ra, rb=None):
    """A segment from a to b with radius tapering from ra to rb."""
    rb = ra if rb is None else rb
    ax, ay, az = a
    bx, by, bz = b
    dx, dy, dz = bx - ax, by - ay, bz - az
    dd = dx * dx + dy * dy + dz * dz

    def f(x, y, z):
        px, py, pz = x - ax, y - ay, z - az
        h = np.clip((px * dx + py * dy + pz * dz) / dd, 0.0, 1.0)
        return _len3(px - dx * h, py - dy * h, pz - dz * h) - (ra + (rb - ra) * h)
    return f


def box(c, half, round_=0.0):
    cx, cy, cz = c
    hx, hy, hz = half

    def f(x, y, z):
        qx = np.abs(x - cx) - hx + round_
        qy = np.abs(y - cy) - hy + round_
        qz = np.abs(z - cz) - hz + round_
        outside = _len3(np.maximum(qx, 0), np.maximum(qy, 0), np.maximum(qz, 0))
        inside = np.minimum(np.maximum(qx, np.maximum(qy, qz)), 0)
        return outside + inside - round_
    return f


def column(c, r, half_h, flutes=0, depth=0.0):
    """A vertical cylinder, optionally fluted."""
    cx, cy, cz = c

    def f(x, y, z):
        px, pz = x - cx, z - cz
        rr = r
        if flutes:
            rr = r - depth * (0.5 + 0.5 * np.cos(flutes * np.arctan2(pz, px)))
        dx = np.sqrt(px * px + pz * pz) - rr
        dy = np.abs(y - cy) - half_h
        return np.minimum(np.maximum(dx, dy), 0) + np.sqrt(np.maximum(dx, 0) ** 2 + np.maximum(dy, 0) ** 2)
    return f


def disc(c, r, thick, tilt=(0.0, 0.0)):
    """A flat round disc, tilted about the x then z axis."""
    cx, cy, cz = c
    ax, az = tilt
    ca, sa, cb, sb = math.cos(ax), math.sin(ax), math.cos(az), math.sin(az)

    def f(x, y, z):
        px, py, pz = x - cx, y - cy, z - cz
        py, pz = ca * py - sa * pz, sa * py + ca * pz
        px, py = cb * px - sb * py, sb * px + cb * py
        dx = np.sqrt(px * px + pz * pz) - r
        dy = np.abs(py) - thick
        return np.minimum(np.maximum(dx, dy), 0) + np.sqrt(np.maximum(dx, 0) ** 2 + np.maximum(dy, 0) ** 2) - 0.01
    return f


def moved(fn, scale, src, dst):
    """fn scaled by `scale` about point src, then moved so src lands on dst."""
    sx, sy, sz = src
    dx, dy, dz = dst
    return lambda x, y, z: fn((x - dx) / scale + sx, (y - dy) / scale + sy, (z - dz) / scale + sz) * scale


def blend(parts, k=0.06):
    """Smooth union of parts. Each part is a function or (function, k) to override the blend."""
    def f(x, y, z):
        d = None
        for p in parts:
            fn, kk = p if isinstance(p, tuple) else (p, k)
            e = fn(x, y, z)
            if d is None:
                d = e
            elif kk <= 0:
                d = np.minimum(d, e)
            else:
                h = np.clip(0.5 + 0.5 * (e - d) / kk, 0.0, 1.0)
                d = e + (d - e) * h - kk * h * (1.0 - h)
        return d
    return f


def plinth(width=0.5, depth=0.36, top=0.16):
    return [(box((0, top / 2, 0), (width, top / 2, depth), 0.02), 0),
            (box((0, top + 0.03, 0), (width - 0.05, 0.03, depth - 0.05), 0.015), 0)]


# --- the gallery -----------------------------------------------------------------------------
def _oracle():
    """A veiled seer on a fluted column."""
    bust = blend([
        ellipsoid((0, 1.33, 0), (0.36, 0.19, 0.21)),
        ellipsoid((0, 1.45, 0.01), (0.27, 0.15, 0.17)),
        capsule((0, 1.52, 0), (0, 1.70, 0.02), 0.075),
        ellipsoid((0, 1.82, 0.03), (0.125, 0.165, 0.145)),
        sphere((0, 1.79, 0.165), 0.028),
        capsule((0, 1.71, 0.12), (0, 1.69, 0.15), 0.03),
        (ellipsoid((0, 1.86, -0.01), (0.165, 0.19, 0.17)), 0.04),
        capsule((-0.14, 1.80, -0.04), (-0.27, 1.42, -0.05), 0.06, 0.09),
        capsule((0.14, 1.80, -0.04), (0.27, 1.42, -0.05), 0.06, 0.09),
        capsule((0, 1.86, -0.12), (0, 1.40, -0.17), 0.10, 0.13),
    ], k=0.05)
    return blend(plinth(0.40, 0.40, 0.10) + [
        (column((0, 0.50, 0), 0.25, 0.36, flutes=18, depth=0.03), 0),
        (box((0, 0.89, 0), (0.33, 0.035, 0.33), 0.012), 0),
        (moved(bust, 1.3, (0, 1.16, 0), (0, 0.94, 0)), 0.03),
    ], k=0.05)


def _thrower():
    """An athlete wound up to throw the discus."""
    hip, chest, neck = (0.0, 0.98, 0.0), (0.10, 1.30, 0.10), (0.15, 1.48, 0.15)
    return blend(plinth(0.5, 0.3) + [
        capsule((-0.08, 0.96, 0), (-0.20, 0.58, 0.18), 0.075, 0.06),
        capsule((-0.20, 0.58, 0.18), (-0.18, 0.25, 0.02), 0.055, 0.045),
        capsule((-0.18, 0.25, 0.02), (-0.08, 0.22, 0.12), 0.04),
        capsule((0.08, 0.96, 0), (0.25, 0.62, -0.10), 0.075, 0.06),
        capsule((0.25, 0.62, -0.10), (0.34, 0.26, -0.20), 0.055, 0.045),
        capsule((0.34, 0.26, -0.20), (0.40, 0.22, -0.18), 0.04),
        ellipsoid(hip, (0.16, 0.10, 0.11)),
        capsule(hip, chest, 0.13, 0.15),
        ellipsoid(chest, (0.19, 0.12, 0.12)),
        capsule(chest, neck, 0.07),
        ellipsoid((0.19, 1.60, 0.20), (0.085, 0.10, 0.09)),
        capsule((0.26, 1.36, 0.06), (0.44, 1.20, -0.18), 0.05, 0.045),
        capsule((0.44, 1.20, -0.18), (0.46, 1.38, -0.44), 0.045, 0.035),
        disc((0.47, 1.43, -0.52), 0.11, 0.018, (0.9, 0.3)),
        capsule((-0.08, 1.36, 0.16), (-0.12, 1.02, 0.30), 0.045, 0.04),
        capsule((-0.12, 1.02, 0.30), (-0.02, 0.76, 0.30), 0.04, 0.035),
    ], k=0.05)


def _goddess():
    """A draped figure standing in contrapposto."""
    return blend(plinth(0.38, 0.38) + [
        capsule((0, 0.98, 0), (0.02, 0.24, 0.03), 0.16, 0.30),
        capsule((-0.06, 1.0, 0.02), (-0.12, 0.25, 0.12), 0.08, 0.10),
        ellipsoid((0.02, 1.02, 0), (0.18, 0.12, 0.14)),
        capsule((0.02, 1.02, 0), (-0.01, 1.32, 0.0), 0.12, 0.13),
        ellipsoid((-0.01, 1.32, 0.0), (0.20, 0.11, 0.12)),
        sphere((-0.07, 1.31, 0.09), 0.065),
        sphere((0.06, 1.31, 0.09), 0.065),
        capsule((-0.01, 1.40, 0), (-0.02, 1.55, 0.02), 0.06),
        ellipsoid((-0.03, 1.66, 0.03), (0.085, 0.11, 0.095)),
        sphere((-0.04, 1.70, -0.07), 0.06),
        capsule((-0.19, 1.38, 0), (-0.25, 1.08, 0.04), 0.045, 0.04),
        capsule((-0.25, 1.08, 0.04), (-0.12, 0.98, 0.16), 0.038, 0.032),
        capsule((0.18, 1.38, 0), (0.30, 1.55, 0.06), 0.045, 0.04),
        capsule((0.30, 1.55, 0.06), (0.26, 1.80, 0.06), 0.038, 0.032),
        sphere((0.25, 1.86, 0.06), 0.045),
        capsule((0.15, 1.36, -0.04), (0.20, 0.90, -0.10), 0.03, 0.08),
    ], k=0.05)


def _victory():
    """A winged figure striding into the wind."""
    def wing(side):
        s = side
        return blend([
            ellipsoid((0.30 * s, 1.50, -0.28), (0.24, 0.30, 0.05)),
            ellipsoid((0.40 * s, 1.72, -0.38), (0.20, 0.22, 0.045)),
            ellipsoid((0.22 * s, 1.26, -0.24), (0.14, 0.24, 0.05)),
        ], k=0.08)
    return blend(plinth(0.42, 0.42) + [
        capsule((0, 1.0, 0.03), (0, 0.24, 0.10), 0.15, 0.26),
        capsule((0.06, 0.98, 0.02), (0.14, 0.30, 0.30), 0.08, 0.07),
        ellipsoid((0, 1.04, 0.04), (0.17, 0.12, 0.14)),
        capsule((0, 1.04, 0.04), (0, 1.34, 0.10), 0.12, 0.14),
        ellipsoid((0, 1.36, 0.10), (0.19, 0.11, 0.12)),
        capsule((0, 1.44, 0.10), (0, 1.52, 0.12), 0.065),
        capsule((-0.17, 1.40, 0.08), (-0.22, 1.24, 0.05), 0.05, 0.04),
        capsule((0.17, 1.40, 0.08), (0.22, 1.24, 0.05), 0.05, 0.04),
        (wing(-1), 0.06),
        (wing(1), 0.06),
        capsule((0.0, 1.0, -0.12), (0.0, 0.40, -0.30), 0.06, 0.10),
    ], k=0.05)


@dataclass(frozen=True)
class Sculpture:
    key: str
    title: str
    note: str
    build: Callable


GALLERY = [
    Sculpture("oracle", "The Veiled Oracle", "A seer on a fluted Doric column.", _oracle),
    Sculpture("thrower", "The Discus Thrower", "An athlete at the top of his wind-up.", _thrower),
    Sculpture("goddess", "The Standing Goddess", "Draped, weight on one leg, in contrapposto.", _goddess),
    Sculpture("victory", "The Winged Victory", "Striding forward with her wings swept back.", _victory),
]


# --- rendering -------------------------------------------------------------------------------
def _grid():
    cell = VIEW_H / ROWS                 # world height of one row
    cw = cell / 2.0                      # characters are about twice as tall as wide
    cols = (np.arange(COLS) + 0.5 - COLS / 2) * cw
    rows = VIEW_H / 2 - (np.arange(ROWS) + 0.5) * cell
    gx, gy = np.meshgrid(cols, rows)
    return gx.ravel(), gy.ravel()


def render_frame(sdf, angle: float, steps: int = 80) -> tuple[list[str], list[str]]:
    """Ray-march one view from a camera orbiting the y axis. Returns (body, vein) lines of COLS x ROWS."""
    gx, gy = _grid()
    n = gx.size
    ca, sa = math.cos(angle), math.sin(angle)
    cp, sp = math.cos(PITCH), math.sin(PITCH)
    fx, fy, fz = -sa * cp, -sp, -ca * cp            # forward
    rx, ry, rz = ca, 0.0, -sa                       # right
    ux, uy, uz = ry * fz - rz * fy, rz * fx - rx * fz, rx * fy - ry * fx   # up = right x forward
    dist = 1.8
    ox = rx * gx + ux * gy - fx * dist
    oy = CENTRE_Y + ry * gx + uy * gy - fy * dist
    oz = rz * gx + uz * gy - fz * dist
    t = np.zeros(n)
    hit = np.zeros(n, dtype=bool)
    alive = np.ones(n, dtype=bool)
    for _ in range(steps):
        idx = np.nonzero(alive)[0]
        if idx.size == 0:
            break
        ti = t[idx]
        d = sdf(ox[idx] + fx * ti, oy[idx] + fy * ti, oz[idx] + fz * ti)
        t[idx] = ti + d * 0.9
        h = d < 0.004
        hit[idx[h]] = True
        alive[idx[h | (t[idx] > 3.8)]] = False
    body = np.full(n, " ", dtype="<U1")
    vein = np.full(n, " ", dtype="<U1")
    hi = np.nonzero(hit)[0]
    if hi.size:
        th = t[hi]
        px, py, pz = ox[hi] + fx * th, oy[hi] + fy * th, oz[hi] + fz * th
        e = 0.006
        d0 = sdf(px, py, pz)
        nx = sdf(px + e, py, pz) - d0
        ny = sdf(px, py + e, pz) - d0
        nz = sdf(px, py, pz + e) - d0
        ln = np.maximum(_len3(nx, ny, nz), 1e-9)
        nx, ny, nz = nx / ln, ny / ln, nz / ln
        # lights are fixed to the camera, so the sculpture turns under them
        kx, ky, kz = (-0.45 * rx + 0.55 * ux - 0.75 * fx, -0.45 * ry + 0.55 * uy - 0.75 * fy,
                      -0.45 * rz + 0.55 * uz - 0.75 * fz)
        kl = math.sqrt(kx * kx + ky * ky + kz * kz)
        kx, ky, kz = kx / kl, ky / kl, kz / kl
        key = np.maximum(nx * kx + ny * ky + nz * kz, 0)
        facing = -(nx * fx + ny * fy + nz * fz)
        rim = (1 - np.clip(facing, 0, 1)) ** 3
        hx, hy, hz = kx - fx, ky - fy, kz - fz
        hl = math.sqrt(hx * hx + hy * hy + hz * hz)
        spec = np.maximum((nx * hx + ny * hy + nz * hz) / hl, 0) ** 24
        occl = np.clip(0.6 + py * 0.25, 0.6, 1.0)
        light = np.clip(0.10 + 0.72 * key * occl + 0.22 * rim + 0.35 * spec, 0, 1)
        # veins live in the sculpture's own space so they rotate with it
        w = (2.6 * (px * 1.1 + py * 0.6 + pz * 0.8) + 1.9 * np.sin(2.3 * py + 1.4 * pz)
             + 1.1 * np.sin(4.1 * px - 3.2 * py + 0.7) + 0.6 * np.sin(7.3 * pz + 5.1 * py))
        is_vein = np.abs(np.sin(w)) < 0.11
        ramp = np.array(list(RAMP))
        levels = np.clip((light * (len(RAMP) - 1) + 0.5).astype(int), 1, len(RAMP) - 1)
        body[hi] = np.where(is_vein, " ", ramp[levels])
        vein[hi] = np.where(is_vein, ramp[np.clip(levels - 2, 1, len(RAMP) - 1)], " ")
    b = body.reshape(ROWS, COLS)
    v = vein.reshape(ROWS, COLS)
    return ["".join(r) for r in b], ["".join(r) for r in v]


class _Frames:
    """Frames for one sculpture, filled in by a background thread."""

    def __init__(self, sculpture: Sculpture):
        self.frames: list[tuple[list[str], list[str]]] = []
        self.stop = False
        self.thread = threading.Thread(target=self._run, args=(sculpture,), daemon=True)
        self.thread.start()

    def _run(self, sculpture):
        sdf = sculpture.build()
        for i in range(FRAMES):
            if self.stop:
                return
            self.frames.append(render_frame(sdf, 2 * math.pi * i / FRAMES))


class SculptureView(QWidget):
    """Paints the current frame of the chosen sculpture, rotating."""

    _cache: dict[str, _Frames] = {}
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(400)
        self.setAccessibleName("Rotating marble sculpture drawn in text")
        self.index = 0
        self.frame = 0
        self.playing = True
        self.timer = QTimer(self, interval=int(1000 / FPS), timeout=self._advance)
        self._font = QFont(theme.mono_font_family())
        self._font.setStyleHint(QFont.TypeWriter)
        self._font.setFixedPitch(True)
        # coding fonts such as JetBrains Mono join "==" and "-~" into ligatures; switch those off
        if hasattr(QFont, "setFeature"):
            for tag in ("liga", "calt", "dlig"):
                try:
                    self._font.setFeature(tag, 0)
                except (TypeError, ValueError):
                    pass
        self._font.setLetterSpacing(QFont.AbsoluteSpacing, 0.001)   # also disables ligatures on older Qt
        self.set_sculpture(0)

    @property
    def sculpture(self) -> Sculpture:
        return GALLERY[self.index]

    def _frames(self) -> _Frames | None:
        if np is None:
            return None
        key = self.sculpture.key
        if key not in self._cache:
            self._cache[key] = _Frames(self.sculpture)
        return self._cache[key]

    def set_sculpture(self, index: int) -> None:
        self.index = index % len(GALLERY)
        self.frame = 0
        self._frames()
        self.update()

    def step(self, delta: int) -> None:
        self.set_sculpture(self.index + delta)

    def set_playing(self, on: bool) -> None:
        self.playing = on
        self._sync_timer()

    def _sync_timer(self):
        if self.playing and self.isVisible():
            self.timer.start()
        else:
            self.timer.stop()
        self.update()

    def showEvent(self, e):
        self._sync_timer()
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def _advance(self):
        f = self._frames()
        if f is None:
            self.timer.stop()
            return
        ready = len(f.frames)
        if ready == FRAMES:
            self.frame = (self.frame + 1) % FRAMES
        elif ready:
            self.frame = ready - 1     # show the build-up while the first turn renders
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()

    def paintEvent(self, _):
        t = theme.tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.TextAntialiasing)
        f = self._frames()
        if f is None or not f.frames:
            p.setPen(t.qcolor("muted"))
            msg = ("The sculptures need numpy. Restart Sibyl Suite from its launcher to install it."
                   if np is None else "Carving…")
            p.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, msg)
            return
        body, vein = f.frames[min(self.frame, len(f.frames) - 1)]
        # each cell is twice as tall as wide, as the renderer assumes; stretch the font to fit exactly
        cell_h = min(self.height() / ROWS, 2 * self.width() / COLS)
        cell_w = cell_h / 2
        font = QFont(self._font)
        font.setPixelSize(max(4, round(cell_h * 1.05)))
        font.setWeight(QFont.DemiBold)
        advance = QFontMetricsF(font).horizontalAdvance("M") or cell_w
        p.setFont(font)
        x0 = (self.width() - cell_w * COLS) / 2
        y0 = (self.height() - cell_h * ROWS) / 2
        p.translate(x0, y0)
        p.scale(cell_w / advance, 1.0)
        line_w = advance * COLS
        line_h = cell_h
        marble = QColor(t.text)
        vein_c = QColor(t.accent)
        vein_c.setAlpha(210)
        for layer, colour in ((body, marble), (vein, vein_c)):
            p.setPen(colour)
            for r, line in enumerate(layer):
                if line.strip():
                    p.drawText(QRectF(0, r * line_h, line_w, line_h), Qt.AlignLeft | Qt.AlignVCenter, line)
        if not self.playing:
            p.resetTransform()
            p.setFont(QFont())
            p.setPen(t.qcolor("faint"))
            p.drawText(self.rect().adjusted(0, 0, -6, -4), Qt.AlignRight | Qt.AlignBottom, "paused")
