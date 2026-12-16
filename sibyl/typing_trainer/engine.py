"""Typing trainer logic with no GUI: drills, adaptive lessons, the falling-words game and statistics."""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field

from sibyl.keys.engine import wordlist

LESSON_ORDER = "fjdkslaeiruoghtnywmcvbpxqz"
FINGERS = {
    "left pinky": "qaz1`", "left ring": "wsx2", "left middle": "edc3", "left index": "rfvtgb45",
    "right index": "yhnujm67", "right middle": "ik,8", "right ring": "ol.9", "right pinky": "p;/0-='[]",
    "thumbs": " ",
}
FINGER_OF = {ch: f for f, keys in FINGERS.items() for ch in keys}

SENTENCES = (
    "Steady hands and patient practice make quick, accurate typing.",
    "Look at the screen, not the keys; your fingers know the way home.",
    "A clear plan written today saves an hour of worry tomorrow.",
    "The archive kept every letter, receipt and postcard in neat order.",
    "Winter light fell across the harbour as the ferry left on time.",
    "Good tools stay out of the way and let the work speak for itself.",
    "She checked the figures twice, then once more before sending them.",
    "Rest your wrists lightly and let each finger travel a short distance.",
    "Rivers carve canyons not by force but by never giving up.",
    "The quiet library smelled of paper, rain and old leather chairs.",
    "Every expert was once a beginner who refused to stop practising.",
    "Mountains look smaller from the summit than they do from the valley.",
    "Brief notes taken now become the memory you rely on later.",
    "Twelve jugglers kept seven flaming torches in the air at once.",
    "The quick brown fox jumps over the lazy dog near the riverbank.",
)


def finger_for(ch: str) -> str:
    return FINGER_OF.get((ch or "").lower(), "")


@dataclass
class KeyStat:
    hits: int = 0
    misses: int = 0
    total_ms: float = 0.0

    @property
    def accuracy(self) -> float:
        n = self.hits + self.misses
        return self.hits / n if n else 1.0

    @property
    def cpm(self) -> float:
        return 60000.0 / (self.total_ms / self.hits) if self.hits and self.total_ms else 0.0


@dataclass
class Drill:
    """Type `target` exactly. A wrong key is counted and must be corrected (the cursor does not advance)."""
    target: str
    clock: callable = time.monotonic
    pos: int = 0
    errors: int = 0
    keystrokes: int = 0
    started: float | None = None
    finished: float | None = None
    last_key_at: float | None = None
    error_at_pos: set = field(default_factory=set)
    key_stats: dict = field(default_factory=dict)

    @property
    def done(self) -> bool:
        return self.pos >= len(self.target)

    @property
    def expected(self) -> str:
        return self.target[self.pos] if not self.done else ""

    def type(self, ch: str) -> str:
        """Returns 'ok', 'error' or 'done'."""
        if self.done or not ch:
            return "done"
        now = self.clock()
        if self.started is None:
            self.started = now
            self.last_key_at = now
        self.keystrokes += 1
        exp = self.target[self.pos]
        st = self.key_stats.setdefault(exp.lower(), KeyStat())
        if ch == exp:
            st.hits += 1
            if self.last_key_at is not None and self.pos > 0:
                st.total_ms += (now - self.last_key_at) * 1000
            self.last_key_at = now
            self.pos += 1
            if self.done:
                self.finished = now
                return "done"
            return "ok"
        self.errors += 1
        st.misses += 1
        self.error_at_pos.add(self.pos)
        return "error"

    def elapsed(self) -> float:
        if self.started is None:
            return 0.0
        return (self.finished or self.clock()) - self.started

    def wpm(self) -> float:
        mins = self.elapsed() / 60
        return (self.pos / 5) / mins if mins > 0 and self.pos else 0.0

    def accuracy(self) -> float:
        return (self.keystrokes - self.errors) / self.keystrokes if self.keystrokes else 1.0


# ------------------------------------------------------------------ text generation
def words_from(letters: str, rng: random.Random, count: int = 18, weak: str = "") -> str:
    allowed = set(letters)
    pool = [w for w in wordlist() if 2 < len(w) <= 7 and set(w) <= allowed]
    out = []
    for _ in range(count):
        if weak and pool and rng.random() < 0.5:
            weighted = [w for w in pool if any(c in w for c in weak)]
            if weighted:
                out.append(rng.choice(weighted))
                continue
        if len(pool) >= 12:
            out.append(rng.choice(pool))
        else:  # too few real words: make pronounceable-looking practice strings
            n = rng.randint(3, 5)
            chars = [rng.choice(letters) for _ in range(n)]
            if weak:
                chars[rng.randrange(n)] = rng.choice(weak)
            out.append("".join(chars))
    return " ".join(out)


def sprint_text(rng: random.Random, n: int = 60) -> str:
    pool = [w for w in wordlist() if 3 <= len(w) <= 8 and "-" not in w]
    return " ".join(rng.choice(pool) for _ in range(n))


class Lessons:
    """Adaptive lessons: start with F and J, unlock the next letter when every unlocked letter is accurate and quick,
    and give the weakest letters extra practice."""

    def __init__(self, unlocked: int = 2, target_cpm: float = 150, target_acc: float = 0.94):
        self.unlocked = max(2, min(len(LESSON_ORDER), unlocked))
        self.target_cpm = target_cpm
        self.target_acc = target_acc

    @property
    def letters(self) -> str:
        return LESSON_ORDER[: self.unlocked]

    def weakest(self, stats: dict[str, KeyStat], k: int = 2) -> str:
        scored = []
        for ch in self.letters:
            st = stats.get(ch, KeyStat())
            if st.hits + st.misses < 5:
                score = 0.0
            else:
                score = st.accuracy * min(1.0, st.cpm / self.target_cpm)
            scored.append((score, ch))
        scored.sort()
        return "".join(ch for _, ch in scored[:k])

    def ready_for_next(self, stats: dict[str, KeyStat]) -> bool:
        for ch in self.letters:
            st = stats.get(ch, KeyStat())
            if st.hits < 15 or st.accuracy < self.target_acc or st.cpm < self.target_cpm:
                return False
        return self.unlocked < len(LESSON_ORDER)

    def text(self, stats, rng) -> str:
        return words_from(self.letters, rng, 14, self.weakest(stats))


# ------------------------------------------------------------------ falling words
@dataclass
class Faller:
    word: str
    x: float
    y: float = 0.0
    typed: int = 0


class Keyfall:
    """Words fall from the top; type a word to clear it. Four missed words end the round."""

    LIVES = 4

    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.pool = [w for w in wordlist() if 3 <= len(w) <= 8 and "-" not in w]
        self.fallers: list[Faller] = []
        self.score = 0
        self.cleared = 0
        self.missed = 0
        self.level = 1
        self.spawn_in = 0.0
        self.active: Faller | None = None
        self.keystrokes = 0
        self.errors = 0
        self.elapsed = 0.0

    @property
    def over(self) -> bool:
        return self.missed >= self.LIVES

    def speed(self) -> float:  # fraction of the height per second
        return 0.06 + 0.015 * (self.level - 1)

    def tick(self, dt: float) -> None:
        if self.over:
            return
        self.elapsed += dt
        self.spawn_in -= dt
        if self.spawn_in <= 0:
            word = self.rng.choice(self.pool[: max(400, 400 * self.level)] if self.level < 5 else self.pool)
            self.fallers.append(Faller(word, self.rng.uniform(0.05, 0.85)))
            self.spawn_in = max(0.8, 2.6 - 0.2 * self.level)
        for f in list(self.fallers):
            f.y += self.speed() * dt
            if f.y >= 1.0:
                self.fallers.remove(f)
                self.missed += 1
                if f is self.active:
                    self.active = None
        self.level = 1 + self.cleared // 8

    def type(self, ch: str) -> str:
        if self.over:
            return "over"
        self.keystrokes += 1
        if self.active is None:
            candidates = [f for f in self.fallers if f.word.startswith(ch)]
            if not candidates:
                self.errors += 1
                return "error"
            self.active = max(candidates, key=lambda f: f.y)
        f = self.active
        if f.word[f.typed] == ch:
            f.typed += 1
            if f.typed == len(f.word):
                self.fallers.remove(f)
                self.active = None
                self.cleared += 1
                self.score += len(f.word) * 10 * self.level
                return "cleared"
            return "ok"
        self.errors += 1
        return "error"

    def wpm(self) -> float:
        return (self.score / 10 / self.level / 5) / (self.elapsed / 60) if self.elapsed > 5 else 0.0
