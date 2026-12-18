"""Orrery: the Gilded Orrery workspace. Live positions, the selected body, where each stands from Earth,
today's sky read from them, and controls to move through time.

The look follows the Gilded Orrery package's design spec: manuscript style for the art (sprites, zodiac glyphs,
gold rules, serif display type, lore) and the app's own modern style for structure, numbers and controls. The
workspace always uses the package's night-sky palette, whichever app theme is chosen, because the orrery is art.
"""
from __future__ import annotations

import time
from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtWidgets import (QBoxLayout, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QSlider, QVBoxLayout, QWidget)

from sibyl.core.store import Settings
from sibyl.orrery import core
from sibyl.orrery.widgets import OrreryView, families, sprite
from sibyl.shell.base import WorkspaceBase

DAY_MS = 86_400_000
RANGE_DAYS = 3650
LIST_ORDER = ["sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn", "uranus", "neptune"]
P = core.PALETTE


def _qss() -> str:
    f = families()
    gold, parch, dim, verm = P["gold"], P["parchment"], P["parchmentDim"], P["vermilion"]
    return f"""
#OrreryRoot {{ background: {P['sky']}; }}
QLabel {{ color: {parch}; background: transparent; }}
#OrreryRoot QScrollArea, #OrreryRoot #OrBody {{ background: {P['sky']}; border: none; }}
#OrBar {{ background: {P['panel']}; border: 0 solid rgba(201,162,74,.35); }}
#OrBar[edge="top"] {{ border-bottom-width: 1px; }}
#OrBar[edge="bottom"] {{ border-top-width: 1px; }}
#OrTitle {{ font-family: "{f['display']}"; font-size: 24px; font-weight: 700; color: {gold}; }}
#OrTag, #OrTagline {{ font-family: "{f['lore']}"; font-size: 17px; font-style: italic; font-weight: 500; color: {dim}; }}
#OrClock {{ font-size: 15px; }}
#OrLive {{ font-size: 13px; font-weight: 600; letter-spacing: 1px; }}
#OrPill {{ color: {parch}; background: rgba(239,230,210,.06); border: 1px solid rgba(201,162,74,.35);
          border-radius: 20px; padding: 0 16px; min-height: 40px; font-size: 13px; font-weight: 500; }}
#OrPill:hover {{ border-color: {gold}; }}
#OrPill:checked {{ background: rgba(201,162,74,.22); border-color: {gold}; }}
#OrPill:focus {{ outline: none; border-color: {gold}; }}
#OrCard {{ background: rgba(20,27,46,.82); border: 1px solid rgba(201,162,74,.45); border-radius: 12px; }}
#OrRule {{ background: rgba(201,162,74,.45); min-height: 1px; max-height: 1px; }}
#OrCap {{ font-family: "{f['display']}"; font-size: 13px; letter-spacing: 1.5px; color: {gold}; }}
#OrSym {{ font-family: "{f['symbols']}", "{f.get('symbols2', '')}"; color: {gold}; }}
#OrName {{ font-family: "{f['display']}"; font-size: 26px; font-weight: 700; letter-spacing: 1.5px; }}
#OrLatin {{ font-family: "{f['latin']}"; font-size: 22px; color: {gold}; }}
#OrDt {{ font-size: 13px; color: {dim}; }}
#OrDd {{ font-size: 15px; font-weight: 500; }}
#OrLore {{ font-family: "{f['lore']}"; font-size: 18px; font-weight: 500; }}
#OrStrong {{ font-size: 15px; font-weight: 600; }}
#OrDim {{ font-size: 13px; color: {dim}; }}
#OrNote {{ font-size: 13px; color: {dim}; }}
#OrSection {{ font-family: "{f['display']}"; font-size: 22px; font-weight: 700; letter-spacing: 2.5px; color: {gold}; }}
#OrCallout {{ background: rgba(46,90,172,.18); border: 1px solid rgba(46,90,172,.5); border-radius: 8px; }}
#OrRow {{ background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 0;
         text-align: left; }}
#OrRow:hover {{ background: rgba(239,230,210,.06); }}
#OrRow:checked {{ background: rgba(200,69,45,.16); border-color: rgba(200,69,45,.7); }}
#OrRow:focus {{ outline: none; border-color: {gold}; }}
#OrRow QLabel {{ font-size: 14px; }}
#OrRow #OrDim {{ font-size: 14px; color: {dim}; }}
#OrRow #OrSym {{ font-size: 16px; }}
#OrCombo {{ min-height: 44px; padding: 0 12px; border-radius: 8px; border: 1px solid rgba(201,162,74,.55);
           background: {P['panel']}; color: {parch}; font-size: 15px; font-weight: 500; }}
#OrCombo QAbstractItemView {{ background: {P['panel']}; color: {parch}; selection-background-color: rgba(201,162,74,.3); }}
#OrSlider::groove:horizontal {{ height: 6px; border-radius: 3px; background: rgba(239,230,210,.14); }}
#OrSlider::sub-page:horizontal {{ border-radius: 3px; background: {gold}; }}
#OrSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; background: {gold};
                               border: 2px solid {P['sky']}; }}
#OrSlider:focus::handle:horizontal {{ border-color: {parch}; }}
#OrVerm {{ color: {verm}; }}
"""


def _label(text="", name="", wrap=False) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    lab.setTextFormat(Qt.PlainText if "<" not in text else Qt.RichText)
    return lab


def _tabular(lab: QLabel) -> QLabel:
    """Tabular figures for numbers, where this Qt has font features (6.7+)."""
    try:
        f = lab.font()
        f.setFeature(QFont.Tag("tnum"), 1)
        lab.setFont(f)
    except (AttributeError, TypeError):
        pass
    return lab


def _rule() -> QFrame:
    r = QFrame()
    r.setObjectName("OrRule")
    return r


def _card(padding=24, spacing=20) -> tuple[QFrame, QVBoxLayout]:
    c = QFrame()
    c.setObjectName("OrCard")
    lay = QVBoxLayout(c)
    lay.setContentsMargins(padding, padding, padding, padding)
    lay.setSpacing(spacing)
    return c, lay


def _pill(text: str, on_click) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("OrPill")
    b.setCheckable(True)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(on_click)
    return b


def _clear(lay):
    while lay.count():
        it = lay.takeAt(0)
        if it.widget():
            it.widget().deleteLater()
        elif it.layout():
            _clear(it.layout())


class _Row(QPushButton):
    """One body in "Where they stand from Earth": symbol · name · sign (℞) · distance. Selects the body."""

    def __init__(self, key: str, on_click):
        super().__init__()
        self.setObjectName("OrRow")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.key = key
        self.setFixedHeight(36)
        b = core.BODIES[key]
        self.setAccessibleName(f"Select {b.name}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 0, 8, 0)
        lay.setSpacing(12)
        sym = _label(b.symbol + core.VS, "OrSym")
        sym.setFixedWidth(18)
        sym.setAlignment(Qt.AlignCenter)
        self.sign = _label("", "")
        self.dist = _tabular(_label("", "OrDim"))
        self.dist.setMinimumWidth(78)
        self.dist.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        for w in (sym, self.sign, self.dist):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        name = _label(b.name)
        name.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay.addWidget(sym)
        lay.addWidget(name, 1)
        lay.addWidget(self.sign)
        lay.addWidget(self.dist)
        self.clicked.connect(lambda: on_click(key))

    def show_sky(self, sky: core.Sky):
        b = sky.bodies[self.key]
        self.sign.setText(f"{b['sign'].glyph} {b['sign'].name}{' ℞' if b['retrograde'] else ''}")
        self.dist.setText(f"{round(b['distanceFromEarthKm'] / 1000)}k km" if self.key == "moon"
                          else f"{b['distanceFromEarthAU']:.2f} AU")


class OrreryWorkspace(WorkspaceBase):
    COMMANDS = [("Orrery: back to now", "go_live"), ("Orrery: whole system", "set_view:whole"),
                ("Orrery: inner planets", "set_view:inner"), ("Orrery: run at 1 day per second", "set_rate:1"),
                ("Orrery: run at 1 month per second", "set_rate:30")]

    def __init__(self, shell=None):
        super().__init__(shell)
        self.state = Settings("orrery", {"view": "whole", "selected": "jupiter", "my_sign": None})
        self.offset_days = 0.0
        self.rate = 0.0          # days per second; 0 = not running
        self._last_tick = time.monotonic()
        self._wide = None
        self._bars: list[QBoxLayout] = []
        self.setObjectName("OrreryRoot")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(_qss())

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._header())

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body.setObjectName("OrBody")
        self.scroll.setWidget(body)
        bl = QVBoxLayout(body)
        bl.setContentsMargins(32, 24, 32, 24)
        bl.setSpacing(24)

        self.main = QBoxLayout(QBoxLayout.LeftToRight)
        self.main.setSpacing(24)
        col = QVBoxLayout()
        col.setSpacing(12)
        self.orrery = OrreryView()
        self.orrery.selected_changed.connect(self._on_selected)
        col.addWidget(self.orrery, 0, Qt.AlignHCenter)
        note = _label("Each planet sits in its true direction for the time shown. Orbits are evenly spaced and sizes "
                      "enlarged so every body is easy to read.", "OrNote", wrap=True)
        note.setAlignment(Qt.AlignCenter)
        col.addWidget(note)
        col.addStretch(1)
        self.main.addLayout(col, 1)
        self.side = QWidget()
        sl = QVBoxLayout(self.side)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(16)
        sl.addWidget(self._selected_card())
        sl.addWidget(self._where_card())
        sl.addStretch(1)
        self.main.addWidget(self.side)
        bl.addLayout(self.main)
        bl.addWidget(self._today_card())
        bl.addStretch(1)
        root.addWidget(self.scroll, 1)
        root.addWidget(self._footer())

        self.timer = QTimer(self, timeout=self._tick)
        self.orrery.selected = self.state.get("selected") or "jupiter"
        self.set_view(self.state.get("view") or "whole")
        self._render(force_panels=True)

    # chrome ------------------------------------------------------------
    def _bar(self, edge: str) -> tuple[QFrame, QHBoxLayout, QHBoxLayout]:
        """A header or footer bar in two halves that sit side by side, or stack when the window is narrow."""
        bar = QFrame()
        bar.setObjectName("OrBar")
        bar.setProperty("edge", edge)
        outer = QBoxLayout(QBoxLayout.LeftToRight, bar)
        outer.setContentsMargins(32, 14, 32, 14)
        outer.setSpacing(16)
        a, b = QHBoxLayout(), QHBoxLayout()
        a.setSpacing(16)
        b.setSpacing(16)
        outer.addLayout(a)
        outer.addLayout(b, 1)
        self._bars.append(outer)
        return bar, a, b

    def _header(self):
        bar, lay, right = self._bar("top")
        title = _label("GILDED ORRERY", "OrTitle")
        f = title.font()
        f.setLetterSpacing(QFont.PercentageSpacing, 112)
        title.setFont(f)
        lay.addWidget(title)
        self.tagline = _label("the heavens, as they stand", "OrTag")
        lay.addWidget(self.tagline)
        lay.addSpacing(16)
        self.view_btns = {"whole": _pill("Whole system", lambda: self.set_view("whole")),
                          "inner": _pill("Inner planets", lambda: self.set_view("inner"))}
        for b in self.view_btns.values():
            lay.addWidget(b)
        lay.addStretch(1)
        right.addStretch(1)
        self.clock = _tabular(_label("", "OrClock"))
        self.live = _label("", "OrLive")
        self.live.setTextFormat(Qt.RichText)
        right.addWidget(self.clock)
        right.addSpacing(8)
        right.addWidget(self.live)
        return bar

    def _footer(self):
        bar, lay, right = self._bar("bottom")
        self.rate_btns = {0: _pill("Now", self.go_live), 1: _pill("1 day / second", lambda: self.set_rate(1)),
                          30: _pill("1 month / second", lambda: self.set_rate(30))}
        for b in self.rate_btns.values():
            lay.addWidget(b)
        lay.addStretch(1)
        lay = right
        lay.addWidget(_label("10 years back", "OrDim"))
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setObjectName("OrSlider")
        self.slider.setRange(-RANGE_DAYS, RANGE_DAYS)
        self.slider.setMinimumHeight(40)
        self.slider.setAccessibleName("Move through time")
        self.slider.valueChanged.connect(self._scrubbed)
        lay.addWidget(self.slider, 1)
        lay.addWidget(_label("10 years ahead", "OrDim"))
        lay.addSpacing(16)
        self.offset_label = _tabular(_label("", "OrClock"))
        self.offset_label.setMinimumWidth(170)
        self.offset_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(self.offset_label)
        return bar

    # side panels -------------------------------------------------------
    def _selected_card(self):
        card, lay = _card()
        top = QHBoxLayout()
        top.setSpacing(20)
        self.sel_img = QLabel()
        self.sel_img.setFixedSize(112, 112)
        top.addWidget(self.sel_img)
        names = QVBoxLayout()
        names.setSpacing(2)
        self.sel_sym = _label("", "OrSym")
        self.sel_sym.setStyleSheet("font-size: 22px;")
        self.sel_name = _label("", "OrName")
        self.sel_latin = _label("", "OrLatin")
        names.addStretch(1)
        for w in (self.sel_sym, self.sel_name, self.sel_latin):
            names.addWidget(w)
        names.addStretch(1)
        top.addLayout(names, 1)
        lay.addLayout(top)
        lay.addWidget(_rule())
        self.sel_rows = QGridLayout()
        self.sel_rows.setHorizontalSpacing(16)
        self.sel_rows.setVerticalSpacing(12)
        self.sel_rows.setColumnStretch(0, 1)
        lay.addLayout(self.sel_rows)
        lay.addWidget(_rule())
        lore = QVBoxLayout()
        lore.setSpacing(6)
        cap = _label("IN THE OLD LORE", "OrCap")
        cap.setStyleSheet("font-size: 12px;")
        lore.addWidget(cap)
        self.sel_lore = _label("", "OrLore", wrap=True)
        lore.addWidget(self.sel_lore)
        lay.addLayout(lore)
        return card

    def _where_card(self):
        card, lay = _card(16, 4)
        cap = _label("WHERE THEY STAND FROM EARTH", "OrCap")
        cap.setContentsMargins(8, 8, 8, 8)
        lay.addWidget(cap)
        self.rows = {k: _Row(k, self._select) for k in LIST_ORDER}
        for r in self.rows.values():
            lay.addWidget(r)
        return card

    def _today_card(self):
        card, lay = _card(24, 20)
        head = QHBoxLayout()
        head.setSpacing(16)
        sec = _label("TODAY'S SKY", "OrSection")
        head.addWidget(sec)
        head.addWidget(_label("the day's horoscope, read from where the heavens stand", "OrTagline"))
        head.addStretch(1)
        lay.addLayout(head)
        self.cols = QBoxLayout(QBoxLayout.LeftToRight)
        self.cols.setSpacing(24)

        c1 = QVBoxLayout()
        c1.setSpacing(12)
        c1.addWidget(_label("THE LIGHTS", "OrCap"))
        self.sun_line, self.sun_lore = _label("", "OrStrong", True), _label("", "OrLore", True)
        self.moon_line, self.moon_lore = _label("", "OrStrong", True), _label("", "OrLore", True)
        for w in (self.sun_line, self.sun_lore):
            c1.addWidget(w)
        c1.addSpacing(6)
        for w in (self.moon_line, self.moon_lore):
            c1.addWidget(w)
        call = QFrame()
        call.setObjectName("OrCallout")
        cl = QVBoxLayout(call)
        cl.setContentsMargins(12, 10, 12, 10)
        self.retro = _label("", "", True)
        self.retro.setStyleSheet("font-size: 14px;")
        cl.addWidget(self.retro)
        c1.addSpacing(6)
        c1.addWidget(call)
        c1.addStretch(1)

        c2 = QVBoxLayout()
        c2.setSpacing(12)
        c2.addWidget(_label("ALIGNMENTS IN FORCE", "OrCap"))
        self.aspects = QVBoxLayout()
        self.aspects.setSpacing(14)
        c2.addLayout(self.aspects)
        c2.addStretch(1)

        c3 = QVBoxLayout()
        c3.setSpacing(12)
        c3.addWidget(_label("YOUR READING", "OrCap"))
        c3.addWidget(_label("Your sign", "OrDim"))
        self.sign_box = QComboBox()
        self.sign_box.setObjectName("OrCombo")
        self.sign_box.setAccessibleName("Your sign")
        self.sign_box.addItem("Choose your sign", None)
        for sg in core.SIGNS:
            self.sign_box.addItem(sg.name, sg.index)
        my = self.state.get("my_sign")
        self.sign_box.setCurrentIndex(0 if my is None else int(my) + 1)
        self.sign_box.currentIndexChanged.connect(self._sign_changed)
        c3.addWidget(self.sign_box)
        self.reading = QVBoxLayout()
        self.reading.setSpacing(12)
        c3.addLayout(self.reading)
        c3.addStretch(1)

        for c, stretch in ((c1, 10), (c2, 13), (c3, 10)):
            self.cols.addLayout(c, stretch)
        lay.addLayout(self.cols)
        lay.addWidget(_label(core.DISCLAIMER, "OrDim", wrap=True))
        return card

    # time ------------------------------------------------------------------
    def now_ms(self) -> float:
        return time.time() * 1000 + self.offset_days * DAY_MS

    def go_live(self):
        self.offset_days, self.rate = 0.0, 0.0
        self._sync_slider()
        self._start_timer()
        self._render()

    def set_rate(self, rate):
        self.rate = float(rate)
        self._last_tick = time.monotonic()
        self._start_timer()
        self._render()

    def _scrubbed(self, v: int):
        if self._syncing:
            return
        self.offset_days, self.rate = float(v), 0.0
        self._start_timer()
        self._render()

    _syncing = False

    def _sync_slider(self):
        self._syncing = True
        self.slider.setValue(round(max(-RANGE_DAYS, min(RANGE_DAYS, self.offset_days))))
        self._syncing = False

    def _start_timer(self):
        # Running: about 30 frames a second, so fast-forward is smooth. Otherwise the clock ticks once a second.
        self.timer.start(33 if self.rate else 1000)

    def _tick(self):
        now = time.monotonic()
        if self.rate:
            self.offset_days += self.rate * (now - self._last_tick)
            if abs(self.offset_days) >= RANGE_DAYS:  # the maths is valid 1800-2050: stop at the scrubber's ends
                self.offset_days = max(-RANGE_DAYS, min(RANGE_DAYS, self.offset_days))
                self.rate = 0.0
                self._start_timer()
            self._sync_slider()
        self._last_tick = now
        self._render()

    # views -----------------------------------------------------------------
    def set_view(self, view: str):
        view = "inner" if view == "inner" else "whole"
        self.state.set("view", view)
        self.orrery.set_view(view)
        for k, b in self.view_btns.items():
            b.setChecked(k == view)

    def _select(self, key: str):
        self.orrery.select(key)

    def _on_selected(self, key: str):
        self.state.set("selected", key)
        self._render(force_panels=True)

    def _sign_changed(self, _i):
        self.state.set("my_sign", self.sign_box.currentData())
        self._render(force_panels=True)

    # rendering -------------------------------------------------------------
    _last_panel = 0.0

    def _render(self, force_panels: bool = False):
        ms = self.now_ms()
        self.orrery.set_time(ms)
        sky = self.orrery.sky
        live = self.offset_days == 0 and not self.rate
        self.clock.setText(datetime.fromtimestamp(ms / 1000).strftime("%a %d %b %Y, %H:%M:%S"))
        gold, dim = P["gold"], P["parchmentDim"]
        state = "LIVE" if live else "RUNNING" if self.rate else "PAUSED IN TIME"
        col = gold if live or self.rate else dim
        self.live.setText(f"<span style='color:{col}'>●&nbsp;&nbsp;{state}</span>")
        for r, b in self.rate_btns.items():
            b.setChecked(live if r == 0 else self.rate == r)
        d = round(self.offset_days)
        self.offset_label.setText("Showing now" if d == 0 else f"{'+' if d > 0 else '−'}{abs(d):,} days from now")
        # Text panels: at most 4 times a second while running, so fast-forward stays smooth.
        t = time.monotonic()
        if force_panels or not self.rate or t - self._last_panel > 0.25:
            self._last_panel = t
            self._render_panels(sky)

    def _render_panels(self, sky: core.Sky):
        key = self.orrery.selected or "jupiter"
        b = core.BODIES[key]
        dpr = self.devicePixelRatioF()
        pm = QPixmap(sprite(b.sprite, round(112 * dpr)))
        pm.setDevicePixelRatio(dpr)
        self.sel_img.setPixmap(pm)
        self.sel_sym.setText(b.symbol + core.VS)
        self.sel_name.setText(b.name)
        self.sel_latin.setText(b.latin)
        self.sel_lore.setText(b.lore)
        _clear(self.sel_rows)
        for i, (lab, val) in enumerate(core.info_rows(sky, key)):
            dd = _tabular(_label(val, "OrDd"))
            dd.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.sel_rows.addWidget(_label(lab, "OrDt"), i, 0)
            self.sel_rows.addWidget(dd, i, 1)
        for k, r in self.rows.items():
            r.show_sky(sky)
            r.setChecked(k == key)

        h = core.horoscope(sky, self.state.get("my_sign"))
        self.sun_line.setText(f"{h.sun['sign'].glyph} {h.sun['line']}")
        self.sun_lore.setText(h.sun["lore"])
        self.moon_line.setText(f"{h.moon['sign'].glyph} {h.moon['line']}")
        self.moon_lore.setText(h.moon["lore"])
        self.retro.setText(h.retro_line)
        _clear(self.aspects)
        if not h.top_aspects:
            self.aspects.addWidget(_label("No close alignments today: the planets keep to themselves.", "OrLore", True))
        for a in h.top_aspects:
            row = QHBoxLayout()
            row.setSpacing(12)
            g = _label(a.glyphs, "OrSym")
            g.setFixedWidth(40)
            g.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            g.setStyleSheet("font-size: 17px; padding-top: 1px;")
            row.addWidget(g)
            txt = QVBoxLayout()
            txt.setSpacing(2)
            top = QHBoxLayout()
            top.setSpacing(12)
            top.addWidget(_label(a.title, "OrStrong"))
            top.addWidget(_tabular(_label(f"{a.orb:.1f}° from exact", "OrDim")))
            top.addStretch(1)
            txt.addLayout(top)
            txt.addWidget(_label(a.text, "OrLore", True))
            row.addLayout(txt, 1)
            self.aspects.addLayout(row)
        _clear(self.reading)
        if h.reading:
            for line in h.reading:
                self.reading.addWidget(_label(line, "OrLore", True))
        else:
            self.reading.addWidget(_label("Choose your sign to see how today's sky falls on it.", "OrLore", True))

    # responsive layout -----------------------------------------------------
    def resizeEvent(self, e):
        super().resizeEvent(e)
        w = self.width() - 64 - 14  # body margins and the scroll bar
        wide = w >= 1060
        if wide != self._wide:
            self._wide = wide
            self.main.setDirection(QBoxLayout.LeftToRight if wide else QBoxLayout.TopToBottom)
            self.cols.setDirection(QBoxLayout.LeftToRight if w >= 900 else QBoxLayout.TopToBottom)
            self.side.setFixedWidth(400) if wide else self.side.setMaximumWidth(16777215)
            if not wide:
                self.side.setMinimumWidth(0)
        roomy = self.width() >= 1250
        for bar in self._bars:
            bar.setDirection(QBoxLayout.LeftToRight if roomy else QBoxLayout.TopToBottom)
        self.tagline.setVisible(self.width() >= 980)
        side = min(900, w - (424 if wide else 0))
        self.orrery.setFixedSize(max(320, side), max(320, side))
        self.cols.setDirection(QBoxLayout.LeftToRight if w >= 900 else QBoxLayout.TopToBottom)

    # workspace hooks -------------------------------------------------------
    def activated(self):
        self._last_tick = time.monotonic()
        self._start_timer()
        self._render()

    def deactivated(self):
        self.timer.stop()

    def shutdown(self):
        self.timer.stop()
