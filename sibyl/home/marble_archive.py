"""The Plate Vault: rotating ASCII marble statues, ported from Marble Oracle 0.5.5 at the owner's request.

`Statue` is the original loader for data/marble_archive.zip (14 pre-baked plates, 36 frames per turn, 160x80 mesh
rasters of SMK Open plaster casts) with its crop, fit and downsample logic and the raycast/torus fallbacks unchanged.
`render_plate` is the original 3x5 micro-glyph bitmap rasteriser (inks recoloured purple-blue in 1.0.6), drawing into a QImage instead of
a PIL image. `PlateVault` is the Qt panel: a plate stays up for 16 seconds and turns once every 8, as in the original.
"""
from __future__ import annotations

import math
import time
import zipfile

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from sibyl.core.paths import data_file


def _open_archive():
    try:
        return zipfile.ZipFile(data_file("marble_archive.zip"))
    except (OSError, zipfile.BadZipFile):
        return None


class Statue:
    """MARBLE ARCHIVE: pre-baked ASCII plates (data/marble_archive.zip, built by tools/sculpt.py).
    Without the zip, oracle_ascii raycasts five plates (Discobolus, Venus de Milo, Winged Victory, Laocoon, Oracle) at
    44x30, frame by frame on demand and cached; if even that module cannot be imported, a pure-python torus stands in.
    The zip always wins when it loads."""
    W, H = 44, 30                     # the fallback grid; real plates carry their own size

    def __init__(self):
        self.plates = []
        self.names = []
        self.ramps = []
        z = _open_archive()
        try:
            if z:
                man = z.read("MANIFEST").decode("utf-8", "replace").split("\n")
                nf = int([m for m in man if m.startswith("frames")][0].split()[1])
                self.names = [m.split(None, 2)[2] for m in man if m.startswith("plate ")]
                pf, pr = {}, {}
                for m in man:
                    if m.startswith("pframes "):
                        _, i, n = m.split()
                        pf[int(i)] = int(n)
                    elif m.startswith("pramp "):
                        _, i, r = m.split(" ", 2)
                        pr[int(i)] = r
                have = set(z.namelist())
                for p in range(len(self.names)):
                    n = pf.get(p, nf)
                    missing = [k for k in range(n) if "p%d_%02d.txt" % (p, k) not in have]
                    if missing:
                        raise KeyError("p%d_%02d.txt" % (p, missing[0]))
                    self.plates.append([None] * n)                     # frames are read from the zip when first shown
                    self.ramps.append(pr.get(p, " .,:;-=+*#%@"))       # 3.8 plates: ' .:-=+*#%@'
        except Exception:
            self.plates, self.names, self.ramps = [], [], []
        self.credits = {}                 # plate -> "credit" line of the MANIFEST (the source cast), when the zip has one
        try:
            if self.plates:
                for m_ in z.read("MANIFEST").decode("utf-8", "replace").split("\n"):
                    if m_.startswith("credit "):
                        _, i, c = m_.split(" ", 2)
                        self.credits[int(i)] = c.strip()
        except Exception:
            self.credits = {}
        self.step = {}                    # plate -> downsample step the panel asked for (set_fit); 1 = as baked
        self._crop = {}                   # plate -> (x0, y0, x1, y1) content box of the whole turn
        self.z = z if self.plates else None
        self.fallback = not self.plates
        self._ray = None                  # the oracle_ascii module while its plates are shown
        self._runs = {}
        self._dims = {}
        if self.fallback:
            try:
                from sibyl.home import marble_raycast as oracle_ascii
                self._ray = oracle_ascii
                self.names = list(oracle_ascii.NAMES)
                self.plates = [[None] * oracle_ascii.FRAMES for _ in oracle_ascii.PLATES]
                self.ramps = [oracle_ascii.RAMP] * len(oracle_ascii.PLATES)
                for i in range(len(self.plates)):          # every raycast frame is the full grid: no need to render a turn to size it
                    self._dims[i] = (oracle_ascii.W, oracle_ascii.H)
            except Exception:
                self._ray = None
                self.names = ["TORUS (FALLBACK)"]
                self.plates = [[None] * 72]
                self.ramps = [" .,-~:;=!*#$@"]
        self.nf = len(self.plates[0])

    def _raw(self, plate, k):
        return self.z.read("p%d_%02d.txt" % (plate, k)).decode("ascii", "replace")

    def crop_box(self, plate):
        """(x0, y0, x1, y1) that holds every frame of this plate's turn: the blank margins a big mesh raster carries
        (4.1-0934 plates are 160x80 with the figure in the middle) are cut once, the same for every frame, so the
        figure never slides as it turns."""
        plate %= len(self.plates)
        if plate not in self._crop:
            x0, y0, x1, y1 = 10 ** 6, 10 ** 6, 0, 0
            for k in range(len(self.plates[plate])):
                for y, line in enumerate(self._raw(plate, k).split("\n")):
                    t = line.rstrip()
                    if t.strip():
                        x0, x1 = min(x0, len(t) - len(t.lstrip())), max(x1, len(t))
                        y0, y1 = min(y0, y), max(y1, y + 1)
            self._crop[plate] = (x0, y0, x1, y1) if x1 else (0, 0, 1, 1)
        return self._crop[plate]

    def set_fit(self, plate, max_cols, max_rows):
        """The panel can show at most max_cols x max_rows characters: pick the smallest whole downsample step that
        makes this plate's cropped turn fit (1 = as baked).  Returns the step."""
        plate %= len(self.plates)
        if self.z is None:
            return 1
        x0, y0, x1, y1 = self.crop_box(plate)
        stepx = -(-(x1 - x0) // max(1, max_cols))
        stepy = -(-(y1 - y0) // max(1, max_rows))
        st = max(1, stepx, stepy)
        if self.step.get(plate, 1) != st:
            self.step[plate] = st
            self.plates[plate] = [None] * len(self.plates[plate])
            self._dims.pop(plate, None)
            for key in [k for k in self._runs if k[0] == plate]:
                del self._runs[key]
        return st

    def _shrink(self, plate, text):
        """Crop to the turn's box, then (step > 1) average each step x step block on the ramp: a block's mean band
        over its lit cells, lit when at least a third of the block is."""
        x0, y0, x1, y1 = self.crop_box(plate)
        rows = [l[x0:x1].ljust(x1 - x0) for l in (text.split("\n") + [""] * y1)[y0:y1]]
        st = self.step.get(plate, 1)
        if st <= 1:
            return "\n".join(r.rstrip() for r in rows)
        ramp = self.ramps[plate]
        top = max(1, len(ramp) - 1)
        out = []
        for by in range(0, len(rows), st):
            line = []
            for bx in range(0, x1 - x0, st):
                vals = [ramp.find(rows[y][x]) for y in range(by, min(by + st, len(rows)))
                        for x in range(bx, min(bx + st, x1 - x0)) if rows[y][x] != " "]
                n = st * st
                if len(vals) * 3 < n:
                    line.append(" ")
                else:
                    v = sum(max(0, a) for a in vals) / len(vals)
                    line.append(ramp[min(top, max(1, int(round(v))))])
            out.append("".join(line).rstrip())
        return "\n".join(out)

    def frame(self, plate, k):
        pl = self.plates[plate % len(self.plates)]
        k %= len(pl)
        if pl[k] is None and self.z is not None:
            try:
                pl[k] = self._shrink(plate % len(self.plates), self._raw(plate % len(self.plates), k))
            except Exception:
                pl[k] = self._torus(k * 2 * math.pi / len(pl))
        if pl[k] is None:
            if self._ray is not None:
                try:
                    pl[k] = self._ray.render(self._ray.PLATES[plate % len(self.plates)], k, len(pl))
                except Exception:          # a broken plate must not take the panel down: show the torus for that frame
                    pl[k] = self._torus(k * 2 * math.pi / len(pl))
            else:
                pl[k] = self._torus(k * 2 * math.pi / len(pl))
        return pl[k]

    def dims(self, plate):
        """(columns, rows) of the whole turn: every frame shares one box, so the figure never breathes as it revolves."""
        plate %= len(self.plates)
        if plate not in self._dims:
            fr = [self.frame(plate, k) for k in range(len(self.plates[plate]))]
            self._dims[plate] = (max(len(l) for f in fr for l in f.split("\n")), max(len(f.split("\n")) for f in fr))
        return self._dims[plate]

    def runs(self, plate, k):
        """[(row, col, text, band 0..9)] -- the character ramp IS the luminance, so it doubles as the colour."""
        plate %= len(self.plates)
        k %= len(self.plates[plate])
        key = (plate, k)
        r = self._runs.get(key)
        if r is None:
            ramp = self.ramps[plate]
            top = float(max(1, len(ramp) - 1))
            r = []
            for row, line in enumerate(self.frame(plate, k).split("\n")):
                i = 0
                while i < len(line):
                    if line[i] == " ":
                        i += 1
                        continue
                    band = min(9, max(0, int(round(max(0, ramp.find(line[i])) * 9 / top))))
                    j = i
                    while j < len(line) and line[j] != " " and min(9, max(0, int(round(max(0, ramp.find(line[j])) * 9 / top)))) == band:
                        j += 1
                    r.append((row, i, line[i:j], band))
                    i = j
            if len(self._runs) > 400:
                self._runs.clear()
            self._runs[key] = r
        return r

    def _torus(self, a):
        W, H = self.W, self.H
        buf = [" "] * (W * H)
        zb = [0.0] * (W * H)
        ramp = ".,-~:;=!*#$@"
        ca, sa = math.cos(a), math.sin(a)
        cb, sb = math.cos(a * 0.5), math.sin(a * 0.5)
        t = 0.0
        while t < 6.283:
            ct, st = math.cos(t), math.sin(t)
            p = 0.0
            while p < 6.283:
                cp, sp = math.cos(p), math.sin(p)
                cx, cy = 2 + ct, st
                x = cx * (cb * cp + sa * sb * sp) - cy * ca * sb
                y = cx * (sb * cp - sa * cb * sp) + cy * ca * cb
                z = 5 + ca * cx * sp + cy * sa
                ooz = 1.0 / z
                xp = int(W / 2 + W * 0.4545 * ooz * x)
                yp = int(H / 2 - H * 0.3333 * ooz * y)
                L = cp * ct * sb - ca * ct * sp - sa * st + cb * (ca * st - ct * sa * sp)
                if 0 <= xp < W and 0 <= yp < H and ooz > zb[xp + W * yp]:
                    zb[xp + W * yp] = ooz
                    buf[xp + W * yp] = ramp[max(0, int(L * 8))] if L > 0 else "."
                p += 0.07
            t += 0.09
        return "\n".join("".join(buf[j * W:(j + 1) * W]).rstrip() for j in range(H))


MICRO = {
    '.': ('000','000','000','000','010'),
    ',': ('000','000','000','010','100'),
    ':': ('000','010','000','010','000'),
    ';': ('000','010','000','010','100'),
    '-': ('000','000','111','000','000'),
    '=': ('000','111','000','111','000'),
    '+': ('000','010','111','010','000'),
    '*': ('101','010','111','010','101'),
    '#': ('101','111','101','111','101'),
    '%': ('101','001','010','100','101'),
    '@': ('111','101','111','110','111'),
}

# Opaque light purple-blue inks in the suite's Iris family (the owner asked for this instead of the original
# limestone, which read as faint yellow). Band 0 is the darkest, band 9 the brightest; light mode uses a deeper ramp
# so the statue stays visible on a white card. Full-alpha strokes, so no faint antialiasing or washout.
INKS_DARK = ('#4C4690', '#5C569C', '#6C66A9', '#7C77B5', '#8C87C1',
             '#9C97CE', '#ACA7DA', '#BCB8E6', '#CCC8F3', '#DCD8FF')
INKS_LIGHT = ('#3A3186', '#453C92', '#50479D', '#5B51A9', '#665CB4',
             '#7067C0', '#7B72CB', '#867CD7', '#9187E2', '#9C92EE')
INKS = INKS_DARK


def inks() -> tuple:
    from sibyl.core import theme
    return INKS_LIGHT if theme.tokens().mode == "light" else INKS_DARK


def render_plate(statue, plate, frame, cell_w, cell_h, ramp: tuple | None = None) -> QImage:
    """One plate frame as a transparent QImage sized exactly to its grid (the original micro-glyph rasteriser)."""
    cols, rows = statue.dims(plate)
    width, height = max(1, cols * cell_w), max(1, rows * cell_h)
    im = QImage(width, height, QImage.Format_ARGB32)
    im.fill(0)
    ramp = ramp or inks()
    for row, col, source, band in statue.runs(plate, frame):
        if row >= rows:
            continue
        colour = QColor(ramp[band]).rgba()
        for offset, glyph in enumerate(source):
            xx = (col + offset) * cell_w
            yy = row * cell_h
            pattern = MICRO.get(glyph, MICRO['#'])
            if xx >= width:
                continue
            sy = max(1, min(5, cell_h - 1))
            inked = False
            for py in range(sy):
                pattern_y = 4 if sy == 1 else round(py * 4 / (sy - 1))
                for px in range(cell_w):
                    pattern_x = min(2, (px * 3) // cell_w)
                    if pattern[pattern_y][pattern_x] == '1':
                        if yy + py < height and xx + px < width:
                            im.setPixel(xx + px, yy + py, colour)
                            inked = True
            if not inked and yy < height:
                im.setPixel(min(width - 1, xx + cell_w // 2), min(height - 1, yy + sy - 1), colour)
    return im


class PlateVault(QWidget):
    """The rotating statue panel. Emits `changed` when the plate or angle changes, for the caption."""

    ART_ASPECT = 0.46                     # width / height of a cell the plates were rendered for
    ARCH_DWELL, ARCH_TURN = 16.0, 8.0     # seconds a plate stays up / one full revolution
    changed = Signal()
    clicked = Signal()

    def __init__(self, statue: Statue | None = None, parent=None):
        super().__init__(parent)
        self.statue = statue or Statue()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(240, 360)
        self.setAccessibleName("Rotating ASCII marble statue")
        self.playing = True
        self.plate = 0
        self.k = 0
        self._t0 = time.monotonic()       # clock origin for the current plate
        self._paused_at = None
        self._fit: dict = {}
        self._cache: dict = {}
        self.timer = QTimer(self, interval=40, timeout=self._tick)

    # timing, as the original: the plate changes every ARCH_DWELL seconds, one turn every ARCH_TURN
    def _now(self):
        return (self._paused_at if self._paused_at is not None else time.monotonic()) - self._t0

    def _tick(self):
        st = self.statue
        n = len(st.plates)
        now = self._now()
        plate = (self.plate + int(now // self.ARCH_DWELL)) % n
        if plate != self.plate:
            self.plate, self._t0 = plate, self._t0 + (now // self.ARCH_DWELL) * self.ARCH_DWELL
            now = self._now()
        nf = len(st.plates[self.plate])
        k = int(((now % self.ARCH_DWELL) / self.ARCH_TURN % 1.0) * nf)
        if k != self.k or plate != self.plate:
            self.k = k
            self.update()
            self.changed.emit()

    def show_plate(self, index: int) -> None:
        self.plate = index % len(self.statue.plates)
        self.k = 0
        self._t0 = time.monotonic()
        if self._paused_at is not None:
            self._paused_at = self._t0
        self.update()
        self.changed.emit()

    def step(self, delta: int) -> None:
        self.show_plate(self.plate + delta)

    def set_playing(self, on: bool) -> None:
        if on and self._paused_at is not None:
            self._t0 += time.monotonic() - self._paused_at
            self._paused_at = None
        elif not on and self._paused_at is None:
            self._paused_at = time.monotonic()
        self.playing = on
        self._sync()

    def _sync(self):
        if self.playing and self.isVisible():
            self.timer.start()
        else:
            self.timer.stop()
        self.update()

    def showEvent(self, e):
        self._sync()
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def resizeEvent(self, e):
        self._fit.clear()
        self._cache.clear()
        super().resizeEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()

    @property
    def name(self) -> str:
        return self.statue.names[self.plate % len(self.statue.names)]

    @property
    def credit(self) -> str:
        return self.statue.credits.get(self.plate % len(self.statue.plates), "")

    @property
    def degrees(self) -> int:
        return self.k * 360 // len(self.statue.plates[self.plate])

    def _cell(self, plate):
        """Largest cell at which this plate's whole turn fits (the original's fit, with pixel cells for font sizes)."""
        f = self._fit.get(plate)
        if f:
            return f
        aw, ah = max(1, self.width()), max(1, self.height())
        wmin = 2
        hmin = max(4, int(wmin / self.ART_ASPECT * 0.84))
        self.statue.set_fit(plate, aw // wmin, ah // hmin)
        cols, rows = self.statue.dims(plate)
        best = None
        for w in range(12, 1, -1):
            if w * cols > aw:
                continue
            ideal = w / self.ART_ASPECT
            for h in range(int(round(ideal)), int(ideal * 0.82) - 1, -1):   # up to ~18% squash before a smaller cell
                if h >= 5 and h * rows <= ah:
                    best = (w, h)
                    break
            if best:
                break
        if best is None:
            best = (2, 5)
        self._fit[plate] = best
        return best

    def paintEvent(self, _):
        p = QPainter(self)
        plate, k = self.plate, self.k
        w, h = self._cell(plate)
        ramp = inks()
        key = (plate, k, w, h, self.statue.step.get(plate, 1), ramp)
        im = self._cache.get(key)
        if im is None:
            im = render_plate(self.statue, plate, k, w, h, ramp)
            if len(self._cache) >= 72:
                self._cache.clear()
            self._cache[key] = im
        p.drawImage((self.width() - im.width()) // 2, (self.height() - im.height()) // 2, im)

    def sizeHint(self):
        return QSize(340, 520)
