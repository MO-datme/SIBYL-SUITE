"""Passphrase workspace: signature phrases, classic passphrases and passwords."""
from __future__ import annotations

import sys

from PySide6.QtCore import QMimeData, QTimer, Qt
from PySide6.QtGui import QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QLabel, QProgressBar, QSlider,
                               QSpinBox, QStackedWidget)

from sibyl.core import theme, ui
from sibyl.keys import engine
from sibyl.shell.base import WorkspaceBase

CLEAR_AFTER = 60


def copy_secret(text: str) -> None:
    """Copy text and ask clipboard managers (KDE Klipper, Windows clipboard history) not to keep it."""
    mime = QMimeData()
    mime.setText(text)
    mime.setData("x-kde-passwordManagerHint", b"secret")
    if sys.platform.startswith("win"):
        mime.setData('application/x-qt-windows-mime;value="ExcludeClipboardContentFromMonitorProcessing"', b"\x01")
        mime.setData('application/x-qt-windows-mime;value="CanIncludeInClipboardHistory"', b"\x00\x00\x00\x00")
    QApplication.clipboard().setMimeData(mime)


class KeysWorkspace(WorkspaceBase):
    COMMANDS = [("New passphrase", "generate"), ("Copy passphrase", "copy"),
                ("Password mode", "set_mode:password"), ("Signature phrase mode", "set_mode:signature"),
                ("Passphrase mode", "set_mode:classic")]

    def __init__(self, shell=None):
        super().__init__(shell)
        self.page = ui.Page("Passphrase", "Generated from your operating system's secure random source. "
                                          "Nothing is saved or sent anywhere.")
        self.setLayout(ui.vbox(self.page))
        self.mode = ui.Segmented([("classic", "Passphrase"), ("signature", "Signature phrase"),
                                  ("password", "Password")], "classic")
        self.page.header.add(self.mode)

        # Output card
        out = ui.Card()
        self.output = QLabel()
        self.output.setObjectName("Huge")
        f = QFont(theme.mono_font_family())
        f.setPointSize(26)
        self.output.setFont(f)
        self.output.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.output.setWordWrap(True)
        self.output.setAlignment(Qt.AlignCenter)
        self.output.setMinimumHeight(90)
        self.meter = QProgressBar()
        self.meter.setRange(0, 128)
        self.meter.setFixedHeight(8)
        self.strength = ui.Badge("")
        self.detail = ui.label("", "Muted", wrap=True)
        self.copy_btn = ui.button("Copy", "copy", self.copy, primary=True, tip="Ctrl+C. Cleared from the clipboard after 60 seconds")
        self.new_btn = ui.button("New", "dice", self.generate, tip="Ctrl+R")
        self.clip_note = ui.label("", "Faint")
        out.add(self.output, self.meter, ui.hbox(self.strength, self.detail, "stretch"),
                ui.hbox(self.new_btn, self.copy_btn, self.clip_note, "stretch"))
        self.page.add(out)

        # Options per mode
        self.options = QStackedWidget()
        self.options.addWidget(self._classic_options())
        self.options.addWidget(self._signature_options())
        self.options.addWidget(self._password_options())
        self.page.add(self.options)

        tips = ui.Card("Good habits")
        tips.add(ui.label("• Use a different passphrase for every account, and keep them in a password manager.<br>"
                          "• The strength figure describes how the phrase was made, not the words you see: re-rolling "
                          "parts until you like them makes it slightly easier to guess.<br>"
                          "• Crack times assume an offline attacker making ten billion guesses a second.", "Muted",
                          wrap=True))
        self.page.add(tips, "stretch")

        self.mode.changed.connect(self._mode_changed)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.generate)
        QShortcut(QKeySequence("Ctrl+C"), self, activated=self.copy, context=Qt.WidgetWithChildrenShortcut)
        self.clear_timer = QTimer(self, interval=1000, timeout=self._tick)
        self.copied_text = ""
        self.remaining = 0
        self.sig = None
        self.current = ""
        self.generate()

    # option panels ---------------------------------------------------
    def _signature_options(self):
        card = ui.Card("Signature phrase", "Three words (the first two start with the same letter, which makes them "
                                           "easy to remember), a two-digit number and a symbol. Change any part. About 44 bits: "
                                           "fine for a device PIN-style login, too short for a master password.")
        row = ui.hbox()
        self.part_buttons = {}
        for part in engine.PARTS:
            b = ui.button(f"New {engine.PART_NAMES[part].lower()}", "refresh",
                          lambda p=part: self.reroll(p))
            self.part_buttons[part] = b
            row.addWidget(b)
        row.addStretch(1)
        self.sep_sig = QComboBox()
        self.sep_sig.addItems(["space", "-", ".", "_", "none"])
        self.sep_sig.currentIndexChanged.connect(lambda _: self._render())
        card.add(row, ui.hbox(ui.label("Separator"), self.sep_sig, "stretch"))
        return card

    def _classic_options(self):
        card = ui.Card("Passphrase", "Random words from the EFF long word list (7,776 words). Each word adds about "
                                     "12.9 bits.")
        self.words = QSpinBox()
        self.words.setRange(3, 12)
        self.words.setValue(5)
        self.sep = QComboBox()
        self.sep.addItems(["-", "space", ".", "_", ",", "none"])
        self.cap = QCheckBox("Capitalise words")
        self.num = QCheckBox("Add a digit")
        for w in (self.words, self.sep):
            (w.valueChanged if isinstance(w, QSpinBox) else w.currentIndexChanged).connect(lambda _: self.generate())
        for c in (self.cap, self.num):
            c.toggled.connect(lambda _: self.generate())
        card.add(ui.hbox(ui.label("Words"), self.words, 16, ui.label("Separator"), self.sep, 16, self.cap, self.num,
                         "stretch"))
        return card

    def _password_options(self):
        card = ui.Card("Password", "For sites that insist on character rules. A 20-character password with every "
                                   "kind of character is about 128 bits.")
        self.length = QSlider(Qt.Horizontal)
        self.length.setRange(8, 64)
        self.length.setValue(20)
        self.length_label = ui.label("20")
        self.lower, self.upper = QCheckBox("a–z"), QCheckBox("A–Z")
        self.digits, self.symbols = QCheckBox("0–9"), QCheckBox("!@#…")
        self.ambiguous = QCheckBox("Avoid look-alikes (l, 1, O, 0)")
        for c in (self.lower, self.upper, self.digits, self.symbols):
            c.setChecked(True)
        for c in (self.lower, self.upper, self.digits, self.symbols, self.ambiguous):
            c.toggled.connect(lambda _: self.generate())
        self.length.valueChanged.connect(lambda v: (self.length_label.setText(str(v)), self.generate()))
        card.add(ui.hbox(ui.label("Length"), self.length, self.length_label),
                 ui.hbox(self.lower, self.upper, self.digits, self.symbols, 16, self.ambiguous, "stretch"))
        return card

    # behaviour --------------------------------------------------------
    def set_mode(self, mode):
        self.mode.set_value(mode)
        self._mode_changed(mode)

    def _mode_changed(self, mode):
        self.options.setCurrentIndex(["classic", "signature", "password"].index(mode))
        self.generate()

    @staticmethod
    def _sep(text):
        return {"space": " ", "none": ""}.get(text, text)

    def generate(self):
        mode = self.mode.value()
        try:
            if mode == "signature":
                self.sig = engine.signature()
                self._render()
                return
            if mode == "classic":
                text, bits = engine.passphrase(self.words.value(), self._sep(self.sep.currentText()),
                                               self.cap.isChecked(), self.num.isChecked())
            else:
                if not any(c.isChecked() for c in (self.lower, self.upper, self.digits, self.symbols)):
                    self.lower.setChecked(True)
                    return
                text, bits = engine.password(self.length.value(), self.lower.isChecked(), self.upper.isChecked(),
                                             self.digits.isChecked(), self.symbols.isChecked(),
                                             self.ambiguous.isChecked())
            self._show(text, bits)
        except Exception as exc:
            self.output.setText("—")
            self.detail.setText(str(exc))

    def reroll(self, part):
        if self.sig:
            self.sig = engine.reroll(self.sig, part)
            self._render()

    def _render(self):
        if not self.sig:
            return
        bits = engine.signature_bits()
        self._show(self.sig.text(self._sep(self.sep_sig.currentText())), bits,
                   extra=" Parts changed by hand make it a little easier to guess." if self.sig.rerolled else "")

    def _show(self, text, bits, extra=""):
        self.current = text
        self.output.setText(text)
        label, tone = engine.strength(bits)
        self.strength.setText(label)
        self.strength.set_tone(tone)
        self.meter.setValue(int(min(bits, 128)))
        self.detail.setText(f"{bits:.1f} bits of entropy · {len(text)} characters · cracking takes "
                            f"{engine.crack_time(bits)}.{extra}")

    def copy(self):
        if not self.current:
            return
        copy_secret(self.current)
        self.copied_text = self.current
        self.remaining = CLEAR_AFTER
        self.clear_timer.start()
        self._tick(first=True)
        ui.toast("Copied. The clipboard will be cleared in 60 seconds.")

    def _tick(self, first=False):
        if not first:
            self.remaining -= 1
        if self.remaining <= 0:
            self.clear_timer.stop()
            cb = QApplication.clipboard()
            if cb.text() == self.copied_text:
                cb.clear()
                self.clip_note.setText("Clipboard cleared.")
            else:
                self.clip_note.setText("")
            self.copied_text = ""
            return
        self.clip_note.setText(f"Clipboard clears in {self.remaining} s")


    def deactivated(self):
        pass

    def shutdown(self):
        if self.copied_text and QApplication.clipboard().text() == self.copied_text:
            QApplication.clipboard().clear()
