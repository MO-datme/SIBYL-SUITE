"""Home: the daily dashboard."""
from __future__ import annotations

import hashlib
import html
import secrets
import time
from datetime import date, datetime

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import QGridLayout, QSizePolicy

from sibyl.core import ui
from sibyl.core.store import Settings
from sibyl.core.worker import run_async
from sibyl.home import content
from sibyl.home.marble_archive import PlateVault
from sibyl.home.widgets import RuneStone, Sparkline, TarotCard
from sibyl.orrery import core as sky_core
from sibyl.orrery.widgets import MoonGlyph, OrreryView
from sibyl.shell import registry
from sibyl.shell.base import WorkspaceBase


def daily_index(n: int, salt: str, day: date | None = None) -> int:
    d = (day or date.today()).isoformat()
    return int(hashlib.sha256(f"{salt}:{d}".encode()).hexdigest(), 16) % n


def _hold_height(label, text: str, lines: int) -> None:
    """Give a wrapped label at least `lines` lines, or more if `text` needs them at its current width.

    Called with the final reading before an animation starts, so the space is there when the text lands.
    """
    need = label.fontMetrics().lineSpacing() * lines + 4
    if text and label.width() > 50:
        old = label.text()
        label.setText(text)
        need = max(need, label.heightForWidth(label.width()))
        label.setText(old)
    label.setMinimumHeight(need)


class _DeskVault(PlateVault):
    """The Plate Vault sized for the desk band: it asks for less height than its own 520 px so the band stays compact,
    then grows to fill whatever height the markets, forecast and jump-to cards beside it take."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setMinimumSize(200, 240)  # the vault's own 360 px floor left a gap under Jump to

    def sizeHint(self):
        return QSize(300, 300)


class HomeWorkspace(WorkspaceBase):
    COMMANDS = [("Draw tarot cards", "draw_tarot"), ("Cast runes", "cast_runes"),
                ("Say the word of the day", "speak"), ("Another Latin word", "next_word"),
                ("Next marble statue", "next_sculpture"), ("Pause or play the statue", "toggle_sculpture")]

    def __init__(self, shell=None):
        super().__init__(shell)
        self.state = Settings("home", {"ecclesiastical": False, "draws": {}, "sculpture_playing": True})
        self.page = ui.Page(self._greeting(), datetime.now().strftime("%A %d %B %Y"), scroll=True)
        self.setLayout(ui.vbox(self.page))
        self.page.header.add(ui.button("Customise", "settings", lambda: shell.open_workspace("settings"), flat=True))

        # Three equal columns in three labelled bands, each with the wide content on the left and the picture on the
        # right: Today (word, saying | sky), Readings (tarot | runes), Your desk (markets, forecast, jump to | statues).
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(16)
        self.sections = []
        grid.addWidget(self._section("Today"), 0, 0, 1, 3)
        grid.addWidget(self._word_card(), 1, 0, 1, 2)
        grid.addWidget(self._saying_card(), 2, 0, 1, 2)
        grid.addWidget(self._sky_card(), 1, 2, 2, 1)
        grid.addWidget(self._section("Readings"), 3, 0, 1, 3)
        grid.addWidget(self._tarot_card(), 4, 0, 1, 2)
        grid.addWidget(self._rune_card(), 4, 2)
        grid.addWidget(self._section("Your desk"), 5, 0, 1, 3)
        grid.addWidget(self._markets_card(), 6, 0)
        grid.addWidget(self._forecast_card(), 6, 1)
        grid.addWidget(self._launch_card(), 7, 0, 1, 2)
        grid.addWidget(self._gallery_card(), 6, 2, 2, 1)
        for c in range(3):
            grid.setColumnStretch(c, 1)
        self.page.add(grid)
        self.page.add("stretch")
        self.clock = QTimer(self, interval=60_000, timeout=self._tick)
        self.clock.start()
        self._restore_draws()

    def _section(self, title: str):
        """A small capitalised band heading, like the sidebar's groups, so the page reads in three parts."""
        lab = ui.label(title.upper(), "BandTitle")
        self.sections.append(title)
        return lab

    def _greeting(self) -> str:
        h = datetime.now().hour
        return "Good morning" if h < 12 else "Good afternoon" if h < 18 else "Good evening"

    def _tick(self):
        self._show_sky()
        self.page.header.title.setText(self._greeting())
        self.page.header.subtitle.setText(datetime.now().strftime("%A %d %B %Y"))

    # word of the day ---------------------------------------------------
    def _word_card(self):
        card = ui.Card("Word of the day")
        self.word_i = daily_index(len(content.LATIN), "latin")
        self.word = ui.label("", "Huge")
        self.word_pos = ui.Badge("", "accent")
        self.ipa = ui.label("", "Muted")
        self.meaning = ui.label("", "SectionTitle", wrap=True)
        self.example = ui.label("", "Muted", wrap=True)
        self.pron = ui.Segmented([("classical", "Classical"), ("church", "Church Latin")],
                                 "church" if self.state.get("ecclesiastical") else "classical")
        self.pron.changed.connect(lambda v: (self.state.set("ecclesiastical", v == "church"), self._show_word()))
        speak = ui.button("Say it", "speak", self.speak, tip="Uses your system's text-to-speech voice")
        another = ui.button("Another word", "refresh", self.next_word, flat=True)
        self.word_pos.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        # Word, sound, meaning, then the controls pinned to the bottom so the card never shows gaps between lines.
        card.add(ui.hbox(self.word, self.word_pos, "stretch"), self.ipa,
                 ui.vbox(self.meaning, self.example, spacing=2, margins=(0, 6, 0, 8)), "stretch",
                 ui.hbox(self.pron, speak, "stretch", another))
        self._show_word()
        return card

    def _show_word(self):
        w, ipa_c, ipa_e, pos, meaning, ex, ex_en = content.LATIN[self.word_i]
        self.word.setText(w)
        self.word_pos.setText(pos)
        church = self.pron.value() == "church"
        self.ipa.setText(f"/{ipa_e if church else ipa_c}/   ·   {'Church' if church else 'Classical'} pronunciation")
        self.meaning.setText(meaning.capitalize())
        self.example.setText(f"<i>{ex}</i> — {ex_en}")

    def next_word(self):
        self.word_i = (self.word_i + 1) % len(content.LATIN)
        self._show_word()

    def speak(self):
        try:
            from PySide6.QtTextToSpeech import QTextToSpeech
        except ImportError:
            ui.toast("Text-to-speech is not available in this Qt installation.")
            return
        if not hasattr(self, "_tts"):
            self._tts = QTextToSpeech(self)
            for loc in self._tts.availableLocales():
                if loc.name().startswith("it"):  # Italian voices read Latin far better than English ones
                    self._tts.setLocale(loc)
                    break
        if not self._tts.availableVoices():
            ui.toast("No system voice is installed. On Fedora install speech-dispatcher and espeak-ng.")
            return
        self._tts.setRate(-0.25)
        self._tts.say(content.LATIN[self.word_i][0])

    # sky ---------------------------------------------------------------
    def _sky_card(self):
        card = ui.Card("The sky today")
        card.add_action(ui.button("Open", None, lambda: self.shell.open_workspace("orrery"), flat=True,
                                  tip="The full orrery, with today's sky and time controls"))
        self.orrery = OrreryView(compact=True)
        self.orrery.setFixedHeight(260)
        self.orrery.clicked.connect(lambda: self.shell.open_workspace("orrery"))
        self.moon_glyph = MoonGlyph(22)
        self.sky_line = ui.label("", "Muted", wrap=True)
        card.add(self.orrery, ui.hbox(self.moon_glyph, self.sky_line, spacing=10))
        self._show_sky()
        return card

    def _show_sky(self):
        sky = sky_core.compute_sky(time.time() * 1000)
        self.orrery.set_time(sky.time_ms)
        sun, moon = sky.bodies["sun"], sky.bodies["moon"]
        self.moon_glyph.set_elongation(moon["elongation"])
        self.sky_line.setText(f"Sun in {sun['sign'].name} · Moon in {moon['sign'].name}, "
                              f"{moon['phase'].lower()} ({moon['illumination'] * 100:.0f}% lit)")

    # plate vault: the original's rotating ASCII marble statues ----------
    def _gallery_card(self):
        card = ui.Card("Plate vault")
        self.sculpture = _DeskVault()
        self.sculpture.clicked.connect(self.toggle_sculpture)
        self.sculpture.changed.connect(self._show_sculpture)
        self.sculpture_count = ui.label("", "Faint")
        card.add_action(self.sculpture_count)
        self.sculpture_play = ui.icon_button("pause", "Pause or play the rotation", self.toggle_sculpture)
        card.add_action(ui.icon_button("prev", "Previous statue", lambda: self.next_sculpture(-1)))
        card.add_action(self.sculpture_play)
        card.add_action(ui.icon_button("next", "Next statue", self.next_sculpture))
        self.sculpture_caption = ui.label("", "Faint", wrap=True)
        card.add(self.sculpture, self.sculpture_caption)
        self._set_sculpture_playing(bool(self.state.get("sculpture_playing", True)))
        self._show_sculpture()
        return card

    def _show_sculpture(self):
        v = self.sculpture
        self.sculpture_count.setText(f"Plate {v.plate + 1}/{len(v.statue.plates)}")
        credit = f" · {v.credit}" if v.credit else ""
        self.sculpture_caption.setText(f"<b>{v.name.title()}</b>  {v.degrees:03d}°{credit}")

    def next_sculpture(self, delta: int = 1):
        self.sculpture.step(delta)

    def _set_sculpture_playing(self, on: bool):
        self.sculpture.set_playing(on)
        self.sculpture_play.setIcon(ui.icon("pause" if on else "play"))

    def toggle_sculpture(self):
        on = not self.sculpture.playing
        self._set_sculpture_playing(on)
        self.state.set("sculpture_playing", on)

    # tarot -------------------------------------------------------------
    def _tarot_card(self):
        card = ui.Card("Three-card reading", "Past, present and possible future. For reflection, not prediction.")
        self.tarot_widgets = [TarotCard() for _ in range(3)]
        self.tarot_text = [ui.label("", "Muted", wrap=True) for _ in range(3)]
        for lab in self.tarot_text:
            # Room for six lines under every card (name, keywords, meaning), so a longer one doesn't shrink its card.
            lab.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            _hold_height(lab, "", self._tarot_text_lines)
        row = ui.hbox(spacing=12)
        for i in range(3):
            col = ui.vbox(ui.label(content.POSITIONS[i], "Faint"), self.tarot_widgets[i], self.tarot_text[i], spacing=6)
            row.addLayout(col, 1)
        card.add(row)
        self.deck_choice = ui.Segmented(list(content.DECKS.items()), self.tarot_deck_id())
        self.deck_choice.setToolTip("Oswald Wirth (Paris, 1889) has the 22 major arcana only, so it draws from those.")
        self.deck_choice.changed.connect(self.set_tarot_deck)
        card.add_action(self.deck_choice)
        card.add_action(ui.button("Draw", "sparkle", self.draw_tarot))
        return card

    _tarot_text_lines = 6

    def tarot_deck_id(self) -> str:
        deck = self.state.get("deck")
        return deck if deck in content.DECKS else "rider-waite-smith"

    def set_tarot_deck(self, deck):
        if deck not in content.DECKS or deck == self.tarot_deck_id():
            return
        self.state.set("deck", deck)
        self.draw_tarot()

    def draw_tarot(self, save=True, animate=True):
        pool = content.deck_pool(self.tarot_deck_id())
        picks = []
        while len(picks) < 3:
            i = secrets.randbelow(pool)
            if i not in [p[0] for p in picks]:
                picks.append((i, secrets.randbelow(4) == 0))
        self._show_tarot(picks, animate=animate)
        if save:
            self._save_draw("tarot", picks)

    def _tarot_text(self, card, rev, deck) -> str:
        title = content.deck_titles(deck).get(card["id"]) if deck != "rider-waite-smith" else ""
        head = f"<b>{html.escape(card['name'])}</b>{' (reversed)' if rev else ''}"
        if title:
            head += f" · <i>{html.escape(title)}</i>"
        keywords = card.get("keywords_reversed" if rev else "keywords_upright") or []
        kw = f"<br><i>{html.escape(' · '.join(keywords[:3]))}</i>" if keywords else ""
        return f"{head}{kw}<br>{html.escape(card['reversed'] if rev else card['upright'])}"

    def _show_tarot(self, picks, animate=False):
        deck_cards = content.tarot_deck()
        deck = self.tarot_deck_id()
        for slot, (i, rev) in enumerate(picks):
            c = deck_cards[i]
            text = self._tarot_text(c, rev, deck)
            label = self.tarot_text[slot]
            if animate:
                # Shuffle together, then turn the cards over left to right; each meaning appears as its card lands.
                _hold_height(label, text, self._tarot_text_lines)
                label.setText("")
                self.tarot_widgets[slot].reveal(c, rev, content.POSITIONS[slot], deck, flip_at=1.3 + slot * 0.35,
                                                on_done=lambda lab=label, tx=text: lab.setText(tx))
            else:
                self.tarot_widgets[slot].set_card(c, rev, content.POSITIONS[slot], deck)
                _hold_height(label, text, self._tarot_text_lines)
                label.setText(text)

    # runes ---------------------------------------------------------------
    def _rune_card(self):
        card = ui.Card("Rune cast", "Three stones from the Elder Futhark.")
        self.stones = [RuneStone() for _ in range(3)]
        self.rune_text = ui.label("Cast the stones to read them.", "Muted", wrap=True)
        self.rune_text.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        _hold_height(self.rune_text, "", 6)
        # When the tarot beside it is taller, centre the stones in the spare height rather than leaving a gap on top.
        card.add("stretch", ui.hbox(*self.stones), "stretch", self.rune_text)
        card.add_action(ui.button("Cast", "sparkle", self.cast_runes))
        return card

    def cast_runes(self, save=True, animate=True):
        picks = []
        while len(picks) < 3:
            i = secrets.randbelow(len(content.RUNES))
            if i not in [p[0] for p in picks]:
                # Only runes that look different upside down can fall reversed (merkstave).
                picks.append((i, content.rune_reversible(content.RUNES[i]) and secrets.randbelow(4) == 0))
        self._show_runes(picks, animate=animate)
        if save:
            self._save_draw("runes", picks)

    def _show_runes(self, picks, animate=False):
        picks = [(p, False) if isinstance(p, int) else (p[0], bool(p[1])) for p in picks]  # 1.0.3 saved bare indexes
        lines = []
        for slot, (i, rev) in enumerate(picks):
            rune = content.RUNES[i]
            rev = rev and content.rune_reversible(rune)
            _, meaning = content.rune_reading(rune, rev)
            literal = (content.rune_meanings().get(content.rune_id(rune)) or {}).get("literal_meaning") or rune[2]
            lines.append(f"<b>{content.POSITIONS[slot]}: {rune[0]}</b>{' (reversed)' if rev else ''}"
                         f" · <i>{html.escape(literal)}</i> — {html.escape(meaning)}")
            if animate:
                # Tumble together, then turn the stones over left to right; the reading appears with the last one.
                last = slot == len(picks) - 1
                self.stones[slot].reveal(rune, rev, seed=slot + 1, flip_at=1.15 + slot * 0.3,
                                         on_done=(lambda: self.rune_text.setText("<br>".join(lines))) if last else None)
            else:
                self.stones[slot].set_rune(rune, rev)
        # Size the reading's space before the stones land, so the card doesn't jump when the text appears.
        _hold_height(self.rune_text, "<br>".join(lines), 6)
        if animate:
            self.rune_text.setText("Casting…")
        else:
            self.rune_text.setText("<br>".join(lines))

    def _save_draw(self, kind, value):
        draws = self.state.get("draws")
        draws = draws if isinstance(draws, dict) else {}
        draws[kind] = {"day": date.today().isoformat(), "value": value}
        self.state.set("draws", draws)

    def _restore_draws(self):
        draws = self.state.get("draws") or {}
        today = date.today().isoformat()
        t = draws.get("tarot")
        if t and t.get("day") == today:
            self._show_tarot([tuple(x) for x in t["value"]])
        else:
            self.draw_tarot(animate=False)
        r = draws.get("runes")
        if r and r.get("day") == today:
            self._show_runes(r["value"])
        else:
            self.cast_runes(animate=False)

    # markets glance ------------------------------------------------------
    def _markets_card(self):
        card = ui.Card("Markets")
        self.market_rows = ui.vbox(spacing=6)
        self.market_note = ui.label("Loading your watchlist…", "Faint", wrap=True)
        card.add(self.market_rows, self.market_note)
        card.add_action(ui.button("Open", None, lambda: self.shell.open_workspace("markets"), flat=True))
        return card

    def _load_markets(self):
        try:
            from sibyl.markets import service
        except Exception as exc:  # Markets missing should not break Home
            self.market_note.setText(f"Markets unavailable: {exc}")
            return
        wl = service.watchlist()[:4]
        if not wl:
            self.market_note.setText("Your watchlist is empty.")
            return

        def work():
            out = []
            for m in wl:
                s = service.shared_router().history(m, "1d", cached_only=False)
                out.append((m, s))
            return out

        def done(rows):
            while self.market_rows.count():
                it = self.market_rows.takeAt(0)
                if it.layout():
                    while it.layout().count():
                        w = it.layout().takeAt(0).widget()
                        if w:
                            w.deleteLater()
            for m, s in rows:
                spark = Sparkline()
                if s and s.ok and len(s.bars) > 1:
                    closes = [b.close for b in s.bars[-60:]]
                    spark.set_values(closes)
                    chg = (closes[-1] / closes[0] - 1) * 100
                    val = f"{closes[-1]:,.2f}  <span style='color:{'#3FC98A' if chg >= 0 else '#F06A6A'}'>{chg:+.1f}%</span>"
                else:
                    val = "<span style='color:gray'>no data</span>"
                name = ui.label(f"<b>{m.label}</b>")
                name.setMinimumWidth(name.sizeHint().width())  # the sparkline gives way, not the name
                self.market_rows.addLayout(ui.hbox(name, spark, ui.label(val)))
            self.market_note.setText("Daily closes over about three months. History, not live quotes.")

        run_async(work, done, lambda e: self.market_note.setText(f"Could not load markets: {e}"))

    # forecast glance -----------------------------------------------------
    def _forecast_card(self):
        card = ui.Card("Forecast desk")
        self.fc_gloom = ui.label("—", "Big")
        self.fc_text = ui.label("", "Muted", wrap=True)
        card.add(ui.label("Gloom index", "Faint"), self.fc_gloom, self.fc_text)
        card.add_action(ui.button("Open", None, lambda: self.shell.open_workspace("forecast"), flat=True))
        return card

    def _load_forecast(self):
        try:
            from sibyl.forecast.db import Ledger
            s = Ledger().summary()
        except Exception as exc:
            self.fc_text.setText(f"Forecasts unavailable: {exc}")
            return
        g = s.get("gloom")
        self.fc_gloom.setText("—" if g is None else f"{g:+.0f}")
        parts = [f"{s['open']} open forecasts"]
        if s.get("due"):
            parts.append(f"{s['due']} due for resolution")
        if s.get("brier") is not None:
            parts.append(f"Brier score {s['brier']:.3f} over {s['resolved']} resolved")
        nxt = s.get("next")
        if nxt:
            parts.append(f"Next deadline: {nxt}")
        self.fc_text.setText("<br>".join(parts) if s["open"] or s.get("resolved") else
                             "No forecasts yet. Open Forecast to build your first outlook.")

    # saying --------------------------------------------------------------
    def _saying_card(self):
        latin, english, who = content.SAYINGS[daily_index(len(content.SAYINGS), "saying")]
        card = ui.Card("Saying of the day")
        mark = ui.label("\u201C", "QuoteMark")
        mark.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        mark.setFixedSize(44, 52)  # the glyph sits high in its em box; trim the empty lower half
        text = ui.label(f"<i>{latin}</i>", "Quote", wrap=True)
        meaning = ui.label(f"{english}  <span style='opacity:.7'>— {html.escape(who)}</span>", "Muted", wrap=True)
        card.add(ui.hbox(mark, ui.vbox(text, meaning, spacing=4), spacing=10))
        return card

    def _launch_card(self):
        tiles = QGridLayout()
        tiles.setSpacing(8)
        for i, ws in enumerate(registry.WORKSPACES[1:-1]):
            b = ui.button(f"  {ws.title}", ws.icon, lambda k=ws.key: self.shell.open_workspace(k))
            b.setMinimumHeight(40)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setToolTip(ws.blurb)
            tiles.addWidget(b, i // 4, i % 4)
        card = ui.Card("Jump to")
        card.add(tiles, "stretch")
        return card

    def activated(self):
        self._tick()
        QTimer.singleShot(50, self._load_forecast)
        if not getattr(self, "_markets_loaded", False):
            self._markets_loaded = True
            QTimer.singleShot(300, self._load_markets)

