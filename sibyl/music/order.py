"""Play order: shuffle bags and repeat modes, with no Qt so it can be tested on its own."""
from __future__ import annotations

import random

REPEAT_MODES = ("off", "all", "album", "one")


class PlayOrder:
    """Holds the queue (track ids), the current position and the listening history.

    Shuffle plays every song once in random order before any repeats and never plays the same song twice in a row.
    Repeat: off (stop at the end), all (start again), album (stay inside the current album), one (repeat the song;
    next and previous still move)."""

    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.queue: list[int] = []
        self.pos = -1
        self.shuffle = False
        self.repeat = "off"
        self.history: list[int] = []
        self._bag: list[int] = []
        self._bag_started = False
        self.album_of: dict[int, str] = {}

    @property
    def current(self) -> int | None:
        return self.queue[self.pos] if 0 <= self.pos < len(self.queue) else None

    def set_queue(self, ids: list[int], start_index: int = 0) -> None:
        self.queue = list(ids)
        self.pos = start_index if ids else -1
        self._bag = []
        self._bag_started = False
        if self.current is not None:
            self.history.append(self.current)

    def enqueue(self, ids: list[int], next_up: bool = False) -> None:
        if next_up and self.pos >= 0:
            self.queue[self.pos + 1:self.pos + 1] = ids
        else:
            self.queue.extend(ids)
        if self.pos < 0 and self.queue:
            self.pos = 0
        self._bag = [i for i in self._bag if i in self.queue]

    def remove_at(self, index: int) -> None:
        if 0 <= index < len(self.queue):
            del self.queue[index]
            if index < self.pos:
                self.pos -= 1
            elif index == self.pos and self.pos >= len(self.queue):
                self.pos = len(self.queue) - 1

    def move(self, src: int, dst: int) -> None:
        if not (0 <= src < len(self.queue)) or not (0 <= dst < len(self.queue)):
            return
        cur = self.current
        item = self.queue.pop(src)
        self.queue.insert(dst, item)
        if cur is not None:
            # keep pointing at the same song (works when it moved too)
            if src == self.pos:
                self.pos = dst
            elif src < self.pos <= dst:
                self.pos -= 1
            elif dst <= self.pos < src:
                self.pos += 1

    def jump(self, index: int) -> int | None:
        if 0 <= index < len(self.queue):
            self.pos = index
            self.history.append(self.current)
            return self.current
        return None

    def _candidates(self) -> list[int]:
        if self.repeat == "album" and self.current is not None:
            album = self.album_of.get(self.current)
            return [i for i, tid in enumerate(self.queue) if self.album_of.get(tid) == album]
        return list(range(len(self.queue)))

    def next(self, auto: bool = False) -> int | None:
        """Advance. auto=True means the song ended by itself (repeat one replays it)."""
        if not self.queue:
            return None
        if auto and self.repeat == "one":
            return self.current
        cands = self._candidates()
        if self.shuffle:
            if not self._bag:
                if not auto or self.repeat != "off" or not self._bag_started:
                    self._bag = [i for i in cands if i != self.pos] or cands[:]
                    self.rng.shuffle(self._bag)
                    self._bag_started = True
                else:
                    return None
            self.pos = self._bag.pop()
        else:
            try:
                k = cands.index(self.pos)
            except ValueError:
                k = -1
            if k + 1 < len(cands):
                self.pos = cands[k + 1]
            elif self.repeat in ("all", "album", "one") or not auto:
                if self.repeat == "off" and not auto:
                    return None
                self.pos = cands[0]
            else:
                return None
        self.history.append(self.current)
        return self.current

    def previous(self) -> int | None:
        """Go back through what was actually heard (works with shuffle)."""
        if len(self.history) >= 2:
            self.history.pop()
            tid = self.history[-1]
            if tid in self.queue:
                self.pos = self.queue.index(tid)
                return tid
        if self.pos > 0 and not self.shuffle:
            self.pos -= 1
            return self.current
        return self.current

    def reset_shuffle(self) -> None:
        self._bag = []
        self._bag_started = False

    def upcoming(self, n: int = 50) -> list[int]:
        if self.shuffle:
            return [self.queue[i] for i in reversed(self._bag[-n:])]
        return self.queue[self.pos + 1:self.pos + 1 + n]
