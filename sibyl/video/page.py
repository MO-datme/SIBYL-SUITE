"""Video workspace: a real player, a converter that explains its choices, and a recoverable queue."""
from __future__ import annotations

import os
import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QGridLayout,
                               QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QProgressBar,
                               QSlider, QSplitter, QStackedLayout, QTableWidget, QTableWidgetItem, QTabWidget,
                               QToolButton, QWidget)

from sibyl.core import paths, tools, ui
from sibyl.core.icons import icon
from sibyl.core.store import Settings
from sibyl.core.worker import run_async
from sibyl.shell.base import WorkspaceBase
from sibyl.video import jobs
from sibyl.video.probe import VIDEO_EXT, probe
from sibyl.video.subtitles import SubtitleTrack


class Bridge(QObject):
    job_updated = Signal(object)


class VideoSurface(QWidget):
    """The picture with a subtitle overlay. Double-click for full screen."""
    double_clicked = Signal()

    def __init__(self):
        super().__init__()
        self.video = QVideoWidget()
        self.video.setStyleSheet("background: black;")
        self.sub = QLabel()
        self.sub.setAlignment(Qt.AlignHCenter | Qt.AlignBottom)
        self.sub.setWordWrap(True)
        self.sub.setStyleSheet("color: white; font-size: 20pt; font-weight: 600; background: rgba(0,0,0,0.0);"
                               "padding-bottom: 28px;")
        self.sub.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay = QStackedLayout(self)
        lay.setStackingMode(QStackedLayout.StackAll)
        lay.addWidget(self.sub)
        lay.addWidget(self.video)
        self.setMinimumHeight(260)

    def mouseDoubleClickEvent(self, e):
        self.double_clicked.emit()


class VideoWorkspace(WorkspaceBase):
    COMMANDS = [("Open a video", "open_dialog"), ("Convert videos", "tab:1"), ("Show conversion queue", "tab:2"),
                ("Start conversion queue", "start_queue"), ("Take a video screenshot", "screenshot")]

    def __init__(self, shell=None):
        super().__init__(shell)
        self.prefs = Settings("video", {"resume": True, "positions": {}, "profile": "av1", "quality": {},
                                        "preset": {}, "audio": "copy", "container": "mkv", "out_dir": "",
                                        "tidy": True, "volume": 0.8})
        self.bridge = Bridge()
        self.bridge.job_updated.connect(self._job_updated)
        self.runner = jobs.QueueRunner(lambda j: self.bridge.job_updated.emit(j))

        page = ui.Page("Video", "Watch, inspect and shrink your videos. Originals are never changed or deleted.")
        self.setLayout(ui.vbox(page))
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._player_tab(), "Player")
        self.tabs.addTab(self._convert_tab(), "Convert")
        self.tabs.addTab(self._queue_tab(), "Queue")
        page.add(self.tabs, stretch=1)
        self.setAcceptDrops(True)
        self._refresh_queue()
        QTimer.singleShot(0, self._fill_profiles)

    # ================================================================= player
    def _player_tab(self):
        w = QWidget()
        self.media = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(float(self.prefs.get("volume")))
        self.media.setAudioOutput(self.audio)
        self.surface = VideoSurface()
        self.media.setVideoOutput(self.surface.video)
        self.surface.double_clicked.connect(self.toggle_fullscreen)
        self.playlist = QListWidget()
        self.playlist.setMaximumWidth(280)
        self.playlist.itemDoubleClicked.connect(lambda it: self.open_file(it.data(Qt.UserRole)))
        self.empty = ui.EmptyState("video", "Open a video", "Drag a file here, or choose Open. Plays MKV, MP4, WebM, "
                                   "MOV, AVI and more, including AV1 and HEVC.",
                                   ui.button("Open video…", "folder", self.open_dialog, primary=True))

        self.play_btn = QToolButton()
        self.play_btn.setObjectName("PlayButton")
        self.play_btn.setIcon(icon("play", "#FFFFFF"))
        self.play_btn.clicked.connect(self.toggle)
        self.seek = QSlider(Qt.Horizontal)
        self.seek.setRange(0, 10000)
        self.seek.sliderReleased.connect(lambda: self.media.setPosition(int(self.media.duration() * self.seek.value() / 10000)))
        self.t_now, self.t_end = ui.label("0:00", "Faint"), ui.label("0:00", "Faint")
        self.speed = QComboBox()
        for r in ("0.5×", "0.75×", "1×", "1.25×", "1.5×", "2×"):
            self.speed.addItem(r, float(r[:-1]))
        self.speed.setCurrentIndex(2)
        self.speed.currentIndexChanged.connect(lambda _: self.media.setPlaybackRate(self.speed.currentData()))
        self.audio_btn = ui.icon_button("volume", "Audio track")
        self.audio_btn.clicked.connect(self._audio_menu)
        self.sub_btn = ui.icon_button("subtitles", "Subtitles")
        self.sub_btn.clicked.connect(self._subtitle_menu)
        self.vol = QSlider(Qt.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setFixedWidth(100)
        self.vol.setValue(int(self.audio.volume() * 100))
        self.vol.valueChanged.connect(lambda v: (self.audio.setVolume(v / 100), self.prefs.data.update(volume=v / 100)))
        self.ab_btn = ui.button("A–B", None, self.ab_repeat, flat=True, tip="Loop between two points (press twice)")
        controls = ui.hbox(
            ui.icon_button("folder", "Open video (Ctrl+O)", self.open_dialog),
            ui.icon_button("prev", "Back 10 seconds (←)", lambda: self.skip(-10)),
            self.play_btn,
            ui.icon_button("next", "Forward 10 seconds (→)", lambda: self.skip(10)),
            self.t_now, self.seek, self.t_end, self.speed, self.ab_btn,
            ui.icon_button("camera", "Save a screenshot (S)", self.screenshot),
            self.sub_btn, self.audio_btn, self.vol,
            ui.icon_button("fullscreen", "Full screen (F)", self.toggle_fullscreen), spacing=6)
        self.info_label = ui.label("", "Faint", wrap=True)
        left = QWidget()
        self.video_stack = QStackedLayout()
        self.video_stack.addWidget(self.empty)
        self.video_stack.addWidget(self.surface)
        lv = ui.vbox(spacing=8)
        lv.addLayout(self.video_stack, 1)
        lv.addLayout(controls)
        lv.addWidget(self.info_label)
        left.setLayout(lv)
        right = QWidget()
        self.compare_btn = ui.button("Compare with…", "eye", self.choose_compare,
                                     tip="Switch between two files at the same moment with C")
        right.setLayout(ui.vbox(ui.label("Playlist", "SectionTitle"), self.playlist,
                                ui.hbox(ui.button("Add…", "plus", self.open_dialog),
                                        ui.button("Clear", "trash", self.playlist.clear)),
                                self.compare_btn))
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(0, 1)
        w.setLayout(ui.vbox(split, margins=(0, 12, 0, 0)))

        self.media.positionChanged.connect(self._pos)
        self.media.durationChanged.connect(lambda d: self.t_end.setText(tools.human_time(d / 1000)))
        self.media.playbackStateChanged.connect(
            lambda s: self.play_btn.setIcon(icon("pause" if s == QMediaPlayer.PlayingState else "play", "#FFFFFF")))
        self.media.mediaStatusChanged.connect(self._status)
        self.media.errorOccurred.connect(lambda _e, m: ui.toast(f"Cannot play: {m}", 6000))
        self.current_file = ""
        self.ext_sub: SubtitleTrack | None = None
        self.ab = [None, None]
        self.compare_file = ""
        for seq, fn in (("Space", self.toggle), ("Left", lambda: self.skip(-5)), ("Right", lambda: self.skip(5)),
                        ("F", self.toggle_fullscreen), ("S", self.screenshot), ("C", self.swap_compare),
                        ("Ctrl+O", self.open_dialog), (",", lambda: self.frame_step(-1)),
                        (".", lambda: self.frame_step(1)), ("Z", lambda: self._sub_offset(-0.1)),
                        ("X", lambda: self._sub_offset(0.1)), ("M", lambda: self.audio.setMuted(not self.audio.isMuted()))):
            QShortcut(QKeySequence(seq), w, activated=fn, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Escape"), self.surface, activated=self.leave_fullscreen, context=Qt.WidgetWithChildrenShortcut)
        return w

    def open_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Open video", self.prefs.get("last_dir", ""),
                                                "Video files (" + " ".join("*" + e for e in sorted(VIDEO_EXT)) + ");;All files (*)")
        if files:
            self.prefs.set("last_dir", os.path.dirname(files[0]))
            for f in files:
                self._add_to_playlist(f)
            self.open_file(files[0])

    def _add_to_playlist(self, f):
        for i in range(self.playlist.count()):
            if self.playlist.item(i).data(Qt.UserRole) == f:
                return
        it = QListWidgetItem(os.path.basename(f))
        it.setData(Qt.UserRole, f)
        it.setToolTip(f)
        self.playlist.addItem(it)

    def open_file(self, f, start_ms: int | None = None):
        self._remember_position()
        self.current_file = f
        self._add_to_playlist(f)
        self.video_stack.setCurrentIndex(1)
        self.ext_sub = None
        self.surface.sub.clear()
        self.ab = [None, None]
        self.ab_btn.setText("A–B")
        self.media.setSource(QUrl.fromLocalFile(f))
        pos = start_ms
        if pos is None and self.prefs.get("resume"):
            pos = self.prefs.get("positions").get(f)
        self._pending_pos = pos or 0
        self.media.play()
        self.tabs.setCurrentIndex(0)
        # look for a matching .srt beside the video
        stem = os.path.splitext(f)[0]
        for ext in (".srt", ".en.srt", ".vtt"):
            if os.path.exists(stem + ext):
                self._load_sub(stem + ext, quiet=True)
                break
        run_async(lambda: probe(f), lambda info: self.info_label.setText(
            f"{os.path.basename(f)} · {info.summary()}" + (" · HDR shown without tone mapping may look washed out"
                                                            if info.hdr else "")) if self.current_file == f else None)

    def _status(self, s):
        if s in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia) and getattr(self, "_pending_pos", 0):
            if self._pending_pos < self.media.duration() - 10_000:
                self.media.setPosition(self._pending_pos)
                ui.toast(f"Resumed at {tools.human_time(self._pending_pos / 1000)}.")
            self._pending_pos = 0
        elif s == QMediaPlayer.EndOfMedia:
            self.prefs.get("positions").pop(self.current_file, None)
            row = next((i for i in range(self.playlist.count())
                        if self.playlist.item(i).data(Qt.UserRole) == self.current_file), -1)
            if 0 <= row < self.playlist.count() - 1:
                self.open_file(self.playlist.item(row + 1).data(Qt.UserRole), 0)

    def _pos(self, ms):
        d = self.media.duration()
        if d and not self.seek.isSliderDown():
            self.seek.setValue(int(ms / d * 10000))
        self.t_now.setText(tools.human_time(ms / 1000))
        if self.ext_sub:
            text = self.ext_sub.at(ms / 1000)
            if text != self.surface.sub.text():
                self.surface.sub.setText(text)
        a, b = self.ab
        if a is not None and b is not None and ms >= b:
            self.media.setPosition(a)

    def toggle(self):
        if not self.current_file:
            self.open_dialog()
        elif self.media.playbackState() == QMediaPlayer.PlayingState:
            self.media.pause()
        else:
            self.media.play()

    def skip(self, s):
        self.media.setPosition(max(0, self.media.position() + int(s * 1000)))

    def frame_step(self, n):
        self.media.pause()
        fps = 24.0
        self.media.setPosition(max(0, self.media.position() + int(n * 1000 / fps)))

    def ab_repeat(self):
        pos = self.media.position()
        if self.ab[0] is None:
            self.ab = [pos, None]
            self.ab_btn.setText(f"A {tools.human_time(pos / 1000)} –")
        elif self.ab[1] is None and pos > self.ab[0]:
            self.ab[1] = pos
            self.ab_btn.setText("A–B on")
        else:
            self.ab = [None, None]
            self.ab_btn.setText("A–B")

    def screenshot(self):
        frame = self.surface.video.videoSink().videoFrame()
        img = frame.toImage() if frame.isValid() else None
        if img is None or img.isNull():
            ui.toast("No picture to save yet.")
            return
        folder = Path(self.prefs.get("shot_dir") or paths.folder("data", "screenshots"))
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{Path(self.current_file).stem} {tools.human_time(self.media.position() / 1000).replace(':', '.')}.png"
        out = tools.unique_path(folder / tools.safe_filename(name))
        img.save(str(out))
        ui.toast(f"Screenshot saved: {out}")

    def toggle_fullscreen(self):
        if self.surface.isFullScreen():
            self.leave_fullscreen()
        else:
            self._surface_parent = self.surface.parentWidget()
            self.surface.setParent(None)
            self.surface.showFullScreen()
            self.surface.setFocus()
            for seq, fn in (("Escape", self.leave_fullscreen), ("F", self.leave_fullscreen), ("Space", self.toggle),
                            ("Left", lambda: self.skip(-5)), ("Right", lambda: self.skip(5))):
                QShortcut(QKeySequence(seq), self.surface, activated=fn)

    def leave_fullscreen(self):
        if self.surface.isFullScreen():
            self.surface.showNormal()
            self.video_stack.insertWidget(1, self.surface)
            self.video_stack.setCurrentIndex(1)

    def _audio_menu(self):
        m = QMenu(self)
        tracks = self.media.audioTracks()
        if not tracks:
            m.addAction("No audio tracks").setEnabled(False)
        for i, md in enumerate(tracks):
            lang = md.stringValue(md.Key.Language) or ""
            title = md.stringValue(md.Key.Title) or f"Track {i + 1}"
            a = m.addAction(f"{title} {('(' + lang + ')') if lang else ''}", lambda i=i: self.media.setActiveAudioTrack(i))
            a.setCheckable(True)
            a.setChecked(i == self.media.activeAudioTrack())
        m.exec(self.audio_btn.mapToGlobal(self.audio_btn.rect().bottomLeft()))

    def _subtitle_menu(self):
        m = QMenu(self)
        off = m.addAction("Off", lambda: (self.media.setActiveSubtitleTrack(-1), self._clear_ext_sub()))
        off.setCheckable(True)
        off.setChecked(self.media.activeSubtitleTrack() < 0 and not self.ext_sub)
        for i, md in enumerate(self.media.subtitleTracks()):
            lang = md.stringValue(md.Key.Language) or ""
            title = md.stringValue(md.Key.Title) or f"Subtitle {i + 1}"
            a = m.addAction(f"{title} {('(' + lang + ')') if lang else ''}",
                            lambda i=i: (self._clear_ext_sub(), self.media.setActiveSubtitleTrack(i)))
            a.setCheckable(True)
            a.setChecked(i == self.media.activeSubtitleTrack())
        m.addSeparator()
        m.addAction("Load subtitle file…", self._choose_sub)
        if self.ext_sub:
            m.addAction(f"Timing: {self.ext_sub.offset:+.1f} s (Z / X to adjust)").setEnabled(False)
        m.exec(self.sub_btn.mapToGlobal(self.sub_btn.rect().bottomLeft()))

    def _choose_sub(self):
        f, _ = QFileDialog.getOpenFileName(self, "Load subtitles", os.path.dirname(self.current_file),
                                           "Subtitles (*.srt *.vtt)")
        if f:
            self._load_sub(f)

    def _load_sub(self, f, quiet=False):
        try:
            self.ext_sub = SubtitleTrack(f)
            self.media.setActiveSubtitleTrack(-1)
            if not quiet:
                ui.toast(f"Loaded {len(self.ext_sub.cues)} subtitles. Z and X adjust timing.")
        except (OSError, ValueError) as e:
            ui.toast(f"Could not read subtitles: {e}")

    def _clear_ext_sub(self):
        self.ext_sub = None
        self.surface.sub.clear()

    def _sub_offset(self, d):
        if self.ext_sub:
            self.ext_sub.offset += d
            ui.toast(f"Subtitle timing {self.ext_sub.offset:+.1f} s", 1200)

    def choose_compare(self):
        f, _ = QFileDialog.getOpenFileName(self, "Compare with", os.path.dirname(self.current_file or ""))
        if f:
            self.compare_file = f
            ui.toast("Press C to switch between the two files at the same moment.")

    def swap_compare(self):
        if not (self.compare_file and self.current_file):
            return
        pos = self.media.position()
        a, b = self.current_file, self.compare_file
        self.compare_file = a
        self.open_file(b, pos)
        ui.toast(f"Showing {os.path.basename(b)}", 1500)

    def _remember_position(self):
        if self.current_file and self.prefs.get("resume"):
            pos = self.media.position()
            positions = self.prefs.get("positions")
            if pos > 30_000:
                positions[self.current_file] = pos
            if len(positions) > 300:
                for k in list(positions)[:-300]:
                    positions.pop(k)
            self.prefs.save()

    # ================================================================= convert
    def _convert_tab(self):
        w = QWidget()
        self.cv_files = QTableWidget(0, 3)
        self.cv_files.setHorizontalHeaderLabels(["File", "What is inside", "Output name"])
        self.cv_files.verticalHeader().hide()
        self.cv_files.setShowGrid(False)
        self.cv_files.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.cv_files.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hh = self.cv_files.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        self.cv_info: dict[str, object] = {}

        self.profile = QComboBox()
        self.profile_note = ui.label("", "Muted", wrap=True)
        self.quality = QSlider(Qt.Horizontal)
        self.quality_label = ui.label("", "Faint")
        self.preset = QComboBox()
        self.audio_mode = QComboBox()
        for k, v in jobs.AUDIO_MODES.items():
            self.audio_mode.addItem(v, k)
        self.audio_mode.setCurrentIndex(max(0, self.audio_mode.findData(self.prefs.get("audio"))))
        self.container = QComboBox()
        for k, v in jobs.CONTAINERS.items():
            self.container.addItem(v, k)
        self.container.setCurrentIndex(max(0, self.container.findData(self.prefs.get("container"))))
        self.out_dir = QLineEdit(self.prefs.get("out_dir"))
        self.out_dir.setPlaceholderText("Same folder as each source")
        self.tidy = QCheckBox("Tidy names (Show - S01E02, Film (2019))")
        self.tidy.setChecked(bool(self.prefs.get("tidy")))
        self.est_label = ui.label("", "Muted", wrap=True)
        self.profile.currentIndexChanged.connect(self._profile_changed)
        self.quality.valueChanged.connect(self._quality_changed)
        for wdg in (self.container, self.audio_mode):
            wdg.currentIndexChanged.connect(lambda _: self._refresh_names())
        self.tidy.toggled.connect(lambda _: self._refresh_names())
        self.out_dir.textChanged.connect(lambda _: self._refresh_names())

        settings = ui.Card("How to convert")
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.addWidget(ui.label("Profile"), 0, 0)
        grid.addWidget(self.profile, 0, 1, 1, 3)
        grid.addWidget(self.profile_note, 1, 1, 1, 3)
        grid.addWidget(ui.label("Quality"), 2, 0)
        grid.addWidget(self.quality, 2, 1, 1, 2)
        grid.addWidget(self.quality_label, 2, 3)
        grid.addWidget(ui.label("Speed"), 3, 0)
        grid.addWidget(self.preset, 3, 1)
        grid.addWidget(ui.label("Audio"), 4, 0)
        grid.addWidget(self.audio_mode, 4, 1)
        grid.addWidget(ui.label("Container"), 5, 0)
        grid.addWidget(self.container, 5, 1)
        grid.addWidget(ui.label("Save to"), 6, 0)
        grid.addWidget(self.out_dir, 6, 1, 1, 2)
        grid.addWidget(ui.button("Browse…", "folder", self._pick_out), 6, 3)
        grid.addWidget(self.tidy, 7, 1, 1, 3)
        grid.setColumnStretch(2, 1)
        settings.add(grid)
        settings.add(ui.hbox(ui.button("Estimate size", "target", self.estimate,
                                       tip="Encodes 20 seconds from the middle of the first selected file"),
                             ui.button("Add to queue", "queue", self.add_to_queue, primary=True), "stretch"),
                     self.est_label)

        files = ui.Card("Files")
        files.add_action(ui.button("Add files…", "plus", self.add_files))
        files.add_action(ui.button("Add folder…", "folder", self.add_folder))
        files.add_action(ui.button("Remove", "minus", self._remove_files))
        files.add(self.cv_files)
        split = QSplitter(Qt.Vertical)
        split.addWidget(files)
        split.addWidget(settings)
        split.setSizes([300, 360])
        w.setLayout(ui.vbox(split, margins=(0, 12, 0, 0)))
        return w

    def _fill_profiles(self):
        def work():
            av = jobs.available_profiles()
            return {k: v for k, v in av.items() if not v.get("gpu") or jobs.gpu_works(k)}

        def done(av):
            self.profile.clear()
            if not av:
                self.profile.addItem("FFmpeg not found — see Settings › Components", None)
                return
            for k, v in av.items():
                self.profile.addItem(v["label"], k)
            self.profile.setCurrentIndex(max(0, self.profile.findData(self.prefs.get("profile"))))
            self._profile_changed()

        run_async(work, done)

    def _profile_changed(self, *_):
        key = self.profile.currentData()
        if not key:
            return
        spec = jobs.PROFILES[key]
        flag, lo, hi, default = spec["q"]
        self.quality.blockSignals(True)
        self.quality.setRange(lo, hi)
        self.quality.setInvertedAppearance(True)
        self.quality.setValue(int(self.prefs.get("quality").get(key, default)))
        self.quality.blockSignals(False)
        self._quality_changed(self.quality.value())
        self.preset.clear()
        self.preset.addItems(spec["presets"])
        self.preset.setCurrentText(self.prefs.get("preset").get(key, spec["preset"]))
        self.profile_note.setText(spec["note"])
        self._refresh_names()

    def _quality_changed(self, v):
        key = self.profile.currentData()
        if not key:
            return
        spec = jobs.PROFILES[key]
        lo, hi, default = spec["q"][1:]
        frac = (v - lo) / (hi - lo)
        words = ("near-lossless, large" if frac < 0.2 else "very high quality" if frac < 0.4 else
                 "balanced" if frac < 0.6 else "small, visible softening" if frac < 0.8 else "smallest, lower quality")
        self.quality_label.setText(f"{spec['q'][0].lstrip('-')} {v} · {words}" + (" (default)" if v == default else ""))

    def _pick_out(self):
        d = QFileDialog.getExistingDirectory(self, "Save converted videos in", self.out_dir.text())
        if d:
            self.out_dir.setText(d)

    def add_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Choose videos", self.prefs.get("last_dir", ""),
                                                "Video files (" + " ".join("*" + e for e in sorted(VIDEO_EXT)) + ")")
        for f in files:
            self._add_convert_file(f)

    def add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Choose a folder of videos")
        if not d:
            return
        for root, _ds, names in os.walk(d):
            for n in sorted(names):
                if os.path.splitext(n)[1].lower() in VIDEO_EXT and ".partial." not in n:
                    self._add_convert_file(os.path.join(root, n))

    def _add_convert_file(self, f):
        if f in self.cv_info:
            return
        self.cv_info[f] = None
        r = self.cv_files.rowCount()
        self.cv_files.insertRow(r)
        it = QTableWidgetItem(os.path.basename(f))
        it.setData(Qt.UserRole, f)
        it.setToolTip(f)
        self.cv_files.setItem(r, 0, it)
        self.cv_files.setItem(r, 1, QTableWidgetItem("Reading…"))
        self.cv_files.setItem(r, 2, QTableWidgetItem(""))

        def done(info):
            self.cv_info[f] = info
            for row in range(self.cv_files.rowCount()):
                if self.cv_files.item(row, 0).data(Qt.UserRole) == f:
                    text = info.error or info.summary()
                    cell = QTableWidgetItem(("⚠ HDR: will be refused · " if info.hdr else "") + text)
                    self.cv_files.setItem(row, 1, cell)
            self._refresh_names()

        run_async(lambda: probe(f), done)
        self._refresh_names()

    def _remove_files(self):
        for r in sorted({i.row() for i in self.cv_files.selectedIndexes()}, reverse=True):
            self.cv_info.pop(self.cv_files.item(r, 0).data(Qt.UserRole), None)
            self.cv_files.removeRow(r)

    def _refresh_names(self):
        key = self.profile.currentData()
        if not key:
            return
        codec = jobs.PROFILES[key]["codec"]
        for r in range(self.cv_files.rowCount()):
            f = self.cv_files.item(r, 0).data(Qt.UserRole)
            out = jobs.output_path(f, self.out_dir.text().strip(), self.container.currentData(), codec,
                                   self.tidy.isChecked())
            self.cv_files.setItem(r, 2, QTableWidgetItem(out.name))

    def _make_job(self, f) -> jobs.Job | None:
        key = self.profile.currentData()
        if not key:
            return None
        codec = jobs.PROFILES[key]["codec"]
        dst = jobs.output_path(f, self.out_dir.text().strip(), self.container.currentData(), codec,
                               self.tidy.isChecked())
        return jobs.Job(f, str(dst), key, self.quality.value(), self.preset.currentText(),
                        self.audio_mode.currentData(), self.container.currentData())

    def _save_choices(self):
        key = self.profile.currentData()
        q = self.prefs.get("quality")
        q[key] = self.quality.value()
        p = self.prefs.get("preset")
        p[key] = self.preset.currentText()
        self.prefs.update(profile=key, quality=q, preset=p, audio=self.audio_mode.currentData(),
                          container=self.container.currentData(), out_dir=self.out_dir.text().strip(),
                          tidy=self.tidy.isChecked())

    def add_to_queue(self):
        rows = sorted({i.row() for i in self.cv_files.selectedIndexes()}) or list(range(self.cv_files.rowCount()))
        if not rows:
            ui.toast("Add some videos first.")
            return
        self._save_choices()
        n = 0
        for r in rows:
            f = self.cv_files.item(r, 0).data(Qt.UserRole)
            job = self._make_job(f)
            if job:
                self.runner.add(job)
                n += 1
        for r in sorted(rows, reverse=True):
            self.cv_info.pop(self.cv_files.item(r, 0).data(Qt.UserRole), None)
            self.cv_files.removeRow(r)
        self._refresh_queue()
        self.tabs.setCurrentIndex(2)
        ui.toast(f"Added {n} videos to the queue. Press Start when you are ready.")

    def estimate(self):
        rows = sorted({i.row() for i in self.cv_files.selectedIndexes()}) or ([0] if self.cv_files.rowCount() else [])
        if not rows:
            ui.toast("Add a video first.")
            return
        f = self.cv_files.item(rows[0], 0).data(Qt.UserRole)
        job = self._make_job(f)
        if not job:
            return
        self.est_label.setText(f"Encoding a 20-second sample of {os.path.basename(f)}…")

        def done(r):
            self.est_label.setText(
                f"Estimated output: about {tools.human_size(r['size'])} (source {tools.human_size(r['src_size'])}, "
                f"{(1 - r['ratio']) * 100:.0f}% smaller) · about {tools.human_time(r['time'])} to convert on this "
                f"computer. Based on a {r['sample']:.0f}-second sample, so treat it as a guide.")

        run_async(lambda: jobs.estimate(job), done, lambda e: self.est_label.setText(f"Could not estimate: {e}"))

    # ================================================================= queue
    def _queue_tab(self):
        w = QWidget()
        self.q_table = QTableWidget(0, 5)
        self.q_table.setHorizontalHeaderLabels(["Video", "Profile", "Progress", "Status", "Result"])
        self.q_table.verticalHeader().hide()
        self.q_table.verticalHeader().setDefaultSectionSize(34)
        self.q_table.setShowGrid(False)
        self.q_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.q_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hh = self.q_table.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        self.q_table.setColumnWidth(1, 150)
        self.q_table.setColumnWidth(2, 160)
        self.q_table.setColumnWidth(4, 170)
        self.q_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.q_table.customContextMenuRequested.connect(self._queue_menu)
        self.q_start = ui.button("Start", "play", self.start_queue, primary=True)
        self.q_pause = ui.button("Pause after this video", "pause", self.pause_queue)
        self.q_summary = ui.label("", "Muted", wrap=True)
        bar = ui.hbox(self.q_start, self.q_pause,
                      ui.button("Cancel current", "stop", self.cancel_current),
                      "stretch",
                      ui.icon_button("up", "Move up", lambda: self._move(-1)),
                      ui.icon_button("down", "Move down", lambda: self._move(1)),
                      ui.button("Retry failed", "refresh", self._retry_all),
                      ui.button("Clear finished", "trash", self._clear_finished))
        w.setLayout(ui.vbox(bar, self.q_summary, self.q_table,
                            ui.hbox(ui.button("Open log", "file", self._open_log),
                                    ui.button("Copy diagnostics", "copy", self._copy_diag),
                                    ui.button("Compare source and result", "eye", self._compare_job),
                                    ui.button("Open output folder", "folder", self._open_output), "stretch"),
                            margins=(0, 12, 0, 0)))
        self.q_bars: dict[str, QProgressBar] = {}
        return w

    def _refresh_queue(self):
        rows = self.runner.jobs
        self.q_table.setRowCount(len(rows))
        self.q_bars = {}
        for r, j in enumerate(rows):
            it = QTableWidgetItem(j.name)
            it.setData(Qt.UserRole, j.id)
            it.setToolTip(f"{j.src}\n→ {j.dst}")
            self.q_table.setItem(r, 0, it)
            spec = jobs.PROFILES.get(j.profile, {})
            self.q_table.setItem(r, 1, QTableWidgetItem(f"{spec.get('codec', j.profile)} q{j.quality} · {j.container.upper()}"))
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setValue(int(j.progress * 1000))
            holder = QWidget()
            holder.setLayout(ui.vbox(bar, margins=(4, 12, 8, 12)))
            self.q_table.setCellWidget(r, 2, holder)
            self.q_bars[j.id] = bar
            self._set_row(r, j)
        self._summary()

    def _set_row(self, r, j):
        status = {"waiting": "Waiting", "running": "Converting", "done": "Done", "failed": "Failed",
                  "cancelled": "Cancelled"}[j.status]
        if j.status == "running" and j.eta is not None:
            status += f" · {j.progress * 100:.0f}% · {j.speed or ''} · {tools.human_time(j.eta)} left"
        elif j.message:
            status += f" · {j.message}"
        item = QTableWidgetItem(status)
        item.setToolTip(j.message)
        self.q_table.setItem(r, 3, item)
        self.q_table.setItem(r, 4, QTableWidgetItem(
            f"{tools.human_size(j.out_size)} ({j.saving()})" if j.status == "done" else ""))

    def _job_updated(self, job):
        ids = [self.q_table.item(r, 0).data(Qt.UserRole) for r in range(self.q_table.rowCount())]
        if job.id not in ids:
            self._refresh_queue()
            return
        r = ids.index(job.id)
        bar = self.q_bars.get(job.id)
        if bar:
            bar.setValue(int(job.progress * 1000))
        self._set_row(r, job)
        self._summary()
        if job.status in ("done", "failed") and not self.runner.running:
            QTimer.singleShot(300, self._summary)
        if job.status == "done":
            ui.toast(f"Converted {job.name}: {job.saving()}")

    def _summary(self):
        js = self.runner.jobs
        c = {s: sum(j.status == s for j in js) for s in ("waiting", "running", "done", "failed", "cancelled")}
        saved = sum(j.src_size - j.out_size for j in js if j.status == "done" and j.src_size)
        running = self.runner.running
        self.q_start.setEnabled(not running and c["waiting"] > 0)
        self.q_pause.setEnabled(running)
        self.q_summary.setText(
            f"{c['waiting']} waiting · {c['running']} converting · {c['done']} done · {c['failed']} failed"
            + (f" · {tools.human_size(saved)} saved so far" if saved > 0 else "")
            + (" · the queue will pause after the current video" if running and self.runner.pause_after else "")
            + (". Nothing starts on its own: press Start." if not running and c["waiting"] else ""))
        if self.shell is not None and hasattr(self.shell, "sidebar"):
            b = self.shell.sidebar.buttons.get("video")
            if b and not self.shell.sidebar.collapsed:
                b.setText("  Video" + (f"   · {c['running'] + c['waiting']}" if running else ""))

    def start_queue(self):
        if not tools.ffmpeg_path():
            ui.toast("FFmpeg is needed. Open Settings › Components to install it.", 6000)
            return
        self.runner.start()
        QTimer.singleShot(200, self._summary)

    def pause_queue(self):
        self.runner.pause_after = True
        self._summary()

    def cancel_current(self):
        if self.runner.current:
            self.runner.cancel_current()

    def _selected_job(self):
        r = self.q_table.currentRow()
        if r < 0:
            return None
        jid = self.q_table.item(r, 0).data(Qt.UserRole)
        return next((j for j in self.runner.jobs if j.id == jid), None)

    def _move(self, d):
        j = self._selected_job()
        if j:
            r = self.q_table.currentRow()
            self.runner.move(j.id, d)
            self._refresh_queue()
            self.q_table.selectRow(max(0, min(self.q_table.rowCount() - 1, r + d)))

    def _retry_all(self):
        for j in self.runner.jobs:
            self.runner.retry(j.id)
        self._refresh_queue()

    def _clear_finished(self):
        self.runner.clear_finished()
        self._refresh_queue()

    def _queue_menu(self, pos):
        j = self._selected_job()
        if not j:
            return
        m = QMenu(self)
        if j.status in ("failed", "cancelled"):
            m.addAction(icon("refresh"), "Retry", lambda: (self.runner.retry(j.id), self._refresh_queue()))
        if j.status != "running":
            m.addAction(icon("minus"), "Remove from queue", lambda: (self.runner.remove(j.id), self._refresh_queue()))
        else:
            m.addAction(icon("stop"), "Cancel", self.cancel_current)
        m.addAction(icon("play"), "Play source", lambda: self.open_file(j.src))
        if j.status == "done":
            m.addAction(icon("play"), "Play result", lambda: self.open_file(j.dst))
            m.addAction(icon("eye"), "Compare source and result", self._compare_job)
        m.addAction(icon("file"), "Open log", self._open_log)
        m.exec(self.q_table.viewport().mapToGlobal(pos))

    def _open_log(self):
        j = self._selected_job()
        if j and j.log and os.path.exists(j.log):
            tools.open_path(j.log)
        else:
            tools.open_path(jobs.LOG_DIR)

    def _open_output(self):
        j = self._selected_job()
        tools.open_path(os.path.dirname(j.dst) if j else (self.out_dir.text() or paths.folder("data")))

    def _copy_diag(self):
        import platform
        lines = [f"Sibyl Suite video diagnostics · {time.strftime('%Y-%m-%d %H:%M')}",
                 f"OS: {platform.platform()}", f"FFmpeg: {tools.ffmpeg_path()} · {tools.ffmpeg_version()}",
                 f"FFprobe: {tools.ffprobe_path()}",
                 "Encoders: " + ", ".join(sorted(e for e in tools.encoders() if any(
                     x in e for x in ("av1", "265", "264", "hevc", "opus", "aac"))))]
        j = self._selected_job()
        if j:
            lines += [f"Job: {j.src} → {j.dst}", f"Profile: {j.profile} q{j.quality} preset {j.preset} audio {j.audio}",
                      f"Status: {j.status} · {j.message}"]
            if j.log and os.path.exists(j.log):
                with open(j.log, encoding="utf-8", errors="replace") as fh:
                    lines += ["--- log tail ---"] + fh.read().splitlines()[-30:]
        QApplication.clipboard().setText("\n".join(lines))
        ui.toast("Diagnostics copied. Paths are included; check before sharing.")

    def _compare_job(self):
        j = self._selected_job()
        if not j or j.status != "done":
            ui.toast("Choose a finished video.")
            return
        self.compare_file = j.src
        self.open_file(j.dst)
        ui.toast("Playing the result. Press C to switch to the source at the same moment.")

    # ================================================================= shell
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        files = [u.toLocalFile() for u in e.mimeData().urls()]
        vids = [f for f in files if os.path.splitext(f)[1].lower() in VIDEO_EXT]
        if self.tabs.currentIndex() == 1:
            for f in vids:
                self._add_convert_file(f)
        elif vids:
            for f in vids:
                self._add_to_playlist(f)
            self.open_file(vids[0])

    def deactivated(self):
        if self.media.playbackState() == QMediaPlayer.PlayingState:
            self.media.pause()


    def can_close(self):
        if self.runner.current:
            from sibyl.shell.window import ask
            if not ask(self, "Conversion running", f"{self.runner.current.name} is being converted. Stop it and quit? "
                       "It will be waiting in the queue next time.", "Stop and quit", "Keep converting"):
                return False
        return True

    def shutdown(self):
        self._remember_position()
        self.runner.stop_all()
        if self.runner.thread:
            self.runner.thread.join(timeout=8)
        for j in self.runner.jobs:
            if j.status == "cancelled" and j.message == "Cancelled" and j.finished and time.time() - j.finished < 15:
                j.status, j.message, j.progress = "waiting", "Stopped when Sibyl closed; press Start to run it again", 0
        self.runner.save()
        self.media.stop()
