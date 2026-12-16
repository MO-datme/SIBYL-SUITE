"""Passphrase and password generation. Randomness comes only from `secrets` (the OS source). Nothing is stored."""
from __future__ import annotations

import math
import re
import secrets
import string
from dataclasses import dataclass, field
from functools import lru_cache

from sibyl.core.paths import data_file

SYMBOLS = "!#$%&*+?@"
AMBIGUOUS = set("Il1O0o|`'\"")
MIN_LETTERS = 4


@lru_cache(maxsize=1)
def wordlist() -> tuple[str, ...]:
    words = []
    seen = set()
    with open(data_file("eff_large_wordlist.txt"), encoding="utf-8") as fh:
        for line in fh:
            parts = line.split()
            if not parts:
                continue
            w = parts[-1].strip().lower()
            if w and w not in seen and re.fullmatch(r"[a-z-]+", w):
                seen.add(w)
                words.append(w)
    if len(words) < 1000:
        raise RuntimeError("The word list is missing or damaged.")
    return tuple(words)


def letters(word: str) -> str:
    return re.sub(r"[^a-z]", "", word)


@lru_cache(maxsize=1)
def eligible() -> tuple[str, ...]:
    return tuple(w for w in wordlist() if len(letters(w)) >= MIN_LETTERS)


@lru_cache(maxsize=1)
def buckets() -> dict[str, tuple[str, ...]]:
    out: dict[str, list[str]] = {}
    for w in eligible():
        out.setdefault(letters(w)[0], []).append(w)
    return {k: tuple(v) for k, v in out.items() if len(v) >= 2}


def choice(seq):
    return seq[secrets.randbelow(len(seq))]


# ---------------------------------------------------------------- signature phrase
PARTS = ("w1", "w2", "w3", "digits", "symbol")
PART_NAMES = {"w1": "Word 1", "w2": "Word 2", "w3": "Word 3", "digits": "Number", "symbol": "Symbol"}


@dataclass
class Signature:
    """Three words (the first two share a first letter), two digits and a symbol: 'calm copper rinse 93+'."""
    w1: str
    w2: str
    w3: str
    digits: str
    symbol: str
    rerolled: set = field(default_factory=set)

    def text(self, sep: str = " ") -> str:
        return sep.join((self.w1, self.w2, self.w3, self.digits + self.symbol))


def signature() -> Signature:
    pool = [w for w in eligible() if letters(w)[0] in buckets()]
    w1 = choice(pool)
    w2 = choice([w for w in buckets()[letters(w1)[0]] if w != w1])
    w3 = choice([w for w in eligible() if w not in (w1, w2)])
    return Signature(w1, w2, w3, f"{secrets.randbelow(100):02d}", choice(SYMBOLS))


def reroll(sig: Signature, part: str) -> Signature:
    """Replace one part with a uniformly drawn different value that still obeys the rules."""
    s = Signature(sig.w1, sig.w2, sig.w3, sig.digits, sig.symbol, set(sig.rerolled) | {part})
    if part in ("w1", "w2"):
        other = s.w2 if part == "w1" else s.w1
        options = [w for w in buckets()[letters(other)[0]] if w not in (s.w1, s.w2, s.w3)]
        if options:
            setattr(s, part, choice(options))
        else:  # no other word with that letter: draw a fresh pair
            fresh = signature()
            s.w1, s.w2 = fresh.w1, fresh.w2
    elif part == "w3":
        s.w3 = choice([w for w in eligible() if w not in (s.w1, s.w2, s.w3)])
    elif part == "digits":
        s.digits = choice([f"{i:02d}" for i in range(100) if f"{i:02d}" != s.digits])
    elif part == "symbol":
        s.symbol = choice([c for c in SYMBOLS if c != s.symbol])
    return s


@lru_cache(maxsize=1)
def signature_bits() -> float:
    """Entropy of the signature method (not of a particular phrase)."""
    b = buckets()
    first_pool = [w for w in eligible() if letters(w)[0] in b]
    mean_pair = sum(math.log2(len(b[letters(w)[0]]) - 1) for w in first_pool) / len(first_pool)
    return math.log2(len(first_pool)) + mean_pair + math.log2(len(eligible()) - 2) + math.log2(100) + math.log2(len(SYMBOLS))


# ---------------------------------------------------------------- classic passphrase
def passphrase(words: int = 5, sep: str = "-", capitalize: bool = False, add_number: bool = False) -> tuple[str, float]:
    wl = wordlist()
    chosen = [choice(wl) for _ in range(words)]
    if capitalize:
        chosen = [w.capitalize() for w in chosen]
    bits = words * math.log2(len(wl))
    if add_number:
        i = secrets.randbelow(words)
        chosen[i] = chosen[i] + str(secrets.randbelow(10))
        bits += math.log2(10) + math.log2(words)
    return sep.join(chosen), bits


# ---------------------------------------------------------------- password
def password(length: int = 20, lower=True, upper=True, digits=True, symbols=True, avoid_ambiguous=False,
             symbol_set: str = "!@#$%^&*-_=+?") -> tuple[str, float]:
    classes = []
    if lower:
        classes.append(string.ascii_lowercase)
    if upper:
        classes.append(string.ascii_uppercase)
    if digits:
        classes.append(string.digits)
    if symbols:
        classes.append(symbol_set)
    if not classes:
        raise ValueError("Choose at least one kind of character.")
    if avoid_ambiguous:
        classes = ["".join(c for c in cls if c not in AMBIGUOUS) for cls in classes]
    alphabet = "".join(classes)
    length = max(length, len(classes))
    while True:  # rejection sampling keeps every allowed password equally likely
        pw = "".join(choice(alphabet) for _ in range(length))
        if all(any(ch in cls for ch in pw) for cls in classes):
            return pw, length * math.log2(len(alphabet))


def strength(bits: float) -> tuple[str, str]:
    """A label and tone for an entropy figure."""
    if bits < 40:
        return "Weak", "bad"
    if bits < 60:
        return "Fair", "warn"
    if bits < 80:
        return "Strong", "good"
    return "Very strong", "good"


def crack_time(bits: float, guesses_per_second: float = 1e10) -> str:
    """Average time for an offline attacker at the given rate (half the space)."""
    seconds = 2 ** (bits - 1) / guesses_per_second
    for unit, size in (("centuries", 3.15576e9), ("years", 3.15576e7), ("days", 86400), ("hours", 3600),
                       ("minutes", 60)):
        if seconds >= size:
            n = seconds / size
            if unit == "centuries" and n > 1e6:
                return "longer than the age of the universe" if n > 1.4e8 else f"about {n:,.0f} centuries"
            return f"about {n:,.0f} {unit}"
    return "under a minute"
