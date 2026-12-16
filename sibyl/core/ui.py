"""Shared building blocks: page header, cards, segmented controls, badges, flow layout, toasts."""
from __future__ import annotations

from typing import Callable, Iterable

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QLayout, QPushButton, QScrollArea,
                               QSizePolicy, QToolButton, QVBoxLayout, QWidget, QWidgetItem)

from sibyl.core.icons import icon


def label(text: str = "", role: str | None = None, wrap: bool = False, selectable: bool = False) -> QLabel:
    lab = QLabel(text)
    if role:
        lab.setObjectName(role)
    lab.setWordWrap(wrap)
    if selectable:
        lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lab


def button(text: str = "", icon_name: str | None = None, on_click: Callable | None = None, *, primary: bool = False,
           flat: bool = False, danger: bool = False, tip: str = "", checkable: bool = False) -> QPushButton:
    b = QPushButton(text)
    if icon_name:
        b.setIcon(icon(icon_name, "#FFFFFF" if primary else None))
        b.setIconSize(QSize(16, 16))
    if primary:
        b.setProperty("primary", True)
    if flat:
        b.setProperty("flat", True)
    if danger:
        b.setProperty("danger", True)
    if tip:
        b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setCursor(Qt.PointingHandCursor)
    if on_click:
        b.clicked.connect(lambda _=False: on_click())
    return b


def icon_button(icon_name: str, tip: str, on_click: Callable | None = None, size: int = 18,
                checkable: bool = False) -> QToolButton:
    b = QToolButton()
    b.setIcon(icon(icon_name))
    b.setIconSize(QSize(size, size))
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    b.setProperty("flat", True)
    b.setCheckable(checkable)
    b.setCursor(Qt.PointingHandCursor)
    if on_click:
        b.clicked.connect(lambda _=False: on_click())
    return b


def hbox(*items, spacing: int = 8, margins=(0, 0, 0, 0)) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        _add(lay, it)
    return lay


def vbox(*items, spacing: int = 8, margins=(0, 0, 0, 0)) -> QVBoxLayout:
    lay = QVBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        _add(lay, it)
    return lay


def _add(lay, it):
    if it is None:
        return
    if it == "stretch":
        lay.addStretch(1)
    elif isinstance(it, int):
        lay.addSpacing(it)
    elif isinstance(it, QLayout):
        lay.addLayout(it)
    else:
        lay.addWidget(it)


def divider() -> QFrame:
    f = QFrame()
    f.setObjectName("Divider")
    return f


class Card(QFrame):
    """A rounded surface with an optional title row."""

    def __init__(self, title: str = "", subtitle: str = "", parent=None, flat: bool = False, padding: int = 16):
        super().__init__(parent)
        self.setObjectName("CardFlat" if flat else "Card")
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(padding, padding - 2, padding, padding)
        self.outer.setSpacing(10)
        self.header = QHBoxLayout()
        self.header.setSpacing(8)
        self.title_label = label(title, "SectionTitle")
        self.header.addWidget(self.title_label)
        self.header.addStretch(1)
        if title:
            self.outer.addLayout(self.header)
        else:
            self.title_label.hide()
        if subtitle:
            self.outer.addWidget(label(subtitle, "Faint", wrap=True))
        self.body = QVBoxLayout()
        self.body.setSpacing(8)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.outer.addLayout(self.body, 1)

    def add(self, *widgets) -> "Card":
        for w in widgets:
            _add(self.body, w)
        return self

    def add_action(self, w: QWidget) -> None:
        self.header.addWidget(w)


class Badge(QLabel):
    def __init__(self, text: str = "", tone: str = ""):
        super().__init__(text)
        self.setObjectName("Badge")
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.set_tone(tone)

    def set_tone(self, tone: str) -> None:
        self.setProperty("tone", tone)
        self.style().unpolish(self)
        self.style().polish(self)


class Segmented(QFrame):
    """A row of mutually exclusive choices, like a macOS or Fluent segmented control."""

    changed = Signal(str)

    def __init__(self, options: Iterable[tuple[str, str]] | Iterable[str], value: str | None = None):
        super().__init__()
        self.setObjectName("Segmented")
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        for opt in options:
            key, text = opt if isinstance(opt, tuple) else (opt, opt)
            b = QPushButton(text)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b)
        if self.buttons:
            self.set_value(value if value in self.buttons else next(iter(self.buttons)))

    def value(self) -> str:
        for k, b in self.buttons.items():
            if b.isChecked():
                return k
        return ""

    def set_value(self, key: str) -> None:
        if key in self.buttons:
            self.buttons[key].setChecked(True)


class PageHeader(QWidget):
    """Large title, one-line description and a right-aligned action area."""

    def __init__(self, title: str, subtitle: str = ""):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        text = QVBoxLayout()
        text.setSpacing(2)
        self.title = label(title, "PageTitle")
        self.subtitle = label(subtitle, "PageSubtitle", wrap=True)
        text.addWidget(self.title)
        if subtitle:
            text.addWidget(self.subtitle)
        lay.addLayout(text, 1)
        lay.setAlignment(Qt.AlignVCenter)
        self.actions = QHBoxLayout()
        self.actions.setAlignment(Qt.AlignVCenter)
        self.actions.setSpacing(8)
        lay.addLayout(self.actions)

    def add(self, *widgets) -> None:
        for w in widgets:
            _add(self.actions, w)


class Page(QWidget):
    """Every workspace page: margins, a header and a body layout. Set scroll=True for long pages."""

    def __init__(self, title: str, subtitle: str = "", scroll: bool = False):
        super().__init__()
        self.setObjectName("Page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        inner = QWidget()
        inner.setObjectName("Page")
        self.layout_ = QVBoxLayout(inner)
        self.layout_.setContentsMargins(28, 22, 28, 22)
        self.layout_.setSpacing(16)
        self.header = PageHeader(title, subtitle)
        self.layout_.addWidget(self.header)
        if scroll:
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            area.setWidget(inner)
            area.setFrameShape(QFrame.NoFrame)
            outer.addWidget(area)
        else:
            outer.addWidget(inner)
        self.body = self.layout_

    def add(self, *items, stretch: int = 0) -> None:
        for it in items:
            if isinstance(it, QLayout):
                self.body.addLayout(it, stretch)
            elif it == "stretch":
                self.body.addStretch(1)
            else:
                self.body.addWidget(it, stretch)


class EmptyState(QWidget):
    def __init__(self, icon_name: str, title: str, text: str, action: QWidget | None = None):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignCenter)
        lay.setSpacing(8)
        pic = QLabel()
        pic.setPixmap(icon(icon_name, size=44).pixmap(44, 44))
        pic.setAlignment(Qt.AlignCenter)
        lay.addWidget(pic)
        t = label(title, "SectionTitle")
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(t)
        d = label(text, "Muted", wrap=True)
        d.setAlignment(Qt.AlignCenter)
        d.setMaximumWidth(460)
        lay.addWidget(d, 0, Qt.AlignHCenter)
        if action:
            lay.addSpacing(6)
            lay.addWidget(action, 0, Qt.AlignHCenter)


class StatTile(QFrame):
    def __init__(self, caption: str, value: str = "—", note: str = ""):
        super().__init__()
        self.setObjectName("CardFlat")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.setSpacing(2)
        self.caption = label(caption, "Faint")
        self.value = label(value, "Big")
        self.note = label(note, "Muted", wrap=True)
        lay.addWidget(self.caption)
        lay.addWidget(self.value)
        lay.addWidget(self.note)

    def set(self, value: str, note: str | None = None) -> None:
        self.value.setText(value)
        if note is not None:
            self.note.setText(note)


class FlowLayout(QLayout):
    """Lays out children left to right and wraps them, so toolbars survive narrow windows."""

    def __init__(self, parent=None, spacing: int = 8):
        super().__init__(parent)
        self._items: list = []
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def addWidget(self, w):
        self.addChildWidget(w)
        self.addItem(QWidgetItem(w))

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientations(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _do(self, rect, test):
        x, y, line_h = rect.x(), rect.y(), 0
        for it in self._items:
            if it.widget() and not it.widget().isVisible() and not test:
                continue
            hint = it.sizeHint()
            nx = x + hint.width() + self._spacing
            if nx - self._spacing > rect.right() and line_h > 0:
                x, y = rect.x(), y + line_h + self._spacing
                nx, line_h = x + hint.width() + self._spacing, 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), hint))
            x, line_h = nx, max(line_h, hint.height())
        return y + line_h - rect.y()


def flow(*widgets, spacing: int = 8) -> QWidget:
    w = QWidget()
    lay = FlowLayout(w, spacing)
    for x in widgets:
        lay.addWidget(x)
    w.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
    return w


class Toast(QLabel):
    """A brief message that floats at the bottom of the window."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        from sibyl.core.theme import tokens
        t = tokens()
        self.setStyleSheet(f"background:{t.surface2}; color:{t.text}; border:1px solid {t.border}; "
                           f"border-radius:10px; padding:10px 16px;")
        self.setWordWrap(True)
        self.hide()
        self._timer = QTimer(self, singleShot=True, timeout=self.hide)

    def show_message(self, text: str, ms: int = 3500) -> None:
        self.setText(text)
        self.setMaximumWidth(min(560, self.parent().width() - 40))
        self.adjustSize()
        p = self.parent()
        self.move((p.width() - self.width()) // 2, p.height() - self.height() - 40)
        self.raise_()
        self.show()
        self._timer.start(ms)


_toast_host: list = []


def toast(text: str, ms: int = 3500) -> None:
    """Show a toast on the main window (no-op before the window exists)."""
    if _toast_host:
        _toast_host[0].show_message(text, ms)


def set_toast_host(t: Toast) -> None:
    _toast_host[:] = [t]
