"""External subtitle files (SRT and WebVTT), shown over the picture by the player."""
from __future__ import annotations

import bisect
import html
import re
from pathlib import Path

TIME = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[,.](\d{1,3})")


def _t(s: str) -> float:
    m = TIME.search(s)
    if not m:
        return 0.0
    h, mi, se, ms = m.groups()
    return int(h or 0) * 3600 + int(mi) * 60 + int(se) + int(ms.ljust(3, "0")) / 1000


def parse(path: str) -> list[tuple[float, float, str]]:
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    cues = []
    for block in re.split(r"\r?\n\s*\r?\n", text):
        lines = [l for l in block.strip().splitlines() if l.strip()]
        for i, l in enumerate(lines):
            if "-->" in l:
                a, b = l.split("-->", 1)
                body = "\n".join(lines[i + 1:])
                body = re.sub(r"\{[^}]*\}", "", body)
                body = re.sub(r"</?(?!i>|b>|u>)[^>]*>", "", body)
                cues.append((_t(a), _t(b), body))
                break
    cues.sort()
    return cues


class SubtitleTrack:
    def __init__(self, path: str):
        self.path = path
        self.cues = parse(path)
        self.starts = [c[0] for c in self.cues]
        self.offset = 0.0

    def at(self, seconds: float) -> str:
        t = seconds - self.offset
        i = bisect.bisect_right(self.starts, t) - 1
        if i >= 0:
            a, b, text = self.cues[i]
            if a <= t <= b:
                return text.replace("\n", "<br>") if "<" in text else html.escape(text).replace("\n", "<br>")
        return ""
