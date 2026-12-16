"""The music library: scan folders, read tags with Mutagen, and cache them in SQLite."""
from __future__ import annotations

import hashlib
import os
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from sibyl.core import paths

AUDIO_EXT = {".mp3", ".flac", ".ogg", ".opus", ".m4a", ".mp4", ".aac", ".wav", ".wma", ".aiff", ".aif", ".ape",
             ".wv", ".mka"}
COVER_NAMES = ("cover", "folder", "front", "album", "albumart")
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp")


@dataclass
class Track:
    id: int
    path: str
    title: str
    artist: str
    album: str
    album_artist: str
    track: int
    disc: int
    year: str
    genre: str
    duration: float
    bitrate: int
    fmt: str
    has_art: bool

    @property
    def album_key(self) -> str:
        return f"{(self.album_artist or self.artist).lower()}\x1f{self.album.lower()}"

    @property
    def display_artist(self) -> str:
        return self.artist or self.album_artist or "Unknown artist"


def _first(tags, *keys) -> str:
    if not tags:
        return ""
    for k in keys:
        try:
            v = tags.get(k)
        except (KeyError, ValueError, TypeError):
            v = None
        if v:
            if isinstance(v, list):
                v = v[0]
            v = getattr(v, "text", v)
            if isinstance(v, list):
                v = v[0] if v else ""
            s = str(v).strip()
            if s:
                return s
    return ""


def _num(s: str) -> int:
    try:
        return int(str(s).split("/")[0].strip() or 0)
    except ValueError:
        return 0


def read_tags(path: Path) -> dict:
    """Tags for one file. Unreadable files still produce a row named after the file."""
    info = {"title": path.stem, "artist": "", "album": path.parent.name, "album_artist": "", "track": 0, "disc": 0,
            "year": "", "genre": "", "duration": 0.0, "bitrate": 0, "fmt": path.suffix.lstrip(".").upper(),
            "has_art": False}
    try:
        import mutagen
        f = mutagen.File(str(path))
    except Exception:
        return info
    if f is None:
        return info
    if getattr(f, "info", None):
        info["duration"] = float(getattr(f.info, "length", 0) or 0)
        info["bitrate"] = int(getattr(f.info, "bitrate", 0) or 0)
    tags = f.tags
    # ID3 (MP3), Vorbis comments (FLAC/Ogg/Opus) and MP4 atoms use different names
    info["title"] = _first(tags, "TIT2", "title", "\xa9nam") or info["title"]
    info["artist"] = _first(tags, "TPE1", "artist", "\xa9ART")
    info["album"] = _first(tags, "TALB", "album", "\xa9alb") or info["album"]
    info["album_artist"] = _first(tags, "TPE2", "albumartist", "album artist", "aART")
    info["year"] = (_first(tags, "TDRC", "date", "year", "\xa9day") or "")[:4]
    info["genre"] = _first(tags, "TCON", "genre", "\xa9gen")
    trk = _first(tags, "TRCK", "tracknumber")
    if not trk and tags is not None and "trkn" in tags:
        try:
            trk = str(tags["trkn"][0][0])
        except Exception:
            trk = ""
    info["track"] = _num(trk)
    disc = _first(tags, "TPOS", "discnumber")
    if not disc and tags is not None and "disk" in tags:
        try:
            disc = str(tags["disk"][0][0])
        except Exception:
            disc = ""
    info["disc"] = _num(disc)
    try:
        has = bool(getattr(f, "pictures", None))
        if not has and tags is not None:
            keys = list(tags.keys())
            has = any(k.startswith("APIC") for k in keys) or "covr" in keys or "metadata_block_picture" in keys
        info["has_art"] = has
    except Exception:
        pass
    return info


def embedded_art(path: str) -> bytes | None:
    try:
        import base64

        import mutagen
        from mutagen.flac import Picture
        f = mutagen.File(path)
        if f is None:
            return None
        pics = getattr(f, "pictures", None)
        if pics:
            return pics[0].data
        tags = f.tags
        if tags is None:
            return None
        for k in tags.keys():
            if k.startswith("APIC"):
                return tags[k].data
        if "covr" in tags:
            return bytes(tags["covr"][0])
        if "metadata_block_picture" in tags:
            return Picture(base64.b64decode(tags["metadata_block_picture"][0])).data
    except Exception:
        return None
    return None


def folder_art(folder: str) -> str | None:
    try:
        entries = os.listdir(folder)
    except OSError:
        return None
    lower = {e.lower(): e for e in entries}
    for name in COVER_NAMES:
        for ext in IMAGE_EXT:
            if name + ext in lower:
                return os.path.join(folder, lower[name + ext])
    for e in entries:
        if e.lower().endswith(IMAGE_EXT):
            return os.path.join(folder, e)
    return None


class Library:
    COLUMNS = ("title", "artist", "album", "album_artist", "track", "disc", "year", "genre", "duration", "bitrate",
               "fmt", "has_art")

    def __init__(self, db_path: Path | None = None):
        self.db_path = db_path or paths.folder("data", "music") / "library.sqlite3"
        self._lock = threading.Lock()
        self.db = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.db.execute("""CREATE TABLE IF NOT EXISTS tracks (id INTEGER PRIMARY KEY, path TEXT UNIQUE, mtime REAL,
            size INTEGER, title TEXT, artist TEXT, album TEXT, album_artist TEXT, track INTEGER, disc INTEGER,
            year TEXT, genre TEXT, duration REAL, bitrate INTEGER, fmt TEXT, has_art INTEGER, plays INTEGER DEFAULT 0,
            added REAL DEFAULT (strftime('%s','now')))""")
        self.db.execute("CREATE TABLE IF NOT EXISTS folders (path TEXT PRIMARY KEY)")
        self.db.commit()

    # folders
    def folders(self) -> list[str]:
        with self._lock:
            return [r[0] for r in self.db.execute("SELECT path FROM folders ORDER BY path")]

    def add_folder(self, path: str) -> None:
        with self._lock:
            self.db.execute("INSERT OR IGNORE INTO folders VALUES (?)", (os.path.abspath(path),))
            self.db.commit()

    def remove_folder(self, path: str) -> None:
        with self._lock:
            self.db.execute("DELETE FROM folders WHERE path=?", (path,))
            like = os.path.join(path, "").replace("%", "\\%").replace("_", "\\_") + "%"
            self.db.execute("DELETE FROM tracks WHERE path LIKE ? ESCAPE '\\'", (like,))
            self.db.commit()

    # scanning
    def scan(self, progress: Callable[[int, int, str], None] | None = None,
             cancel: threading.Event | None = None) -> tuple[int, int, int]:
        """Add new and changed files, drop missing ones. Returns (added or updated, removed, total)."""
        files = []
        for root in self.folders():
            for dirpath, _dirs, names in os.walk(root):
                for n in names:
                    if os.path.splitext(n)[1].lower() in AUDIO_EXT:
                        files.append(os.path.join(dirpath, n))
        with self._lock:
            known = {r[0]: (r[1], r[2]) for r in self.db.execute("SELECT path, mtime, size FROM tracks")}
        changed = 0
        seen = set()
        batch = []
        for i, f in enumerate(files):
            if cancel and cancel.is_set():
                break
            seen.add(f)
            try:
                st = os.stat(f)
            except OSError:
                continue
            if known.get(f) == (st.st_mtime, st.st_size):
                continue
            tags = read_tags(Path(f))
            batch.append((f, st.st_mtime, st.st_size, *[tags[c] if c != "has_art" else int(tags[c])
                                                         for c in self.COLUMNS]))
            changed += 1
            if progress and (i % 25 == 0):
                progress(i + 1, len(files), f)
            if len(batch) >= 200:
                self._write(batch)
                batch = []
        self._write(batch)
        removed = 0
        if not (cancel and cancel.is_set()):
            gone = [p for p in known if p not in seen]
            with self._lock:
                self.db.executemany("DELETE FROM tracks WHERE path=?", [(p,) for p in gone])
                self.db.commit()
            removed = len(gone)
        if progress:
            progress(len(files), len(files), "")
        return changed, removed, len(files)

    def _write(self, batch):
        if not batch:
            return
        cols = ", ".join(self.COLUMNS)
        q = ", ".join("?" * (3 + len(self.COLUMNS)))
        updates = ", ".join(f"{c}=excluded.{c}" for c in ("mtime", "size", *self.COLUMNS))
        with self._lock:
            self.db.executemany(f"INSERT INTO tracks (path, mtime, size, {cols}) VALUES ({q}) "
                                f"ON CONFLICT(path) DO UPDATE SET {updates}", batch)
            self.db.commit()

    def add_files(self, files: list[str]) -> list[Track]:
        """Add individual files (dragged in) without adding their folder."""
        batch = []
        for f in files:
            if os.path.splitext(f)[1].lower() not in AUDIO_EXT:
                continue
            st = os.stat(f)
            tags = read_tags(Path(f))
            batch.append((os.path.abspath(f), st.st_mtime, st.st_size,
                          *[tags[c] if c != "has_art" else int(tags[c]) for c in self.COLUMNS]))
        self._write(batch)
        return [t for t in self.tracks() if t.path in {b[0] for b in batch}]

    # queries
    def tracks(self) -> list[Track]:
        with self._lock:
            rows = self.db.execute(f"SELECT id, path, {', '.join(self.COLUMNS)} FROM tracks").fetchall()
        out = [Track(r[0], r[1], *r[2:13], bool(r[13])) for r in rows]
        out.sort(key=lambda t: ((t.album_artist or t.artist).lower(), t.album.lower(), t.disc, t.track, t.title.lower()))
        return out

    def count_play(self, track_id: int) -> None:
        with self._lock:
            self.db.execute("UPDATE tracks SET plays = plays + 1 WHERE id=?", (track_id,))
            self.db.commit()

    def most_played(self, n: int = 50) -> list[int]:
        with self._lock:
            return [r[0] for r in self.db.execute("SELECT id FROM tracks WHERE plays>0 ORDER BY plays DESC LIMIT ?", (n,))]

    def recently_added(self, n: int = 100) -> list[int]:
        with self._lock:
            return [r[0] for r in self.db.execute("SELECT id FROM tracks ORDER BY added DESC LIMIT ?", (n,))]


def album_cover_cache(track: Track, size: int = 256) -> str | None:
    """Path of a cached square thumbnail for the track's album, created on demand (needs Qt)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage
    key = hashlib.sha1(track.album_key.encode()).hexdigest()[:20]
    out = paths.folder("cache", "covers") / f"{key}-{size}.png"
    if out.exists():
        return str(out)
    img = QImage()
    data = embedded_art(track.path) if track.has_art else None
    if data:
        img.loadFromData(data)
    if img.isNull():
        fa = folder_art(os.path.dirname(track.path))
        if fa:
            img.load(fa)
    if img.isNull():
        return None
    img = img.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    img = img.copy((img.width() - size) // 2, (img.height() - size) // 2, size, size)
    img.save(str(out))
    return str(out)
