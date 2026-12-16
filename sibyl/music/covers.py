"""Cover designs: a background colour and up to three lines of text, drawn as a square image."""
from __future__ import annotations

import colorsys
import hashlib
import secrets

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPen

from sibyl.core import paths
from sibyl.core.store import load_json, save_json

STYLES = ("Solid", "Gradient", "Frame", "Bands")


def default_colour(key: str) -> str:
    h = int(hashlib.sha1(key.encode()).hexdigest()[:6], 16) / 0xFFFFFF
    r, g, b = colorsys.hls_to_rgb(h, 0.38, 0.55)
    return QColor.fromRgbF(r, g, b).name()


def random_colour() -> str:
    h = secrets.randbelow(360) / 360
    r, g, b = colorsys.hls_to_rgb(h, 0.30 + secrets.randbelow(30) / 100, 0.45 + secrets.randbelow(40) / 100)
    return QColor.fromRgbF(r, g, b).name()


def contrast_text(bg: str) -> str:
    c = QColor(bg)
    lum = 0.2126 * c.redF() ** 2.2 + 0.7152 * c.greenF() ** 2.2 + 0.0722 * c.blueF() ** 2.2
    return "#111111" if lum > 0.22 else "#F7F5F0"


class CoverStore:
    def __init__(self):
        self.path = paths.folder("data", "music") / "cover_designs.json"
        d = load_json(self.path, {})
        self.data: dict = d if isinstance(d, dict) else {}

    def get(self, album_key: str, album: str = "", artist: str = "", year: str = "") -> dict:
        d = self.data.get(album_key)
        if d:
            return dict(d)
        return {"bg": default_colour(album_key), "lines": [album, artist, year], "text": "auto", "style": "Gradient"}

    def put(self, album_key: str, design: dict) -> None:
        self.data[album_key] = design
        save_json(self.path, self.data)


def render(design: dict, size: int = 1000) -> QImage:
    img = QImage(size, size, QImage.Format_RGB32)
    bg = QColor(design.get("bg") or "#333344")
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    style = design.get("style", "Gradient")
    if style == "Gradient":
        g = QLinearGradient(0, 0, size, size)
        g.setColorAt(0, bg.lighter(125))
        g.setColorAt(1, bg.darker(160))
        p.fillRect(img.rect(), g)
    else:
        p.fillRect(img.rect(), bg)
    tc = design.get("text", "auto")
    text_col = QColor(contrast_text(bg.name()) if tc == "auto" else tc)
    if style == "Frame":
        p.setPen(QPen(text_col, size * 0.012))
        p.drawRect(QRectF(size * 0.06, size * 0.06, size * 0.88, size * 0.88))
    elif style == "Bands":
        for i in range(5):
            c = QColor(bg).darker(110 + i * 12)
            p.fillRect(QRectF(0, size * (0.62 + i * 0.076), size, size * 0.076), c)
    lines = [l for l in design.get("lines", []) if l and l.strip()][:3]
    y = size * 0.14
    for i, line in enumerate(lines):
        f = QFont()
        f.setFamilies(["Inter", "Segoe UI", "Noto Sans", "DejaVu Sans"])
        f.setPixelSize(int(size * (0.085 if i == 0 else 0.055)))
        f.setWeight(QFont.Bold if i == 0 else QFont.Normal)
        p.setFont(f)
        p.setPen(text_col)
        rect = QRectF(size * 0.1, y, size * 0.8, size * 0.36 if i == 0 else size * 0.12)
        br = p.boundingRect(rect, Qt.AlignLeft | Qt.TextWordWrap, line)
        p.drawText(rect, Qt.AlignLeft | Qt.TextWordWrap, line)
        y += br.height() + size * 0.03
    p.end()
    return img


def to_jpeg(img: QImage, quality: int = 92) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "JPG", quality)
    return bytes(ba)


def find_online_cover(artist: str, album: str) -> tuple[bytes, str]:
    """Look the album up on MusicBrainz and fetch its front cover from the Cover Art Archive.
    Returns (image bytes, description). Raises NetError or LookupError."""
    import time
    import urllib.parse

    from sibyl.core import net
    q = f'release:"{album}"' + (f' AND artist:"{artist}"' if artist else "")
    url = "https://musicbrainz.org/ws/2/release/?" + urllib.parse.urlencode({"query": q, "fmt": "json", "limit": 5})
    data = net.get_json(url, timeout=20)
    releases = data.get("releases") or []
    if not releases:
        raise LookupError("MusicBrainz has no release with that name.")
    for rel in releases:
        mbid = rel.get("id")
        if not mbid:
            continue
        time.sleep(1.0)  # MusicBrainz asks clients for at most one request a second
        try:
            img = net.request(f"https://coverartarchive.org/release/{mbid}/front-500", timeout=30)
        except net.NetError as exc:
            if exc.status == 404:
                continue
            raise
        if img[:3] == b"\xff\xd8\xff" or img[:8] == b"\x89PNG\r\n\x1a\n":
            who = ", ".join(a.get("name", "") for a in rel.get("artist-credit", []) if isinstance(a, dict))
            return img, f"{rel.get('title', album)} — {who} ({rel.get('date', '')[:4] or 'n.d.'})"
    raise LookupError("Found the album, but none of its releases has cover art.")
