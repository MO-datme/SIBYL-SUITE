"""The audio engine: Qt Multimedia playback driven by PlayOrder."""
from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from sibyl.core.store import Settings
from sibyl.music.library import Library, Track
from sibyl.music.order import REPEAT_MODES, PlayOrder


class Player(QObject):
    track_changed = Signal(object)        # Track or None
    state_changed = Signal(bool)          # playing?
    position_changed = Signal(float, float)
    queue_changed = Signal()
    modes_changed = Signal()
    error = Signal(str)

    def __init__(self, library: Library):
        super().__init__()
        self.library = library
        self.prefs = Settings("music_player", {"volume": 0.7, "shuffle": False, "repeat": "off", "queue": [],
                                               "pos": -1, "resume_ms": 0})
        self.media = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.media.setAudioOutput(self.audio)
        self.audio.setVolume(float(self.prefs.get("volume")))
        self.order = PlayOrder()
        self.order.shuffle = bool(self.prefs.get("shuffle"))
        self.order.repeat = self.prefs.get("repeat") if self.prefs.get("repeat") in REPEAT_MODES else "off"
        self.tracks: dict[int, Track] = {}
        self.current: Track | None = None
        self._counted = False
        self.media.mediaStatusChanged.connect(self._status)
        self.media.playbackStateChanged.connect(lambda s: self.state_changed.emit(s == QMediaPlayer.PlayingState))
        self.media.positionChanged.connect(self._pos)
        self.media.errorOccurred.connect(lambda _e, msg: self.error.emit(msg or "Playback error"))
        self._ff_timer = QTimer(self, interval=250, timeout=self._fast_forward_step)

    def refresh_tracks(self, tracks: list[Track]) -> None:
        self.tracks = {t.id: t for t in tracks}
        self.order.album_of = {t.id: t.album_key for t in tracks}
        self.order.queue = [i for i in self.order.queue if i in self.tracks]
        if not self.order.queue and self.prefs.get("queue"):
            q = [i for i in self.prefs.get("queue") if i in self.tracks]
            if q:
                self.order.queue = q
                self.order.pos = min(max(0, self.prefs.get("pos")), len(q) - 1)
                self._load(self.order.current, autoplay=False, start_ms=int(self.prefs.get("resume_ms") or 0))
        self.queue_changed.emit()

    # control ---------------------------------------------------------------
    def play_list(self, ids: list[int], start: int = 0) -> None:
        self.order.set_queue(ids, start)
        if self.order.shuffle:
            self.order._bag = [i for i in range(len(ids)) if i != start]
            self.order.rng.shuffle(self.order._bag)
            self.order._bag_started = True
        self._load(self.order.current)
        self.queue_changed.emit()

    def enqueue(self, ids: list[int], next_up: bool = False) -> None:
        was_empty = self.order.current is None
        self.order.enqueue(ids, next_up)
        if was_empty:
            self._load(self.order.current)
        self.queue_changed.emit()

    def jump(self, index: int) -> None:
        tid = self.order.jump(index)
        if tid is not None:
            self._load(tid)

    def toggle(self) -> None:
        if self.media.playbackState() == QMediaPlayer.PlayingState:
            self.media.pause()
        elif self.current:
            self.media.play()
        elif self.order.queue:
            self._load(self.order.current or self.order.queue[0])

    def stop(self) -> None:
        self.media.stop()

    def next(self) -> None:
        tid = self.order.next(auto=False)
        if tid is None and self.order.queue:
            tid = self.order.queue[0]
            self.order.pos = 0
        if tid is not None:
            self._load(tid)

    def previous(self) -> None:
        if self.media.position() > 3000:
            self.media.setPosition(0)
            return
        tid = self.order.previous()
        if tid is not None:
            self._load(tid)

    def seek(self, seconds: float) -> None:
        self.media.setPosition(int(seconds * 1000))

    def set_volume(self, v: float) -> None:
        self.audio.setVolume(max(0.0, min(1.0, v)))
        self.prefs.data["volume"] = self.audio.volume()

    def set_shuffle(self, on: bool) -> None:
        self.order.shuffle = on
        self.order.reset_shuffle()
        self.prefs.set("shuffle", on)
        self.modes_changed.emit()
        self.queue_changed.emit()

    def cycle_repeat(self) -> str:
        i = (REPEAT_MODES.index(self.order.repeat) + 1) % len(REPEAT_MODES)
        self.order.repeat = REPEAT_MODES[i]
        self.prefs.set("repeat", self.order.repeat)
        self.modes_changed.emit()
        return self.order.repeat

    # hold to fast-forward ------------------------------------------------------
    def start_fast_forward(self) -> None:
        self._ff_ticks = 0
        self._ff_timer.start()

    def stop_fast_forward(self) -> bool:
        """Returns True if fast-forward actually engaged (so the click should not skip)."""
        was = self._ff_timer.isActive() and getattr(self, "_ff_ticks", 0) > 1
        self._ff_timer.stop()
        self.media.setPlaybackRate(1.0)
        return was

    def _fast_forward_step(self) -> None:
        self._ff_ticks += 1
        if self._ff_ticks == 2:
            self.media.setPlaybackRate(4.0)
        elif self._ff_ticks == 10:
            self.media.setPlaybackRate(8.0)

    # internals -----------------------------------------------------------------
    def _load(self, tid: int | None, autoplay: bool = True, start_ms: int = 0) -> None:
        t = self.tracks.get(tid) if tid is not None else None
        self.current = t
        self._counted = False
        if not t:
            self.media.stop()
            self.track_changed.emit(None)
            return
        self.media.setSource(QUrl.fromLocalFile(t.path))
        if start_ms:
            self._pending_seek = start_ms
        if autoplay:
            self.media.play()
        self.track_changed.emit(t)
        self.queue_changed.emit()

    def _status(self, status) -> None:
        if status == QMediaPlayer.EndOfMedia:
            tid = self.order.next(auto=True)
            if tid is None:
                self.media.stop()
                self.state_changed.emit(False)
            else:
                self._load(tid)
        elif status in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia) and getattr(self, "_pending_seek", 0):
            self.media.setPosition(self._pending_seek)
            self._pending_seek = 0
        elif status == QMediaPlayer.InvalidMedia:
            self.error.emit(f"Cannot play {self.current.path if self.current else 'this file'}")

    def _pos(self, ms: int) -> None:
        dur = self.media.duration() / 1000 or (self.current.duration if self.current else 0)
        self.position_changed.emit(ms / 1000, dur)
        if self.current and not self._counted and ms > 30_000:
            self._counted = True
            self.library.count_play(self.current.id)

    def is_playing(self) -> bool:
        return self.media.playbackState() == QMediaPlayer.PlayingState

    def save_state(self) -> None:
        self.prefs.update(queue=self.order.queue[:5000], pos=self.order.pos, resume_ms=self.media.position(),
                          volume=self.audio.volume())
