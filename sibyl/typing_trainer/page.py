"""Typing workspace: adaptive lessons, a 60-second sprint, Keyfall, sentences and a progress view."""
from __future__ import annotations

import random
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QStackedWidget, QWidget

from sibyl.core import theme, ui
from sibyl.core.store import Settings
from sibyl.shell.base import WorkspaceBase
from sibyl.typing_trainer import engine

ROWS = ["`1234567890-=", "qwertyuiop[]", "asdfghjkl;'", "zxcvbnm,./"]
ROW_OFFSET = [0, 0.5, 0.75, 1.25]
FINGER_COLOURS = {"left pinky": "#E7699A", "left ring": "#E9A23B", "left middle": "#3FC98A", "left index": "#4C9AF0",
                  "right index": "#8B7CF6", "right middle": "#2BB8A6", "right ring": "#E8B04A",
                  "right pinky": "#F06A6A", "thumbs": "#A1A9BA"}


class KeyboardView(QWidget):
    """An on-screen keyboard: shows the next key and its finger, or a per-key accuracy heatmap."""

    def __init__(self):
        super().__init__()
        self.next_key = ""
        self.heat: dict[str, engine.KeyStat] | None = None
        self.unlocked = ""
        self.setMinimumHeight(170)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def set_next(self, ch: str):
        self.next_key = (ch or "").lower()
        self.update()

    def paintEvent(self, _):
        t = theme.tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        units = 15.0
        key = min(self.width() / units, (self.height() - 10) / 5.2)
        x0 = (self.width() - key * units) / 2
        font = QFont(self.font())
        font.setPointSizeF(max(7, key * 0.26))
        p.setFont(font)
        for r, row in enumerate(ROWS):
            for i, ch in enumerate(row):
                rect = QRectF(x0 + (ROW_OFFSET[r] + i) * key + 2, r * key + 2, key - 4, key - 4)
                self._key(p, rect, ch, t)
        space = QRectF(x0 + 4 * key + 2, 4 * key + 2, 6 * key - 4, key - 4)
        self._key(p, space, " ", t, caption="space")
        p.end()

    def _key(self, p, rect, ch, t, caption=None):
        finger = engine.finger_for(ch)
        fill = QColor(t.surface2)
        border = QColor(t.border)
        text = QColor(t.muted)
        if self.heat is not None:
            st = self.heat.get(ch)
            if st and st.hits + st.misses >= 3:
                acc = st.accuracy
                c = QColor(t.good) if acc >= 0.97 else QColor(t.warn) if acc >= 0.9 else QColor(t.bad)
                c.setAlpha(int(60 + 150 * min(1, (st.hits + st.misses) / 40)))
                fill = c
                text = QColor(t.text)
        else:
            if finger:
                c = QColor(FINGER_COLOURS[finger])
                c.setAlpha(28)
                fill = c
            if self.unlocked and ch.strip() and ch not in self.unlocked:
                text = QColor(t.faint)
            if ch == self.next_key:
                fill = QColor(FINGER_COLOURS.get(finger, t.accent))
                text = QColor("#0E1015")
                border = fill
        p.setPen(QPen(border, 1))
        p.setBrush(fill)
        p.drawRoundedRect(rect, 6, 6)
        p.setPen(text)
        p.drawText(rect, Qt.AlignCenter, caption or ch.upper())
        if ch in "fj":
            p.drawLine(QPointF(rect.center().x() - 4, rect.bottom() - 6), QPointF(rect.center().x() + 4, rect.bottom() - 6))


class TextView(QWidget):
    """Shows the drill text: typed characters dimmed, mistakes marked, the next character highlighted."""

    def __init__(self):
        super().__init__()
        self.drill: engine.Drill | None = None
        self.setMinimumHeight(120)
        self.flash = False

    def set_drill(self, d):
        self.drill = d
        self.update()

    def paintEvent(self, _):
        if not self.drill:
            return
        t = theme.tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        f = QFont(theme.mono_font_family())
        f.setPointSize(20)
        p.setFont(f)
        fm = p.fontMetrics()
        cw = fm.horizontalAdvance("M")
        lh = fm.height() + 10
        per_line = max(10, int((self.width() - 20) // cw))
        text = self.drill.target
        # wrap on spaces
        lines, start = [], 0
        while start < len(text):
            end = min(len(text), start + per_line)
            if end < len(text):
                sp = text.rfind(" ", start, end)
                if sp > start:
                    end = sp + 1
            lines.append((start, text[start:end]))
            start = end
        cur_line = next((i for i, (s, l) in enumerate(lines) if s <= self.drill.pos < s + len(l)), len(lines) - 1)
        first = max(0, cur_line - 1)
        y = 10 + fm.ascent()
        for li in range(first, min(len(lines), first + 3)):
            s, l = lines[li]
            x = 10
            for j, ch in enumerate(l):
                idx = s + j
                if idx < self.drill.pos:
                    col = QColor(t.bad) if idx in self.drill.error_at_pos else QColor(t.faint)
                elif idx == self.drill.pos:
                    r = QRectF(x - 1, y - fm.ascent() - 2, cw + 2, fm.height() + 4)
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(t.bad if self.flash else t.accent).lighter(100))
                    p.setOpacity(0.35)
                    p.drawRoundedRect(r, 4, 4)
                    p.setOpacity(1)
                    col = QColor(t.text)
                else:
                    col = QColor(t.text)
                p.setPen(col)
                p.drawText(QPointF(x, y), "·" if (ch == " " and idx == self.drill.pos) else ch)
                x += cw
            y += lh
        p.end()


class KeyfallView(QWidget):
    def __init__(self):
        super().__init__()
        self.game: engine.Keyfall | None = None
        self.setMinimumHeight(320)

    def paintEvent(self, _):
        t = theme.tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(t.border)))
        p.setBrush(QColor(t.surface))
        p.drawRoundedRect(r, 12, 12)
        g = self.game
        if not g:
            p.end()
            return
        danger = QColor(t.bad)
        danger.setAlpha(40)
        p.fillRect(QRectF(r.left() + 1, r.bottom() - 26, r.width() - 2, 25), danger)
        f = QFont(theme.mono_font_family())
        f.setPointSize(16)
        p.setFont(f)
        fm = p.fontMetrics()
        for fl in g.fallers:
            x = r.left() + fl.x * (r.width() - 140)
            y = r.top() + 20 + fl.y * (r.height() - 50)
            pill = QRectF(x - 8, y - fm.ascent() - 4, fm.horizontalAdvance(fl.word) + 16, fm.height() + 8)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t.surface2) if fl is not g.active else QColor(t.accent).darker(250))
            p.drawRoundedRect(pill, 8, 8)
            p.setPen(QColor(t.accent))
            p.drawText(QPointF(x, y), fl.word[: fl.typed])
            p.setPen(QColor(t.text))
            p.drawText(QPointF(x + fm.horizontalAdvance(fl.word[: fl.typed]), y), fl.word[fl.typed:])
        if g.over:
            p.setPen(QColor(t.text))
            big = QFont(self.font())
            big.setPointSize(22)
            big.setBold(True)
            p.setFont(big)
            p.drawText(r, Qt.AlignCenter, f"Round over · {g.score} points\nPress Enter to play again")
        p.end()


class HistoryChart(QWidget):
    def __init__(self):
        super().__init__()
        self.points: list[float] = []
        self.setMinimumHeight(180)

    def paintEvent(self, _):
        t = theme.tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(40, 10, -10, -24)
        p.setPen(QColor(t.faint))
        if len(self.points) < 2:
            p.drawText(self.rect(), Qt.AlignCenter, "Finish a few rounds to see your progress here.")
            p.end()
            return
        hi = max(10.0, max(self.points) * 1.15)
        for frac in (0, 0.5, 1):
            y = r.bottom() - frac * r.height()
            p.setPen(QPen(QColor(t.border), 1, Qt.DashLine))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(QColor(t.faint))
            p.drawText(QRectF(0, y - 8, 36, 16), Qt.AlignRight | Qt.AlignVCenter, f"{hi * frac:.0f}")
        path = QPainterPath()
        n = len(self.points)
        for i, v in enumerate(self.points):
            pt = QPointF(r.left() + i * r.width() / (n - 1), r.bottom() - v / hi * r.height())
            path.moveTo(pt) if i == 0 else path.lineTo(pt)
        p.setPen(QPen(QColor(t.accent), 2.2))
        p.drawPath(path)
        p.setPen(QColor(t.faint))
        p.drawText(QRectF(r.left(), r.bottom() + 4, r.width(), 18), Qt.AlignCenter, f"Words per minute, last {n} rounds")
        p.end()


class TypingArea(QWidget):
    """Focusable container that forwards printable keys to the workspace."""
    typed = Signal(str)
    special = Signal(int)

    def __init__(self):
        super().__init__()
        self.setFocusPolicy(Qt.StrongFocus)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Escape, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Tab):
            self.special.emit(e.key())
            return
        if e.text() and e.text().isprintable() and not (e.modifiers() & (Qt.ControlModifier | Qt.AltModifier)):
            self.typed.emit(e.text())
            return
        super().keyPressEvent(e)

    def focusNextPrevChild(self, nxt):
        return False


MODES = [("lessons", "Lessons"), ("sprint", "60-second sprint"), ("keyfall", "Keyfall"), ("sentences", "Sentences"),
         ("progress", "Progress")]
DESCRIPTIONS = {
    "lessons": "Start with F and J. New letters unlock when every letter you know is accurate and quick. "
               "Your weakest letters get extra practice.",
    "sprint": "Type as many words as you can in 60 seconds. Mistakes must be fixed before you move on.",
    "keyfall": "Type each falling word before it lands. Four missed words end the round. It speeds up as you go.",
    "sentences": "Real sentences with capitals and punctuation, for everyday writing.",
    "progress": "Your speed over time, best scores and the keys that need work.",
}


class TypingWorkspace(WorkspaceBase):
    COMMANDS = [("Typing lessons", "set_mode:lessons"), ("Typing sprint", "set_mode:sprint"),
                ("Keyfall typing game", "set_mode:keyfall"), ("Typing sentences", "set_mode:sentences"),
                ("Typing progress", "set_mode:progress")]

    def __init__(self, shell=None):
        super().__init__(shell)
        self.store = Settings("typing", {"unlocked": 2, "keys": {}, "history": [], "best": {}})
        self.rng = random.Random()
        self.key_stats = {k: engine.KeyStat(**v) for k, v in self.store.get("keys").items()}
        self.lessons = engine.Lessons(self.store.get("unlocked"))

        page = ui.Page("Typing", "Touch typing practice with finger guidance.")
        self.setLayout(ui.vbox(page))
        self.mode = ui.Segmented(MODES, "lessons")
        self.mode.changed.connect(self.set_mode)
        page.header.add(self.mode)

        self.desc = ui.label("", "Muted", wrap=True)
        page.add(self.desc)
        tiles = ui.hbox()
        self.t_wpm, self.t_acc = ui.StatTile("Speed", "0", "words per minute"), ui.StatTile("Accuracy", "100%")
        self.t_time, self.t_best = ui.StatTile("Time", "0:00"), ui.StatTile("Best", "—")
        for tile in (self.t_wpm, self.t_acc, self.t_time, self.t_best):
            tiles.addWidget(tile)
        page.add(tiles)

        self.area = TypingArea()
        self.area.typed.connect(self.on_type)
        self.area.special.connect(self.on_special)
        area_lay = ui.vbox(spacing=12)
        self.area.setLayout(area_lay)
        self.stack = QStackedWidget()
        self.text_view = TextView()
        self.fall_view = KeyfallView()
        prog = QWidget()
        self.history = HistoryChart()
        self.heat = KeyboardView()
        self.best_label = ui.label("", "Muted", wrap=True)
        reset = ui.button("Reset lessons and statistics", "trash", self.reset_stats, danger=True)
        prog.setLayout(ui.vbox(ui.Card("Speed").add(self.history),
                               ui.Card("Key accuracy", "Green is accurate, amber needs care, red needs practice.")
                               .add(self.heat), ui.hbox(self.best_label, "stretch", reset)))
        text_card = ui.Card()
        text_card.add(self.text_view)
        self.stack.addWidget(text_card)
        self.stack.addWidget(self.fall_view)
        self.stack.addWidget(prog)
        self.finger = ui.label("", "SectionTitle")
        self.hint = ui.label("Click here and start typing. Esc stops, Enter starts again.", "Faint")
        self.keyboard = KeyboardView()
        area_lay.addWidget(self.stack, 1)
        area_lay.addLayout(ui.hbox(self.finger, "stretch", self.hint))
        area_lay.addWidget(self.keyboard)
        page.add(self.area, stretch=1)

        self.timer = QTimer(self, interval=33, timeout=self._tick)
        self.last_tick = time.monotonic()
        self.drill: engine.Drill | None = None
        self.game: engine.Keyfall | None = None
        self.sprint_end: float | None = None
        self.set_mode("lessons")

    # ---------------------------------------------------------------- modes
    def set_mode(self, mode):
        self.mode.set_value(mode)
        self.current_mode = mode
        self.desc.setText(DESCRIPTIONS[mode])
        self.game = None
        self.sprint_end = None
        if mode == "progress":
            self.stack.setCurrentIndex(2)
            self.keyboard.hide()
            self.finger.hide()
            self.hint.hide()
            self._show_progress()
            self.timer.stop()
            return
        self.keyboard.show()
        self.finger.show()
        self.hint.show()
        if mode == "keyfall":
            self.stack.setCurrentIndex(1)
            self.game = engine.Keyfall(self.rng)
            self.fall_view.game = self.game
            self.keyboard.unlocked = ""
            self.keyboard.set_next("")
            self.finger.setText("")
        else:
            self.stack.setCurrentIndex(0)
            self.new_drill()
        best = self.store.get("best").get(mode)
        self.t_best.set(f"{best:.0f}" if best else "—", "points" if mode == "keyfall" else "wpm")
        self.timer.start()
        self.area.setFocus()

    def new_drill(self):
        mode = self.current_mode
        if mode == "lessons":
            text = self.lessons.text(self.key_stats, self.rng)
            self.keyboard.unlocked = self.lessons.letters + " "
            self.desc.setText(DESCRIPTIONS["lessons"] + f"  Letters unlocked: {self.lessons.letters.upper()}"
                              f"  ·  Practising: {self.lessons.weakest(self.key_stats).upper()}")
        elif mode == "sprint":
            text = engine.sprint_text(self.rng)
            self.keyboard.unlocked = ""
        else:
            text = " ".join(self.rng.sample(engine.SENTENCES, 3))
            self.keyboard.unlocked = ""
        self.drill = engine.Drill(text)
        self.text_view.set_drill(self.drill)
        self._update_guidance()

    def _update_guidance(self):
        if self.drill:
            ch = self.drill.expected
            self.keyboard.set_next(ch)
            f = engine.finger_for(ch)
            self.finger.setText(f"Next: {'Space' if ch == ' ' else ch}  ·  {f.capitalize()}" if f else
                                (f"Next: {ch}" if ch else ""))

    # ---------------------------------------------------------------- input
    def on_type(self, ch):
        if self.current_mode == "progress":
            return
        if self.game:
            self.game.type(ch)
            self.fall_view.update()
            return
        if not self.drill or self.drill.done:
            return
        if self.current_mode == "sprint" and self.sprint_end is None:
            self.sprint_end = time.monotonic() + 60
        res = self.drill.type(ch)
        self.text_view.flash = res == "error"
        self.text_view.update()
        self._update_guidance()
        if res == "done":
            if self.current_mode == "sprint":
                self.drill.target += " " + engine.sprint_text(self.rng)  # keep going until time runs out
                self.drill.finished = None
            else:
                self.finish_round()

    def on_special(self, key):
        if key == Qt.Key_Escape:
            self.timer.stop()
            if self.drill and self.drill.started and not self.drill.done:
                self.finish_round(partial=True)
        elif key in (Qt.Key_Return, Qt.Key_Enter):
            self.set_mode(self.current_mode)

    def _tick(self):
        now = time.monotonic()
        dt, self.last_tick = now - self.last_tick, now
        if self.game:
            self.game.tick(min(dt, 0.1))
            self.fall_view.update()
            self.t_wpm.set(str(self.game.score), "points")
            self.t_acc.set(f"{(1 - self.game.errors / max(1, self.game.keystrokes)) * 100:.0f}%",
                           f"{engine.Keyfall.LIVES - self.game.missed} lives left")
            self.t_time.set(f"Level {self.game.level}", f"{self.game.cleared} words cleared")
            if self.game.over:
                self.timer.stop()
                self._record("keyfall", self.game.score, 1 - self.game.errors / max(1, self.game.keystrokes))
            return
        if self.drill:
            self.t_wpm.set(f"{self.drill.wpm():.0f}", "words per minute")
            self.t_acc.set(f"{self.drill.accuracy() * 100:.0f}%", f"{self.drill.errors} mistakes")
            if self.sprint_end:
                left = max(0, self.sprint_end - now)
                self.t_time.set(f"0:{int(left):02d}", "left")
                if left <= 0:
                    self.drill.finished = now
                    self.finish_round()
            else:
                e = int(self.drill.elapsed())
                self.t_time.set(f"{e // 60}:{e % 60:02d}")

    def finish_round(self, partial=False):
        d = self.drill
        if not d:
            return
        for k, st in d.key_stats.items():
            agg = self.key_stats.setdefault(k, engine.KeyStat())
            agg.hits += st.hits
            agg.misses += st.misses
            agg.total_ms += st.total_ms
        self.store.data["keys"] = {k: vars(v) for k, v in self.key_stats.items()}
        if not partial and d.pos >= 10:
            self._record(self.current_mode, d.wpm(), d.accuracy())
        if self.current_mode == "lessons" and self.lessons.ready_for_next(self.key_stats):
            self.lessons.unlocked += 1
            self.store.data["unlocked"] = self.lessons.unlocked
            new = engine.LESSON_ORDER[self.lessons.unlocked - 1]
            ui.toast(f"New letter unlocked: {new.upper()}")
        self.store.save()
        if not partial:
            self.sprint_end = None
            self.new_drill()

    def _record(self, mode, value, acc):
        hist = self.store.get("history")
        hist.append({"mode": mode, "value": round(value, 1), "acc": round(acc, 3), "t": int(time.time())})
        self.store.data["history"] = hist[-500:]
        best = self.store.get("best")
        if value > best.get(mode, 0):
            best[mode] = value
            self.store.data["best"] = best
            ui.toast(f"New best: {value:.0f} {'points' if mode == 'keyfall' else 'wpm'}")
            self.t_best.set(f"{value:.0f}")
        self.store.save()

    def _show_progress(self):
        hist = [h for h in self.store.get("history") if h["mode"] != "keyfall"]
        self.history.points = [h["value"] for h in hist[-60:]]
        self.history.update()
        self.heat.heat = self.key_stats
        self.heat.update()
        best = self.store.get("best")
        names = dict(MODES)
        self.best_label.setText("Best: " + (" · ".join(f"{names[m]} {v:.0f}" for m, v in best.items()) or "none yet") +
                                f"  ·  Lesson letters unlocked: {self.lessons.unlocked} of {len(engine.LESSON_ORDER)}")

    def reset_stats(self):
        from sibyl.shell.window import ask
        if ask(self, "Reset typing progress", "Forget unlocked letters, key statistics, history and best scores?",
               "Reset"):
            self.store.data = {}
            self.store.save()
            self.key_stats = {}
            self.lessons = engine.Lessons()
            self._show_progress()

    def activated(self):
        self.area.setFocus()

    def deactivated(self):
        self.timer.stop()
        if self.drill and self.drill.started and not self.drill.done:
            self.finish_round(partial=True)

