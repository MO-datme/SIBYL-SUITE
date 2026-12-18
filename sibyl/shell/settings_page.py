"""Settings: appearance, components, data folders, shortcuts and about."""
from __future__ import annotations

import importlib.util
import subprocess
import sys

from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QApplication, QFileDialog, QGridLayout

from sibyl import APP_NAME, VERSION
from sibyl.core import paths, theme, tools, ui
from sibyl.core.store import Settings
from sibyl.core.worker import run_async
from sibyl.shell.base import WorkspaceBase

appearance = Settings("appearance", {"mode": "dark", "accent": "Iris"})

SHORTCUTS = [
    ("Ctrl+K", "Search workspaces and actions"), ("Ctrl+1 … Ctrl+9", "Switch workspace"), ("F1", "Welcome guide"),
    ("Space", "Music or video: play / pause (when a list or player has focus)"), ("Ctrl+F", "Music: search library"),
    ("Ctrl+→ / Ctrl+←", "Music: next / previous"), ("F / Esc", "Video: full screen / leave"),
    ("← / →", "Video: back / forward 5 seconds"), ("Ctrl+R", "Passphrase: new phrase"),
    ("Ctrl+C", "Passphrase: copy (clears the clipboard after 60 s)"), ("Esc", "Typing: stop the current round"),
]


class SettingsWorkspace(WorkspaceBase):
    def __init__(self, shell=None):
        super().__init__(shell)
        page = ui.Page("Settings", "Appearance, components and where your data lives.", scroll=True)
        lay = ui.vbox(page)
        self.setLayout(lay)

        # Appearance
        card = ui.Card("Appearance", "Changes apply straight away. Restart to refresh every icon.")
        self.mode = ui.Segmented([("dark", "Dark"), ("light", "Light")], appearance.get("mode"))
        self.mode.changed.connect(lambda m: self._apply(mode=m))
        self.accent = ui.Segmented([(a, a) for a in theme.ACCENTS], appearance.get("accent"))
        self.accent.changed.connect(lambda a: self._apply(accent=a))
        restart = ui.button("Restart now", "refresh", self.restart)
        card.add(ui.hbox(ui.label("Mode"), 20, self.mode, "stretch"),
                 ui.hbox(ui.label("Accent"), 12, self.accent, "stretch"),
                 ui.hbox(restart, "stretch"))
        page.add(card)

        # Components
        comp = ui.Card("Components", "Video conversion and music conversion use FFmpeg. Playback is built in.")
        self.ff_status = ui.label("", wrap=True, selectable=True)
        self.enc_status = ui.label("", "Faint", wrap=True)
        browse = ui.button("Choose FFmpeg…", "folder", self.choose_ffmpeg)
        self.install_btn = ui.button("Install FFmpeg for Sibyl", "import", self.install_ffmpeg,
                                     tip="Downloads the imageio-ffmpeg package (a static FFmpeg build) from PyPI")
        if getattr(sys, "frozen", False):
            self.install_btn.hide()
        help_text = ui.label(
            "Converting needs SVT-AV1 (video) and Opus (both). If the FFmpeg above lacks them, Sibyl uses its own "
            "copy from <i>Install FFmpeg for Sibyl</i>. Other ways to get one: on Fedora KDE run "
            "<b>sudo dnf install ffmpeg-free</b>; on Windows 10 run <b>winget install Gyan.FFmpeg</b> in a terminal, "
            "then restart Sibyl.", "Muted", wrap=True)
        self.pkg_status = ui.label("", "Faint", wrap=True)
        comp.add(self.ff_status, self.enc_status, ui.hbox(browse, self.install_btn, "stretch"), help_text,
                 self.pkg_status)
        page.add(comp)

        # Data
        data = ui.Card("Your data", "Kept outside the program folder, so replacing the program keeps it.")
        grid = QGridLayout()
        for row, kind in enumerate(("config", "data", "cache", "state")):
            p = paths.folder(kind)
            grid.addWidget(ui.label(kind.capitalize()), row, 0)
            grid.addWidget(ui.label(str(p), "Mono", selectable=True), row, 1)
            grid.addWidget(ui.button("Open", "folder", lambda p=p: tools.open_path(p)), row, 2)
        grid.setColumnStretch(1, 1)
        data.add(grid)
        page.add(data)

        keys = ui.Card("Keyboard shortcuts")
        g2 = QGridLayout()
        for row, (k, v) in enumerate(SHORTCUTS):
            kl = ui.label(k, "Mono")
            g2.addWidget(kl, row, 0)
            g2.addWidget(ui.label(v, "Muted"), row, 1)
        g2.setColumnStretch(1, 1)
        keys.add(g2)
        page.add(keys)

        about = ui.Card("About")
        about.add(ui.label(f"<b>{APP_NAME} {VERSION}</b><br>Python {sys.version.split()[0]} · Qt "
                           f"{self._qt_version()} · {sys.platform}<br>Data folder root: {paths.folder('data').parent}",
                           wrap=True, selectable=True))
        page.add(about, "stretch")
        self.refresh_components()

    @staticmethod
    def _qt_version() -> str:
        from PySide6 import __version__
        return __version__

    def activated(self):
        self.refresh_components()

    def refresh_components(self):
        tools.clear_caches()
        ff = tools.ffmpeg_path()
        if ff:
            self.ff_status.setText(f"<b>FFmpeg found</b>: {ff}<br><span>{tools.ffmpeg_version()}</span>")
            enc = tools.encoders()
            wanted = ["libsvtav1", "libopus"]  # all the one-click converters use
            missing = [e for e in wanted if e not in enc]
            if not missing:
                note = "Has SVT-AV1 and Opus: video and music conversion use it."
            else:
                other = tools.ffmpeg_for(*wanted)
                note = (f"Missing {', '.join(missing)}. " +
                        (f"Converting uses {other} instead." if other else
                         "Install FFmpeg for Sibyl below to convert."))
            self.enc_status.setText(note)
        else:
            self.ff_status.setText("<b>FFmpeg not found.</b> Playback still works; conversion needs FFmpeg.")
            self.enc_status.setText("")
        pk = []
        for name in ("mutagen", "imageio_ffmpeg"):
            pk.append(f"{name}: {'installed' if importlib.util.find_spec(name) else 'not installed'}")
        self.pkg_status.setText(" · ".join(pk))

    def choose_ffmpeg(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose the FFmpeg program")
        if path:
            tools.set_custom("ffmpeg", path)
            self.refresh_components()

    def install_ffmpeg(self):
        self.install_btn.setEnabled(False)
        self.install_btn.setText("Installing…")

        def work():
            r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "imageio-ffmpeg"],
                               capture_output=True, text=True, **tools.no_window())
            if r.returncode != 0:
                raise RuntimeError(r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "pip failed")
            importlib.invalidate_caches()
            return True

        def done(_):
            self.install_btn.setText("Installed")
            ui.toast("FFmpeg installed for Sibyl.")
            self.refresh_components()

        def fail(exc):
            self.install_btn.setEnabled(True)
            self.install_btn.setText("Install FFmpeg for Sibyl")
            ui.toast(f"Could not install FFmpeg: {exc}", 8000)

        run_async(work, done, fail)

    def _apply(self, mode=None, accent=None):
        if mode:
            appearance.set("mode", mode)
        if accent:
            appearance.set("accent", accent)
        theme.apply(QApplication.instance(), appearance.get("mode"), appearance.get("accent"))
        from sibyl.core import icons
        icons._pixmap.cache_clear()

    def toggle_mode(self):
        new = "light" if appearance.get("mode") == "dark" else "dark"
        self.mode.set_value(new)
        self._apply(mode=new)

    def restart(self):
        win = self.window()
        if win.close():
            QProcess.startDetached(sys.executable, sys.argv if not getattr(sys, "frozen", False) else sys.argv[1:])
            QApplication.instance().quit()
