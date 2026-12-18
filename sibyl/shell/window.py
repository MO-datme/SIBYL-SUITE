"""The main window: sidebar navigation, lazily built workspaces, command palette and welcome guide."""
from __future__ import annotations

import traceback

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QLineEdit, QMainWindow, QMessageBox, QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from sibyl import APP_NAME, VERSION
from sibyl.core import ui
from sibyl.core.icons import app_icon, icon
from sibyl.core.store import Settings
from sibyl.shell import registry

COLLAPSE_WIDTH = 1100


class Sidebar(QFrame):
    def __init__(self, window: "MainWindow"):
        super().__init__()
        self.setObjectName("Sidebar")
        self.win = window
        self.collapsed = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 16, 12, 12)
        lay.setSpacing(2)

        brand_row = QHBoxLayout()
        mark = QLabel()
        mark.setPixmap(app_icon().pixmap(30, 30))
        brand_row.addWidget(mark)
        self.brand_text = QWidget()
        bt = QVBoxLayout(self.brand_text)
        bt.setContentsMargins(4, 0, 0, 0)
        bt.setSpacing(0)
        bt.addWidget(ui.label("Sibyl", "Brand"))
        bt.addWidget(ui.label(f"Suite {VERSION}", "BrandSub"))
        brand_row.addWidget(self.brand_text, 1)
        lay.addLayout(brand_row)
        lay.addSpacing(14)

        self.search = QPushButton("  Search or run…      Ctrl+K")
        self.search.setObjectName("SearchHint")
        self.search.setIcon(icon("search"))
        self.search.setCursor(Qt.PointingHandCursor)
        self.search.clicked.connect(window.open_palette)
        lay.addWidget(self.search)
        lay.addSpacing(8)

        self.group = QButtonGroup(self)
        self.buttons: dict[str, QPushButton] = {}
        self.group_labels: list[QLabel] = []
        last_group = None
        footer = []
        for ws in registry.WORKSPACES:
            if ws.group == "_footer":
                footer.append(ws)
                continue
            if ws.group != last_group and ws.group:
                gl = ui.label(ws.group.upper(), "NavGroup")
                self.group_labels.append(gl)
                lay.addWidget(gl)
            last_group = ws.group
            lay.addWidget(self._nav(ws))
        lay.addStretch(1)
        for ws in footer:
            lay.addWidget(self._nav(ws))
        self.help = QPushButton("  Welcome guide")
        self.help.setObjectName("NavButton")
        self.help.setIcon(icon("help"))
        self.help.setIconSize(QSize(18, 18))
        self.help.setCursor(Qt.PointingHandCursor)
        self.help.clicked.connect(window.show_welcome)
        self.help.setToolTip("Welcome guide (F1)")
        lay.addWidget(self.help)
        self.setFixedWidth(232)

    def _nav(self, ws) -> QPushButton:
        b = QPushButton("  " + ws.title)
        b.setObjectName("NavButton")
        b.setCheckable(True)
        b.setIcon(icon(ws.icon))
        b.setIconSize(QSize(18, 18))
        b.setCursor(Qt.PointingHandCursor)
        b.setToolTip(ws.blurb)
        b.clicked.connect(lambda _=False, k=ws.key: self.win.open_workspace(k))
        self.group.addButton(b)
        self.buttons[ws.key] = b
        return b

    def select(self, key: str) -> None:
        if key in self.buttons:
            self.buttons[key].setChecked(True)

    def set_collapsed(self, collapsed: bool) -> None:
        if collapsed == self.collapsed:
            return
        self.collapsed = collapsed
        self.brand_text.setVisible(not collapsed)
        for gl in self.group_labels:
            gl.setVisible(not collapsed)
        for key, b in self.buttons.items():
            b.setText("" if collapsed else "  " + registry.BY_KEY[key].title)
        self.help.setText("" if collapsed else "  Welcome guide")
        self.search.setText("" if collapsed else "  Search or run…      Ctrl+K")
        self.setFixedWidth(64 if collapsed else 232)


class CommandPalette(QDialog):
    """Ctrl+K: jump to any workspace or run any action by typing part of its name."""

    def __init__(self, window: "MainWindow"):
        super().__init__(window, Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.win = window
        frame = QFrame(self)
        frame.setObjectName("Palette")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(frame)
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(0, 0, 0, 8)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Type a workspace or an action…")
        self.list = QListWidget()
        lay.addWidget(self.edit)
        lay.addWidget(self.list)
        self.edit.textChanged.connect(self._filter)
        self.edit.returnPressed.connect(self._run_current)
        self.list.itemActivated.connect(lambda _: self._run_current())
        self.resize(620, 420)
        self.entries: list[tuple[str, str, object]] = []

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Down, Qt.Key_Up):
            row = self.list.currentRow() + (1 if e.key() == Qt.Key_Down else -1)
            row = max(0, min(self.list.count() - 1, row))
            self.list.setCurrentRow(row)
            return
        super().keyPressEvent(e)

    def open(self) -> None:
        self.entries = self.win.palette_entries()
        self.edit.clear()
        self._filter("")
        geo = self.win.geometry()
        self.move(geo.x() + (geo.width() - self.width()) // 2, geo.y() + 90)
        self.show()
        self.raise_()
        self.activateWindow()
        self.edit.setFocus()

    def _filter(self, text: str) -> None:
        self.list.clear()
        words = text.lower().split()
        for title, where, fn in self.entries:
            hay = f"{title} {where}".lower()
            if all(w in hay for w in words):
                it = QListWidgetItem(f"{title}    —  {where}" if where else title)
                it.setData(Qt.UserRole, fn)
                self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _run_current(self) -> None:
        it = self.list.currentItem()
        if not it:
            return
        fn = it.data(Qt.UserRole)
        self.hide()
        QTimer.singleShot(0, fn)


class WelcomeDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(f"Welcome to {APP_NAME}")
        self.resize(780, 700)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 20)
        lay.setSpacing(12)
        lay.addWidget(ui.label(f"Welcome to {APP_NAME}", "PageTitle"))
        count = len(registry.WORKSPACES)  # Settings included
        words = {8: "Eight", 9: "Nine", 10: "Ten", 11: "Eleven", 12: "Twelve"}
        lay.addWidget(ui.label(f"{words.get(count, str(count))} workspaces in one window. Everything runs on your "
                               "computer; nothing needs an account. Market prices are fetched when Home or Markets "
                               "opens and every 15 minutes while Markets is open; news feeds and album lookups only "
                               "when you ask. Start with --offline to turn the network off.",
                               "PageSubtitle", wrap=True))
        grid = QVBoxLayout()
        grid.setSpacing(6)
        for ws in registry.WORKSPACES:
            row = QHBoxLayout()
            pic = QLabel()
            pic.setPixmap(icon(ws.icon, size=22).pixmap(22, 22))
            row.addWidget(pic)
            row.addSpacing(6)
            text = QLabel(f"<b>{ws.title}</b><br><span style='color:gray'>{ws.blurb}</span>")
            text.setWordWrap(True)
            row.addWidget(text, 1)
            grid.addLayout(row)
        card = ui.Card()
        card.add(grid)
        lay.addWidget(card, 1)
        lay.addWidget(ui.label("Tips: Ctrl+K searches every workspace and action. Ctrl+1 to Ctrl+9 switch workspaces. "
                               "Space plays or pauses music. F1 opens this guide again.", "Muted", wrap=True))
        close = ui.button("Get started", primary=True, on_click=self.accept)
        lay.addLayout(ui.hbox("stretch", close))


class MainWindow(QMainWindow):
    def __init__(self, start: str | None = None):
        super().__init__()
        self.prefs = Settings("suite", {"last_workspace": "home", "welcome_seen": False, "geometry": None})
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.setMinimumSize(900, 620)
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.sidebar = Sidebar(self)
        root.addWidget(self.sidebar)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self.statusBar().showMessage("Ready")
        self.toast = ui.Toast(central)
        ui.set_toast_host(self.toast)

        self.instances: dict[str, object] = {}
        self.current: str | None = None
        self.palette = CommandPalette(self)

        QShortcut(QKeySequence("Ctrl+K"), self, activated=self.open_palette)
        QShortcut(QKeySequence("F1"), self, activated=self.show_welcome)
        nav = [w for w in registry.WORKSPACES]
        for i, ws in enumerate(nav[:9], start=1):
            QShortcut(QKeySequence(f"Ctrl+{i}"), self, activated=lambda k=ws.key: self.open_workspace(k))

        geo = self.prefs.get("geometry")
        if geo:
            try:
                from PySide6.QtCore import QByteArray
                self.restoreGeometry(QByteArray.fromBase64(geo.encode()))
            except Exception:
                self.resize(1360, 860)
        else:
            self.resize(1360, 860)
        first = start or self.prefs.get("last_workspace") or "home"
        self.open_workspace(first if first in registry.BY_KEY else "home")
        if not self.prefs.get("welcome_seen"):
            QTimer.singleShot(400, self._first_welcome)

    # navigation -------------------------------------------------------
    def workspace(self, key: str):
        """The workspace instance, built on first use."""
        if key in self.instances:
            return self.instances[key]
        ws = registry.BY_KEY[key]
        try:
            cls = registry.load(ws)
            inst = cls(self)
        except Exception as exc:  # a broken workspace must not take the suite down
            inst = ui.Page(ws.title, "This workspace could not start.")
            detail = ui.label(f"{type(exc).__name__}: {exc}\n\n{traceback.format_exc()}", "Mono", wrap=True,
                              selectable=True)
            inst.add(detail, "stretch")
        self.instances[key] = inst
        self.stack.addWidget(inst)
        return inst

    def open_workspace(self, key: str) -> None:
        if key not in registry.BY_KEY:
            return
        if self.current == key:
            self.sidebar.select(key)
            return
        old = self.instances.get(self.current) if self.current else None
        if old is not None and hasattr(old, "deactivated"):
            old.deactivated()
        inst = self.workspace(key)
        self.stack.setCurrentWidget(inst)
        self.current = key
        self.sidebar.select(key)
        self.setWindowTitle(f"{registry.BY_KEY[key].title} — {APP_NAME}")
        if hasattr(inst, "activated"):
            inst.activated()
        if key != "settings":
            self.prefs.data["last_workspace"] = key

    def palette_entries(self):
        out = []
        for ws in registry.WORKSPACES:
            out.append((f"Open {ws.title}", "Go to", lambda k=ws.key: self.open_workspace(k)))
        for ws in registry.WORKSPACES:
            try:
                cls = registry.load(ws)  # importing is cheap; the workspace is only built when a command runs
            except Exception:
                continue
            for name, spec in getattr(cls, "COMMANDS", []):
                out.append((name, ws.title, lambda k=ws.key, sp=spec: self.run_command(k, sp)))
        out.append(("Welcome guide", "Help", self.show_welcome))
        out.append(("Toggle light or dark appearance", "Settings", self._toggle_mode))
        return out

    def run_command(self, key: str, spec: str) -> None:
        self.open_workspace(key)
        inst = self.instances.get(key)
        if inst is not None and hasattr(inst, "run_command"):
            try:
                inst.run_command(spec)
            except Exception as exc:
                self.notify(f"Could not run that action: {exc}")

    def open_palette(self) -> None:
        self.palette.open()

    def show_welcome(self) -> None:
        WelcomeDialog(self).exec()

    def _first_welcome(self) -> None:
        self.prefs.set("welcome_seen", True)
        self.show_welcome()

    def _toggle_mode(self) -> None:
        settings = self.workspace("settings")
        settings.toggle_mode()

    def notify(self, text: str, ms: int = 3500) -> None:
        self.toast.show_message(text, ms)
        self.statusBar().showMessage(text, ms * 2)

    # window events ----------------------------------------------------
    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.sidebar.set_collapsed(self.width() < COLLAPSE_WIDTH)

    def closeEvent(self, e):
        for key, inst in self.instances.items():
            if hasattr(inst, "can_close") and not inst.can_close():
                e.ignore()
                self.open_workspace(key)
                return
        for inst in self.instances.values():
            try:
                if hasattr(inst, "shutdown"):
                    inst.shutdown()
            except Exception:
                traceback.print_exc()
        self.prefs.data["geometry"] = bytes(self.saveGeometry().toBase64()).decode()
        self.prefs.save()
        e.accept()


def ask(parent, title: str, text: str, yes: str = "Continue", no: str = "Cancel") -> bool:
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    y = box.addButton(yes, QMessageBox.AcceptRole)
    box.addButton(no, QMessageBox.RejectRole)
    box.exec()
    return box.clickedButton() is y
