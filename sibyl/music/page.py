"""Music workspace: library, albums, artists, playlists, queue, converter and cover designer."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QColorDialog, QComboBox, QFileDialog, QHeaderView, QInputDialog,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QProgressBar, QSlider,
                               QSplitter, QTableView, QTableWidget, QTableWidgetItem, QTabWidget, QToolButton,
                               QWidget, QCheckBox)

from sibyl.core import tools, ui
from sibyl.core.icons import icon
from sibyl.core.store import Settings
from sibyl.core.worker import run_async
from sibyl.music import covers
from sibyl.music.convert import FORMATS, Converter, make_plan
from sibyl.music.library import Library, Track, album_cover_cache
from sibyl.music.models import COLUMNS, TrackFilter, TrackModel
from sibyl.music.player import Player
from sibyl.music.playlists import Playlists
from sibyl.shell.base import WorkspaceBase

REPEAT_TEXT = {"off": "Repeat off", "all": "Repeat all", "album": "Repeat album", "one": "Repeat one"}


def track_table() -> tuple[QTableView, TrackModel, TrackFilter]:
    model = TrackModel()
    proxy = TrackFilter()
    proxy.setSourceModel(model)
    view = QTableView()
    view.setModel(proxy)
    view.setSortingEnabled(True)
    view.sortByColumn(-1, Qt.AscendingOrder)
    view.setSelectionBehavior(QAbstractItemView.SelectRows)
    view.setSelectionMode(QAbstractItemView.ExtendedSelection)
    view.verticalHeader().hide()
    view.verticalHeader().setDefaultSectionSize(30)
    view.setShowGrid(False)
    view.setAlternatingRowColors(True)
    view.setWordWrap(False)
    view.setContextMenuPolicy(Qt.CustomContextMenu)
    h = view.horizontalHeader()
    h.setHighlightSections(False)
    h.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    h.setSectionResizeMode(QHeaderView.Interactive)
    widths = {"track": 44, "title": 300, "artist": 200, "album": 220, "year": 60, "genre": 110, "duration": 64,
              "fmt": 70}
    for i, (key, _) in enumerate(COLUMNS):
        view.setColumnWidth(i, widths[key])
    h.setStretchLastSection(True)
    return view, model, proxy


class NowPlayingBar(QWidget):
    def __init__(self, player: Player):
        super().__init__()
        self.player = player
        self.setObjectName("CardFlat")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.art = QLabel()
        self.art.setFixedSize(52, 52)
        self.art.setScaledContents(True)
        self.title = ui.label("Nothing playing", "SectionTitle")
        self.sub = ui.label("", "Muted")
        self.title.setMinimumWidth(80)
        info = ui.vbox(self.title, self.sub, spacing=0)

        self.shuffle = ui.icon_button("shuffle", "Shuffle (Ctrl+S)", None, checkable=True)
        self.prev = ui.icon_button("prev", "Previous (Ctrl+Left)", player.previous)
        self.play = QToolButton()
        self.play.setObjectName("PlayButton")
        self.play.setIconSize(QSize(18, 18))
        self.play.setToolTip("Play or pause (Space)")
        self.play.clicked.connect(player.toggle)
        self.next = ui.icon_button("next", "Next (Ctrl+Right). Hold to fast-forward")
        self.next.pressed.connect(player.start_fast_forward)
        self.next.released.connect(self._next_released)
        self.repeat = ui.icon_button("repeat", "Repeat", None)
        self.repeat_label = ui.label("", "Faint")
        self.shuffle.toggled.connect(player.set_shuffle)
        self.repeat.clicked.connect(lambda: ui.toast(REPEAT_TEXT[player.cycle_repeat()]))

        self.pos = QSlider(Qt.Horizontal)
        self.pos.setRange(0, 1000)
        self.pos.sliderMoved.connect(self._scrub)
        self.pos.sliderReleased.connect(self._seek)
        self.t_now, self.t_end = ui.label("0:00", "Faint"), ui.label("0:00", "Faint")
        self.vol = QSlider(Qt.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setFixedWidth(110)
        self.vol.setValue(int(player.audio.volume() * 100))
        self.vol.valueChanged.connect(lambda v: player.set_volume(v / 100))
        self.mute = ui.icon_button("volume", "Mute", self._mute)

        controls = ui.hbox(self.shuffle, self.prev, self.play, self.next, self.repeat, self.repeat_label, spacing=4)
        seek = ui.hbox(self.t_now, self.pos, self.t_end)
        center = ui.vbox(controls, seek, spacing=2)
        controls.setAlignment(Qt.AlignHCenter)
        lay = ui.hbox(self.art, info, 12, spacing=10, margins=(12, 8, 12, 8))
        lay.addLayout(center, 2)
        lay.addWidget(self.mute)
        lay.addWidget(self.vol)
        lay.setStretch(1, 1)
        self.setLayout(lay)

        player.track_changed.connect(self.on_track)
        player.state_changed.connect(self.on_state)
        player.position_changed.connect(self.on_pos)
        player.modes_changed.connect(self.on_modes)
        self.on_state(False)
        self.on_modes()

    def _next_released(self):
        if not self.player.stop_fast_forward():
            self.player.next()

    def _mute(self):
        self.player.audio.setMuted(not self.player.audio.isMuted())
        self.mute.setIcon(icon("mute" if self.player.audio.isMuted() else "volume"))

    def _scrub(self, v):
        dur = self.player.media.duration() / 1000
        self.t_now.setText(tools.human_time(dur * v / 1000))

    def _seek(self):
        dur = self.player.media.duration() / 1000
        self.player.seek(dur * self.pos.value() / 1000)

    def on_track(self, t: Track | None):
        if not t:
            self.title.setText("Nothing playing")
            self.sub.setText("")
            self.art.clear()
            return
        self.title.setText(ui_elide(t.title, 48))
        self.sub.setText(ui_elide(f"{t.display_artist} — {t.album}", 60))
        self.art.setPixmap(QPixmap())

        def done(path):
            if path and self.player.current is t:
                self.art.setPixmap(QPixmap(path))
            elif self.player.current is t:
                self.art.setPixmap(icon("music", size=48).pixmap(48, 48))
        run_async(lambda: album_cover_cache(t, 128), done)

    def on_state(self, playing):
        self.play.setIcon(icon("pause" if playing else "play", "#FFFFFF"))

    def on_pos(self, now, dur):
        if not self.pos.isSliderDown():
            self.pos.setValue(int(now / dur * 1000) if dur else 0)
            self.t_now.setText(tools.human_time(now))
        self.t_end.setText(tools.human_time(dur))

    def on_modes(self):
        o = self.player.order
        self.shuffle.blockSignals(True)
        self.shuffle.setChecked(o.shuffle)
        self.shuffle.blockSignals(False)
        self.repeat.setCheckable(True)
        self.repeat.setChecked(o.repeat != "off")
        self.repeat_label.setText({"off": "", "all": "All", "album": "Album", "one": "One"}[o.repeat])


def ui_elide(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


class MusicWorkspace(WorkspaceBase):
    COMMANDS = [("Play or pause music", "player.toggle"), ("Next song", "player.next"),
                ("Previous song", "player.previous"), ("Add music folder", "add_folder"),
                ("Rescan music library", "rescan"), ("Shuffle music library", "shuffle_all"),
                ("Music queue", "tab:4"), ("Music playlists", "tab:3"), ("Convert music folder", "tab:5"),
                ("Design album cover", "tab:6")]

    scan_progress = Signal(int, int)

    def __init__(self, shell=None):
        super().__init__(shell)
        self.library = Library()
        self.player = Player(self.library)
        self.playlists = Playlists()
        self.cover_store = covers.CoverStore()
        self.prefs = Settings("music", {"convert_src": "", "convert_dst": "", "convert_fmt": "opus",
                                        "convert_q": "", "convert_layout": "tags", "tab": 0})
        self.all_tracks: list[Track] = []
        self.by_path: dict[str, Track] = {}

        page = ui.Page("Music", "Your library, playlists and queue. Originals are never changed.")
        self.setLayout(ui.vbox(page))
        self.page = page
        self.scan_bar = QProgressBar()
        self.scan_bar.setFixedWidth(160)
        self.scan_bar.hide()
        page.header.add(self.scan_bar, ui.button("Add folder", "folder", self.add_folder),
                        ui.button("Rescan", "refresh", self.rescan))
        self.setAcceptDrops(True)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._songs_tab(), "Songs")
        self.tabs.addTab(self._albums_tab(), "Albums")
        self.tabs.addTab(self._artists_tab(), "Artists")
        self.tabs.addTab(self._playlists_tab(), "Playlists")
        self.tabs.addTab(self._queue_tab(), "Up next")
        self.tabs.addTab(self._convert_tab(), "Convert")
        self.tabs.addTab(self._covers_tab(), "Cover designer")
        self.tabs.currentChanged.connect(self._tab_changed)
        page.add(self.tabs, stretch=1)
        self.bar = NowPlayingBar(self.player)
        page.add(self.bar)

        self.player.track_changed.connect(self._on_track)
        self.player.queue_changed.connect(self._refresh_queue)
        self.player.error.connect(lambda m: ui.toast(m, 6000))
        self.scan_progress.connect(self._scan_progress)

        for seq, fn in (("Space", self.player.toggle), ("Ctrl+Right", self.player.next),
                        ("Ctrl+Left", self.player.previous), ("Ctrl+F", lambda: (self.tabs.setCurrentIndex(0),
                                                                              self.search.setFocus())),
                        ("Ctrl+S", lambda: self.player.set_shuffle(not self.player.order.shuffle)),
                        ("Ctrl+R", lambda: ui.toast(REPEAT_TEXT[self.player.cycle_repeat()]))):
            QShortcut(QKeySequence(seq), self, activated=fn, context=Qt.WidgetWithChildrenShortcut)
        for key, fn in ((Qt.Key_MediaPlay, self.player.toggle), (Qt.Key_MediaTogglePlayPause, self.player.toggle),
                        (Qt.Key_MediaPause, self.player.toggle), (Qt.Key_MediaNext, self.player.next),
                        (Qt.Key_MediaPrevious, self.player.previous), (Qt.Key_MediaStop, self.player.stop)):
            QShortcut(QKeySequence(key), self.window() or self, activated=fn, context=Qt.ApplicationShortcut)

        self.reload()
        self.tabs.setCurrentIndex(int(self.prefs.get("tab") or 0))
        if self.library.folders():
            QTimer.singleShot(1500, lambda: self.rescan(quiet=True))
        if shell is not None:
            self._install_mini_player(shell)

    # --------------------------------------------------------------- tabs
    def _songs_tab(self):
        w = QWidget()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search title, artist, album, genre or year…")
        self.search.setClearButtonEnabled(True)
        self.count_label = ui.label("", "Faint")
        self.songs, self.songs_model, self.songs_proxy = track_table()
        self.search.textChanged.connect(self.songs_proxy.set_query)
        self.search.textChanged.connect(lambda _: self._update_count())
        self.songs.doubleClicked.connect(lambda ix: self._play_from_view(self.songs, self.songs_proxy, ix))
        self.songs.customContextMenuRequested.connect(lambda pos: self._track_menu(self.songs, self.songs_proxy, pos))
        self.songs_empty = ui.EmptyState("music", "Your library is empty",
                                         "Add a folder of music, or drag folders and files onto this window. "
                                         "Sibyl reads MP3, FLAC, Opus, Ogg, AAC/M4A, WAV and more.",
                                         ui.button("Add a music folder", "folder", self.add_folder, primary=True))
        play_all = ui.button("Play all", "play", lambda: self._play_visible(False))
        shuf_all = ui.button("Shuffle", "shuffle", lambda: self._play_visible(True))
        w.setLayout(ui.vbox(ui.hbox(self.search, play_all, shuf_all, self.count_label), self.songs, self.songs_empty,
                            margins=(0, 12, 0, 0)))
        return w

    def _albums_tab(self):
        w = QWidget()
        self.album_search = QLineEdit()
        self.album_search.setPlaceholderText("Filter albums…")
        self.album_search.setClearButtonEnabled(True)
        self.albums = QListWidget()
        self.albums.setViewMode(QListWidget.IconMode)
        self.albums.setIconSize(QSize(160, 160))
        self.albums.setGridSize(QSize(190, 230))
        self.albums.setResizeMode(QListWidget.Adjust)
        self.albums.setMovement(QListWidget.Static)
        self.albums.setWordWrap(True)
        self.albums.setUniformItemSizes(True)
        self.albums.setSpacing(6)
        self.albums.itemDoubleClicked.connect(lambda it: self._play_album(it.data(Qt.UserRole)))
        self.albums.setContextMenuPolicy(Qt.CustomContextMenu)
        self.albums.customContextMenuRequested.connect(self._album_menu)
        self.album_search.textChanged.connect(self._filter_albums)
        w.setLayout(ui.vbox(ui.hbox(self.album_search, ui.label("Double-click to play. Right-click for more.", "Faint")),
                            self.albums, margins=(0, 12, 0, 0)))
        return w

    def _artists_tab(self):
        split = QSplitter()
        self.artists = QListWidget()
        self.artists.currentTextChanged.connect(self._show_artist)
        right = QWidget()
        self.artist_songs, self.artist_model, self.artist_proxy = track_table()
        self.artist_songs.doubleClicked.connect(lambda ix: self._play_from_view(self.artist_songs, self.artist_proxy, ix))
        self.artist_songs.customContextMenuRequested.connect(
            lambda pos: self._track_menu(self.artist_songs, self.artist_proxy, pos))
        right.setLayout(ui.vbox(self.artist_songs, margins=(8, 0, 0, 0)))
        split.addWidget(self.artists)
        split.addWidget(right)
        split.setSizes([260, 900])
        w = QWidget()
        w.setLayout(ui.vbox(split, margins=(0, 12, 0, 0)))
        return w

    def _playlists_tab(self):
        split = QSplitter()
        left = QWidget()
        self.pl_list = QListWidget()
        self.pl_list.currentItemChanged.connect(lambda *_: self._show_playlist())
        btns = ui.hbox(ui.icon_button("plus", "New playlist", self.new_playlist),
                       ui.icon_button("edit", "Rename", self.rename_playlist),
                       ui.icon_button("trash", "Delete", self.delete_playlist),
                       ui.icon_button("import", "Import M3U", self.import_playlist),
                       ui.icon_button("export", "Export M3U", self.export_playlist), "stretch", spacing=2)
        left.setLayout(ui.vbox(btns, self.pl_list))
        right = QWidget()
        self.pl_songs, self.pl_model, self.pl_proxy = track_table()
        self.pl_songs.setSortingEnabled(False)
        self.pl_songs.doubleClicked.connect(lambda ix: self._play_from_view(self.pl_songs, self.pl_proxy, ix))
        self.pl_songs.customContextMenuRequested.connect(lambda pos: self._track_menu(self.pl_songs, self.pl_proxy, pos,
                                                                                     playlist=True))
        self.pl_info = ui.label("", "Faint")
        right.setLayout(ui.vbox(ui.hbox(self.pl_info, "stretch",
                                        ui.button("Play", "play", lambda: self._play_view_all(self.pl_proxy, False)),
                                        ui.button("Shuffle", "shuffle", lambda: self._play_view_all(self.pl_proxy, True)),
                                        ui.icon_button("up", "Move up", lambda: self._move_in_playlist(-1)),
                                        ui.icon_button("down", "Move down", lambda: self._move_in_playlist(1))),
                                self.pl_songs, margins=(8, 0, 0, 0)))
        self.pl_songs.setToolTip("")
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([260, 900])
        w = QWidget()
        w.setLayout(ui.vbox(split, margins=(0, 12, 0, 0)))
        return w

    def _queue_tab(self):
        w = QWidget()
        self.queue_list = QListWidget()
        self.queue_list.setDragDropMode(QAbstractItemView.InternalMove)
        self.queue_list.model().rowsMoved.connect(self._queue_reordered)
        self.queue_list.itemDoubleClicked.connect(lambda it: self.player.jump(it.data(Qt.UserRole)))
        self.queue_note = ui.label("", "Faint", wrap=True)
        remove = ui.button("Remove", "minus", self._queue_remove)
        clear = ui.button("Clear upcoming", "trash", self._queue_clear)
        w.setLayout(ui.vbox(ui.hbox(self.queue_note, "stretch", remove, clear), self.queue_list,
                            margins=(0, 12, 0, 0)))
        return w

    def _convert_tab(self):
        w = QWidget()
        card = ui.Card("Convert a folder", "Makes a separate copy of your music in another format. Sources are only "
                                           "read; existing outputs are skipped, never overwritten.")
        self.cv_src = QLineEdit(self.prefs.get("convert_src"))
        self.cv_dst = QLineEdit(self.prefs.get("convert_dst"))
        self.cv_fmt = QComboBox()
        for k, v in FORMATS.items():
            self.cv_fmt.addItem(v["label"], k)
        self.cv_fmt.setCurrentIndex(max(0, self.cv_fmt.findData(self.prefs.get("convert_fmt"))))
        self.cv_q = QComboBox()
        self.cv_layout = QComboBox()
        self.cv_layout.addItem("Artist / Album / 01 Title", "tags")
        self.cv_layout.addItem("Same folders as the source", "mirror")
        self.cv_layout.setCurrentIndex(max(0, self.cv_layout.findData(self.prefs.get("convert_layout"))))
        self.cv_covers = QCheckBox("Give albums without art a designed cover")
        self.cv_covers.setChecked(True)
        self.cv_fmt.currentIndexChanged.connect(self._fmt_changed)
        self._fmt_changed()
        pick_src = ui.button("Browse…", "folder", lambda: self._pick(self.cv_src))
        pick_dst = ui.button("Browse…", "folder", lambda: self._pick(self.cv_dst))
        self.cv_plan_btn = ui.button("Preview", "eye", self.convert_preview)
        self.cv_go = ui.button("Convert", "convert", self.convert_start, primary=True)
        self.cv_stop = ui.button("Stop", "stop", self.convert_stop)
        self.cv_stop.setEnabled(False)
        self.cv_prog = QProgressBar()
        self.cv_status = ui.label("", "Muted", wrap=True)
        card.add(ui.hbox(ui.label("From"), self.cv_src, pick_src), ui.hbox(ui.label("To    "), self.cv_dst, pick_dst),
                 ui.hbox(ui.label("Format"), self.cv_fmt, ui.label("Quality"), self.cv_q, ui.label("Names"),
                         self.cv_layout, "stretch"),
                 ui.hbox(self.cv_covers, "stretch", self.cv_plan_btn, self.cv_go, self.cv_stop),
                 self.cv_prog, self.cv_status)
        self.cv_table = QTableWidget(0, 3)
        self.cv_table.setHorizontalHeaderLabels(["Source", "Output", "Status"])
        self.cv_table.verticalHeader().hide()
        self.cv_table.setShowGrid(False)
        self.cv_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.cv_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.cv_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.cv_table.setColumnWidth(2, 220)
        w.setLayout(ui.vbox(card, self.cv_table, margins=(0, 12, 0, 0)))
        self.converter: Converter | None = None
        self.plan = None
        return w

    def _covers_tab(self):
        split = QSplitter()
        left = QWidget()
        self.cd_search = QLineEdit()
        self.cd_search.setPlaceholderText("Find an album…")
        self.cd_albums = QListWidget()
        self.cd_search.textChanged.connect(self._fill_cover_albums)
        self.cd_albums.currentItemChanged.connect(lambda *_: self._cover_album_selected())
        left.setLayout(ui.vbox(self.cd_search, self.cd_albums))
        right = QWidget()
        self.cd_preview = QLabel()
        self.cd_preview.setFixedSize(320, 320)
        self.cd_preview.setScaledContents(True)
        self.cd_lines = [QLineEdit() for _ in range(3)]
        for i, e in enumerate(self.cd_lines):
            e.setPlaceholderText(["Line 1 (large)", "Line 2", "Line 3"][i])
            e.textChanged.connect(self._cover_changed)
        self.cd_bg = QLineEdit()
        self.cd_bg.setPlaceholderText("#RRGGBB")
        self.cd_bg.setMaximumWidth(110)
        self.cd_bg.textChanged.connect(self._cover_changed)
        self.cd_text = QComboBox()
        self.cd_text.addItems(["Automatic contrast", "Black", "White", "Custom…"])
        self.cd_text.activated.connect(self._text_colour)
        self.cd_style = ui.Segmented([(s, s) for s in covers.STYLES], "Gradient")
        self.cd_style.changed.connect(lambda _: self._cover_changed())
        self.cd_custom_text = "#FFFFFF"
        self.cd_note = ui.label("", "Faint", wrap=True)
        form = ui.vbox(
            ui.label("Text", "SectionTitle"), *self.cd_lines,
            ui.hbox(ui.button("Use album, artist and year", None, self._cover_defaults, flat=True), "stretch"),
            ui.label("Colour and style", "SectionTitle"),
            ui.hbox(ui.label("Background"), self.cd_bg,
                    ui.button("Pick…", None, self._pick_bg), ui.button("Random", "dice", self._random_bg), "stretch"),
            ui.hbox(ui.label("Text colour"), self.cd_text, "stretch"), self.cd_style,
            ui.hbox(ui.button("Save as cover.jpg in the album folder", "image", self._save_cover, primary=True),
                    ui.button("Find cover online", "search", self._find_online), "stretch"),
            self.cd_note, "stretch")
        right.setLayout(ui.hbox(ui.vbox(self.cd_preview, "stretch"), 16, form, margins=(16, 0, 0, 0)))
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([300, 900])
        w = QWidget()
        lay = ui.vbox(ui.label("Design covers for albums that have none. Your design is also used when "
                               "converting that album. Audio files are never modified here.", "Muted", wrap=True),
                      split, margins=(0, 12, 0, 0))
        lay.setStretch(1, 1)
        w.setLayout(lay)
        self.cd_album = None
        return w

    # --------------------------------------------------------------- library
    def reload(self):
        self.all_tracks = self.library.tracks()
        self.by_path = {t.path: t for t in self.all_tracks}
        self.player.refresh_tracks(self.all_tracks)
        self.songs_model.set_tracks(self.all_tracks)
        empty = not self.all_tracks
        self.songs.setVisible(not empty)
        self.songs_empty.setVisible(empty)
        self._update_count()
        self._fill_albums()
        self._fill_artists()
        self._fill_playlists()
        self._fill_cover_albums()

    def _update_count(self):
        n = self.songs_proxy.rowCount()
        total = sum(t.duration for t in self.all_tracks)
        self.count_label.setText(f"{n:,} of {len(self.all_tracks):,} songs · {total / 3600:.0f} h"
                                 if self.search.text() else f"{len(self.all_tracks):,} songs · {total / 3600:.1f} hours")

    def add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Add a music folder")
        if d:
            self.library.add_folder(d)
            self.rescan()

    def rescan(self, quiet=False):
        if getattr(self, "_scanning", False):
            return
        if not self.library.folders():
            if not quiet:
                self.add_folder()
            return
        self._scanning = True
        self.scan_bar.show()
        self.scan_bar.setRange(0, 0)

        def work():
            return self.library.scan(lambda i, n, _f: self.scan_progress.emit(i, n))

        def done(res):
            self._scanning = False
            self.scan_bar.hide()
            changed, removed, total = res
            self.reload()
            if not quiet or changed or removed:
                ui.toast(f"Library up to date: {total:,} files, {changed:,} new or changed, {removed:,} removed.")

        def fail(e):
            self._scanning = False
            self.scan_bar.hide()
            ui.toast(f"Scan failed: {e}", 6000)

        run_async(work, done, fail)

    def _scan_progress(self, i, n):
        self.scan_bar.setRange(0, max(1, n))
        self.scan_bar.setValue(i)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        files, dirs = [], []
        for u in e.mimeData().urls():
            p = u.toLocalFile()
            (dirs if os.path.isdir(p) else files).append(p)
        for d in dirs:
            self.library.add_folder(d)
        if files:
            added = self.library.add_files(files)
            self.reload()
            if added:
                self.player.enqueue([t.id for t in added])
                ui.toast(f"Added {len(added)} songs to the queue.")
        if dirs:
            self.rescan()

    # --------------------------------------------------------------- playing
    def _play_from_view(self, view, proxy, index):
        ids = [proxy.track_at(proxy.index(r, 0)).id for r in range(proxy.rowCount())]
        self.player.play_list(ids, index.row())

    def _play_view_all(self, proxy, shuffle):
        ids = [proxy.track_at(proxy.index(r, 0)).id for r in range(proxy.rowCount())]
        if not ids:
            return
        self.player.set_shuffle(shuffle)
        start = 0
        if shuffle:
            import secrets
            start = secrets.randbelow(len(ids))
        self.player.play_list(ids, start)

    def shuffle_all(self):
        self._play_visible(True)

    def _play_visible(self, shuffle):
        self._play_view_all(self.songs_proxy, shuffle)

    def _selected(self, view, proxy) -> list[Track]:
        rows = sorted({ix.row() for ix in view.selectionModel().selectedRows()})
        return [proxy.track_at(proxy.index(r, 0)) for r in rows]

    def _track_menu(self, view, proxy, pos, playlist=False):
        tracks = self._selected(view, proxy)
        if not tracks:
            return
        ids = [t.id for t in tracks]
        m = QMenu(self)
        m.addAction(icon("play"), "Play", lambda: self.player.play_list(ids, 0))
        m.addAction(icon("queue"), "Play next", lambda: (self.player.enqueue(ids, True), ui.toast("Playing next.")))
        m.addAction(icon("plus"), "Add to queue", lambda: (self.player.enqueue(ids), ui.toast("Added to the queue.")))
        sub = m.addMenu(icon("list"), "Add to playlist")
        for name in self.playlists.names():
            sub.addAction(name, lambda n=name: self._add_to_playlist(n, tracks))
        sub.addSeparator()
        sub.addAction("New playlist…", lambda: self._add_to_playlist(None, tracks))
        if playlist:
            m.addAction(icon("minus"), "Remove from playlist", lambda: self._remove_from_playlist(view, proxy))
        m.addSeparator()
        m.addAction(icon("folder"), "Show in folder", lambda: tools.open_path(os.path.dirname(tracks[0].path)))
        m.addAction(icon("info"), "Properties", lambda: self._properties(tracks[0]))
        m.exec(view.viewport().mapToGlobal(pos))

    def _properties(self, t: Track):
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(self, t.title, f"<b>{t.title}</b><br>{t.display_artist} — {t.album} ({t.year})<br>"
                                f"Track {t.track} · Disc {t.disc or 1} · {t.genre}<br>{t.fmt} · "
                                f"{t.bitrate // 1000 if t.bitrate else '?'} kbps · {tools.human_time(t.duration)}"
                                f"<br><br>{t.path}")

    def _on_track(self, t):
        tid = t.id if t else None
        for m in (self.songs_model, self.artist_model, self.pl_model):
            m.set_playing(tid)

    # --------------------------------------------------------------- albums
    def _albums_index(self) -> dict[str, list[Track]]:
        out: dict[str, list[Track]] = {}
        for t in self.all_tracks:
            out.setdefault(t.album_key, []).append(t)
        return out

    def _fill_albums(self):
        self.albums.clear()
        idx = self._albums_index()
        placeholder = icon("music", size=96)
        self._album_items = {}
        for key, tracks in sorted(idx.items(), key=lambda kv: kv[0]):
            t = tracks[0]
            it = QListWidgetItem(placeholder, f"{t.album}\n{t.album_artist or t.artist}")
            it.setData(Qt.UserRole, key)
            it.setToolTip(f"{t.album} — {t.album_artist or t.artist} · {len(tracks)} songs")
            self.albums.addItem(it)
            self._album_items[key] = it
        self._load_album_art(list(idx.items()))

    def _load_album_art(self, entries):
        def work():
            return [(k, album_cover_cache(ts[0], 256)) for k, ts in entries]

        def done(res):
            idx = dict(entries)
            for key, path in res:
                it = self._album_items.get(key)
                if it is None:
                    continue
                try:
                    if path:
                        it.setIcon(QIcon(path))
                    else:  # no art anywhere: show the album's designed cover instead of a blank tile
                        t = idx[key][0]
                        d = self.cover_store.get(key, t.album, t.album_artist or t.artist, t.year)
                        it.setIcon(QIcon(QPixmap.fromImage(covers.render(d, 256))))
                except RuntimeError:
                    pass
        run_async(work, done)

    def _filter_albums(self, text):
        words = text.lower().split()
        for i in range(self.albums.count()):
            it = self.albums.item(i)
            it.setHidden(not all(w in it.text().lower() for w in words))

    def _album_tracks(self, key) -> list[Track]:
        ts = self._albums_index().get(key, [])
        return sorted(ts, key=lambda t: (t.disc, t.track, t.title.lower()))

    def _play_album(self, key):
        ts = self._album_tracks(key)
        if ts:
            self.player.play_list([t.id for t in ts], 0)

    def _album_menu(self, pos):
        it = self.albums.itemAt(pos)
        if not it:
            return
        key = it.data(Qt.UserRole)
        ids = [t.id for t in self._album_tracks(key)]
        m = QMenu(self)
        m.addAction(icon("play"), "Play", lambda: self._play_album(key))
        m.addAction(icon("queue"), "Play next", lambda: self.player.enqueue(ids, True))
        m.addAction(icon("plus"), "Add to queue", lambda: self.player.enqueue(ids))
        m.addSeparator()
        m.addAction(icon("image"), "Design a cover…", lambda: self._open_designer(key))
        m.addAction(icon("search"), "Find cover online", lambda: (self._open_designer(key), self._find_online()))
        m.exec(self.albums.viewport().mapToGlobal(pos))

    # --------------------------------------------------------------- artists
    def _fill_artists(self):
        names = sorted({t.display_artist for t in self.all_tracks}, key=str.lower)
        cur = self.artists.currentItem().text() if self.artists.currentItem() else None
        self.artists.clear()
        self.artists.addItems(names)
        if cur in names:
            self.artists.setCurrentRow(names.index(cur))

    def _show_artist(self, name):
        ts = [t for t in self.all_tracks if t.display_artist == name or t.album_artist == name]
        self.artist_model.set_tracks(ts)

    # --------------------------------------------------------------- playlists
    SMART = ("★ Most played", "★ Recently added")

    def _fill_playlists(self):
        cur = self.pl_list.currentItem().text() if self.pl_list.currentItem() else None
        self.pl_list.clear()
        for s in self.SMART:
            self.pl_list.addItem(s)
        for n in self.playlists.names():
            self.pl_list.addItem(n)
        items = [self.pl_list.item(i).text() for i in range(self.pl_list.count())]
        if cur in items:
            self.pl_list.setCurrentRow(items.index(cur))

    def _current_playlist(self) -> str | None:
        it = self.pl_list.currentItem()
        return it.text() if it else None

    def _show_playlist(self):
        name = self._current_playlist()
        if not name:
            self.pl_model.set_tracks([])
            return
        by_id = {t.id: t for t in self.all_tracks}
        if name == self.SMART[0]:
            ts = [by_id[i] for i in self.library.most_played() if i in by_id]
        elif name == self.SMART[1]:
            ts = [by_id[i] for i in self.library.recently_added() if i in by_id]
        else:
            paths_ = self.playlists.get(name)
            ts = [self.by_path[p] for p in paths_ if p in self.by_path]
            missing = len(paths_) - len(ts)
            self.pl_info.setText(f"{len(ts)} songs" + (f" · {missing} not found in the library" if missing else ""))
        if name in self.SMART:
            self.pl_info.setText(f"{len(ts)} songs · automatic")
        self.pl_model.set_tracks(ts)

    def new_playlist(self):
        name, ok = QInputDialog.getText(self, "New playlist", "Name")
        if ok:
            n = self.playlists.create(name)
            self._fill_playlists()
            items = [self.pl_list.item(i).text() for i in range(self.pl_list.count())]
            self.pl_list.setCurrentRow(items.index(n))

    def rename_playlist(self):
        old = self._current_playlist()
        if not old or old in self.SMART:
            return
        new, ok = QInputDialog.getText(self, "Rename playlist", "Name", text=old)
        if ok and new:
            self.playlists.rename(old, new)
            self._fill_playlists()

    def delete_playlist(self):
        name = self._current_playlist()
        if not name or name in self.SMART:
            return
        from sibyl.shell.window import ask
        if ask(self, "Delete playlist", f"Delete the playlist “{name}”? Your songs are not touched.", "Delete"):
            self.playlists.delete(name)
            self._fill_playlists()

    def import_playlist(self):
        f, _ = QFileDialog.getOpenFileName(self, "Import playlist", "", "Playlists (*.m3u *.m3u8)")
        if f:
            name, n = self.playlists.import_m3u(Path(f))
            self._fill_playlists()
            ui.toast(f"Imported “{name}” with {n} entries.")

    def export_playlist(self):
        name = self._current_playlist()
        if not name or name in self.SMART:
            return
        f, _ = QFileDialog.getSaveFileName(self, "Export playlist", f"{tools.safe_filename(name)}.m3u8",
                                           "Playlists (*.m3u8)")
        if f:
            self.playlists.export_m3u(name, Path(f))
            ui.toast("Playlist exported.")

    def _add_to_playlist(self, name, tracks):
        if name is None:
            n, ok = QInputDialog.getText(self, "New playlist", "Name")
            if not ok:
                return
            name = self.playlists.create(n)
        self.playlists.add(name, [t.path for t in tracks])
        self._fill_playlists()
        ui.toast(f"Added {len(tracks)} songs to “{name}”.")

    def _remove_from_playlist(self, view, proxy):
        name = self._current_playlist()
        if not name or name in self.SMART:
            return
        rows = {ix.row() for ix in view.selectionModel().selectedRows()}
        keep = [proxy.track_at(proxy.index(r, 0)).path for r in range(proxy.rowCount()) if r not in rows]
        self.playlists.set(name, keep)
        self._show_playlist()

    def _move_in_playlist(self, delta):
        name = self._current_playlist()
        if not name or name in self.SMART:
            return
        rows = sorted({ix.row() for ix in self.pl_songs.selectionModel().selectedRows()})
        if len(rows) != 1:
            return
        r = rows[0]
        items = [self.pl_proxy.track_at(self.pl_proxy.index(i, 0)).path for i in range(self.pl_proxy.rowCount())]
        nr = r + delta
        if 0 <= nr < len(items):
            items[r], items[nr] = items[nr], items[r]
            self.playlists.set(name, items)
            self._show_playlist()
            self.pl_songs.selectRow(nr)

    # --------------------------------------------------------------- queue
    def _refresh_queue(self):
        o = self.player.order
        self.queue_list.blockSignals(True)
        self.queue_list.clear()
        for i, tid in enumerate(o.queue):
            t = self.player.tracks.get(tid)
            if not t:
                continue
            prefix = "▶  " if i == o.pos else "     "
            it = QListWidgetItem(f"{prefix}{t.title}  —  {t.display_artist}   ({tools.human_time(t.duration)})")
            it.setData(Qt.UserRole, i)
            if i < o.pos:
                it.setForeground(QColor(128, 128, 128))
            self.queue_list.addItem(it)
        self.queue_list.blockSignals(False)
        remaining = sum(self.player.tracks[t].duration for t in o.queue[o.pos + 1:] if t in self.player.tracks)
        self.queue_note.setText(f"{len(o.queue)} songs in the queue · {tools.human_time(remaining)} after this one"
                                + (" · shuffle on (order is chosen as you go)" if o.shuffle else "")
                                + ". Drag to reorder; double-click to jump.")

    def _queue_reordered(self, _parent, start, _end, _dest, row):
        dst = row if row < start else row - 1
        self.player.order.move(start, dst)
        QTimer.singleShot(0, self._refresh_queue)

    def _queue_remove(self):
        rows = sorted((self.queue_list.row(i) for i in self.queue_list.selectedItems()), reverse=True)
        for r in rows:
            if r != self.player.order.pos:
                self.player.order.remove_at(r)
        self._refresh_queue()

    def _queue_clear(self):
        o = self.player.order
        o.queue = o.queue[: o.pos + 1]
        o.reset_shuffle()
        self._refresh_queue()

    # --------------------------------------------------------------- converter
    def _fmt_changed(self):
        spec = FORMATS[self.cv_fmt.currentData()]
        self.cv_q.clear()
        self.cv_q.addItems(spec["qualities"])
        q = self.prefs.get("convert_q")
        self.cv_q.setCurrentText(q if q in spec["qualities"] else spec["default"])
        if tools.ffmpeg_path() and spec["encoder"] not in tools.encoders():
            self.cv_status.setText(f"Your FFmpeg has no {spec['encoder']} encoder; choose another format.") \
                if hasattr(self, "cv_status") else None

    def _pick(self, edit):
        d = QFileDialog.getExistingDirectory(self, "Choose a folder", edit.text())
        if d:
            edit.setText(d)

    def convert_preview(self):
        src, dst = self.cv_src.text().strip(), self.cv_dst.text().strip()
        if not (src and dst and os.path.isdir(src)):
            ui.toast("Choose an existing source folder and a destination folder.")
            return
        self.prefs.update(convert_src=src, convert_dst=dst, convert_fmt=self.cv_fmt.currentData(),
                          convert_q=self.cv_q.currentText(), convert_layout=self.cv_layout.currentData())
        self.cv_status.setText("Reading tags…")
        self.cv_plan_btn.setEnabled(False)

        def done(plan):
            self.cv_plan_btn.setEnabled(True)
            self.plan = plan
            self._show_plan()
            todo = len(plan.todo)
            self.cv_status.setText(f"{len(plan.jobs)} audio files found · {todo} to convert · "
                                   f"{len(plan.jobs) - todo} already converted.")

        def fail(e):
            self.cv_plan_btn.setEnabled(True)
            self.cv_status.setText(str(e))

        run_async(lambda: make_plan(Path(src), Path(dst), self.cv_fmt.currentData(), self.cv_layout.currentData()),
                  done, fail)

    def _show_plan(self):
        jobs = self.plan.jobs if self.plan else []
        self.cv_table.setRowCount(len(jobs))
        src_root = self.cv_src.text()
        dst_root = self.cv_dst.text()
        for r, j in enumerate(jobs):
            self.cv_table.setItem(r, 0, QTableWidgetItem(os.path.relpath(j.src, src_root)))
            self.cv_table.setItem(r, 1, QTableWidgetItem(os.path.relpath(j.dst, dst_root)))
            self.cv_table.setItem(r, 2, QTableWidgetItem(j.message or j.status.capitalize()))

    def convert_start(self):
        if not self.plan:
            self.convert_preview()
            QTimer.singleShot(0, lambda: ui.toast("Check the preview, then press Convert again."))
            return
        if not self.plan.todo:
            ui.toast("Nothing to convert.")
            return
        cover_for = self._designed_cover if self.cv_covers.isChecked() else None
        self.converter = Converter(self.cv_fmt.currentData(), self.cv_q.currentText(), cover_for)
        self.cv_go.setEnabled(False)
        self.cv_stop.setEnabled(True)
        self.cv_prog.setRange(0, len(self.plan.todo))
        conv, plan = self.converter, self.plan
        self.scan_progress.connect(self._cv_progress)

        def work():
            conv.run(plan, lambda i, n, j: self.scan_progress.emit(-1 - i, n))
            return plan

        def done(plan):
            self.scan_progress.disconnect(self._cv_progress)
            self.cv_go.setEnabled(True)
            self.cv_stop.setEnabled(False)
            self._show_plan()
            ok = sum(j.status == "done" for j in plan.jobs)
            bad = sum(j.status == "failed" for j in plan.jobs)
            self.cv_status.setText(f"Finished: {ok} converted, {bad} failed.")
            self.plan = None
            ui.toast(f"Conversion finished: {ok} converted, {bad} failed.")

        def fail(e):
            self.scan_progress.disconnect(self._cv_progress)
            self.cv_go.setEnabled(True)
            self.cv_stop.setEnabled(False)
            self.cv_status.setText(str(e))

        run_async(work, done, fail)

    def _cv_progress(self, i, n):
        if i >= 0:
            return  # library scan signal
        i = -1 - i
        self.cv_prog.setValue(i)
        self.cv_status.setText(f"Converting {i} of {n}…")

    def _designed_cover(self, src, tags):
        key = f"{(tags.get('album_artist') or tags.get('artist') or '').lower()}\x1f{(tags.get('album') or '').lower()}"
        d = self.cover_store.get(key, tags.get("album", ""), tags.get("album_artist") or tags.get("artist", ""),
                                 tags.get("year", ""))
        return covers.to_jpeg(covers.render(d, 800))

    def convert_stop(self):
        if self.converter:
            self.converter.stop()
            self.cv_status.setText("Stopping…")

    # --------------------------------------------------------------- cover designer
    def _fill_cover_albums(self):
        words = self.cd_search.text().lower().split()
        self.cd_albums.clear()
        for key, ts in sorted(self._albums_index().items()):
            t = ts[0]
            text = f"{t.album} — {t.album_artist or t.artist}" + ("" if any(x.has_art for x in ts) else "   · no art")
            if all(w in text.lower() for w in words):
                it = QListWidgetItem(text)
                it.setData(Qt.UserRole, key)
                self.cd_albums.addItem(it)

    def _open_designer(self, key):
        self.tabs.setCurrentIndex(6)
        for i in range(self.cd_albums.count()):
            if self.cd_albums.item(i).data(Qt.UserRole) == key:
                self.cd_albums.setCurrentRow(i)
                return

    def _cover_album_selected(self):
        it = self.cd_albums.currentItem()
        if not it:
            return
        key = it.data(Qt.UserRole)
        ts = self._album_tracks(key)
        if not ts:
            return
        self.cd_album = (key, ts)
        t = ts[0]
        d = self.cover_store.get(key, t.album, t.album_artist or t.artist, t.year)
        self._loading_design = True
        for e, line in zip(self.cd_lines, (d["lines"] + ["", "", ""])[:3]):
            e.setText(line)
        self.cd_bg.setText(d["bg"])
        self.cd_style.set_value(d.get("style", "Gradient"))
        tc = d.get("text", "auto")
        self.cd_text.setCurrentIndex({"auto": 0, "#111111": 1, "#FFFFFF": 2}.get(tc, 3))
        if self.cd_text.currentIndex() == 3:
            self.cd_custom_text = tc
        self._loading_design = False
        self.cd_note.setText(f"{len(ts)} songs in {os.path.dirname(t.path)}")
        self._cover_changed()

    def _design(self) -> dict:
        tc = ["auto", "#111111", "#FFFFFF", self.cd_custom_text][self.cd_text.currentIndex()]
        bg = self.cd_bg.text().strip()
        if not QColor(bg).isValid():
            bg = "#333344"
        return {"bg": QColor(bg).name(), "lines": [e.text() for e in self.cd_lines], "text": tc,
                "style": self.cd_style.value()}

    def _cover_changed(self, *_):
        if getattr(self, "_loading_design", False) or not self.cd_album:
            return
        d = self._design()
        self.cd_preview.setPixmap(QPixmap.fromImage(covers.render(d, 640)))
        self.cover_store.put(self.cd_album[0], d)

    def _cover_defaults(self):
        if self.cd_album:
            t = self.cd_album[1][0]
            for e, v in zip(self.cd_lines, (t.album, t.album_artist or t.artist, t.year)):
                e.setText(v)

    def _pick_bg(self):
        c = QColorDialog.getColor(QColor(self.cd_bg.text() or "#333344"), self, "Background colour")
        if c.isValid():
            self.cd_bg.setText(c.name())

    def _random_bg(self):
        used = {d.get("bg") for d in self.cover_store.data.values()}
        for _ in range(50):
            c = covers.random_colour()
            if c not in used:
                break
        self.cd_bg.setText(c)

    def _text_colour(self, idx):
        if idx == 3:
            c = QColorDialog.getColor(QColor(self.cd_custom_text), self, "Text colour")
            if c.isValid():
                self.cd_custom_text = c.name()
        self._cover_changed()

    def _save_cover(self, data: bytes | None = None):
        if not self.cd_album:
            ui.toast("Choose an album first.")
            return
        folder = Path(os.path.dirname(self.cd_album[1][0].path))
        target = folder / "cover.jpg"
        if target.exists():
            from sibyl.shell.window import ask
            if not ask(self, "Replace cover?", f"{target} already exists. Save the new cover as "
                                               f"{tools.unique_path(target).name} instead?", "Save alongside"):
                return
            target = tools.unique_path(target)
        try:
            target.write_bytes(data or covers.to_jpeg(covers.render(self._design(), 1000)))
        except OSError as e:
            ui.toast(f"Could not save: {e}", 6000)
            return
        (Path(album_cover_cache(self.cd_album[1][0], 256) or "/nonexistent")).unlink(missing_ok=True)
        ui.toast(f"Saved {target.name} in the album folder.")
        self._fill_albums()

    def _find_online(self):
        if not self.cd_album:
            return
        t = self.cd_album[1][0]
        self.cd_note.setText("Searching MusicBrainz and the Cover Art Archive…")

        def done(res):
            data, desc = res
            pm = QPixmap()
            pm.loadFromData(data)
            self.cd_preview.setPixmap(pm)
            self.cd_note.setText(f"Found: {desc}. Save it with the button below, or edit the design to go back.")
            self._online_cover = data
            from sibyl.shell.window import ask
            if ask(self, "Cover found", f"Found a cover for {desc}. Save it as cover.jpg in the album folder?", "Save"):
                self._save_cover(data)

        run_async(lambda: covers.find_online_cover(t.album_artist or t.artist, t.album), done,
                  lambda e: self.cd_note.setText(f"No cover found: {e}"))

    # --------------------------------------------------------------- shell
    def _tab_changed(self, i):
        self.prefs.set("tab", i)
        if i == 4:
            self._refresh_queue()

    def _install_mini_player(self, shell):
        """A small player in the status bar, so music stays in reach from every workspace."""
        w = QWidget()
        self.mini_title = ui.label("", "Faint")
        prev = ui.icon_button("prev", "Previous", self.player.previous, size=14)
        self.mini_play = ui.icon_button("play", "Play or pause", self.player.toggle, size=14)
        nxt = ui.icon_button("next", "Next", self.player.next, size=14)
        w.setLayout(ui.hbox(self.mini_title, prev, self.mini_play, nxt, spacing=2))
        shell.statusBar().addPermanentWidget(w)
        self.player.track_changed.connect(lambda t: self.mini_title.setText(ui_elide(f"♪ {t.title} — {t.display_artist}", 60) if t else ""))
        self.player.state_changed.connect(lambda p: self.mini_play.setIcon(icon("pause" if p else "play")))


    def can_close(self):
        if self.converter and self.converter.proc:
            from sibyl.shell.window import ask
            if not ask(self, "Conversion running", "A music conversion is running. Stop it and quit?", "Stop and quit",
                       "Keep converting"):
                return False
        return True

    def shutdown(self):
        if self.converter:
            self.converter.stop()
        self.player.save_state()
        self.player.stop()
