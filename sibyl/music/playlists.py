"""Playlists stored as JSON (track paths, so they survive a rescan), with M3U import and export."""
from __future__ import annotations

import os
import re
from pathlib import Path

from sibyl.core import paths
from sibyl.core.store import load_json, save_json


class Playlists:
    def __init__(self):
        self.path = paths.folder("data", "music") / "playlists.json"
        data = load_json(self.path, {})
        self.data: dict[str, list[str]] = data if isinstance(data, dict) else {}

    def names(self) -> list[str]:
        return sorted(self.data, key=str.lower)

    def get(self, name: str) -> list[str]:
        return list(self.data.get(name, []))

    def create(self, name: str) -> str:
        base, n = name.strip() or "New playlist", 2
        name = base
        while name in self.data:
            name = f"{base} {n}"
            n += 1
        self.data[name] = []
        self.save()
        return name

    def rename(self, old: str, new: str) -> None:
        if old in self.data and new and new not in self.data:
            self.data[new] = self.data.pop(old)
            self.save()

    def delete(self, name: str) -> None:
        self.data.pop(name, None)
        self.save()

    def add(self, name: str, paths_: list[str]) -> None:
        self.data.setdefault(name, []).extend(paths_)
        self.save()

    def set(self, name: str, paths_: list[str]) -> None:
        self.data[name] = list(paths_)
        self.save()

    def save(self) -> None:
        save_json(self.path, self.data)

    def export_m3u(self, name: str, dest: Path) -> None:
        lines = ["#EXTM3U", f"#PLAYLIST:{name}"] + self.get(name)
        dest.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def import_m3u(self, src: Path) -> tuple[str, int]:
        name = src.stem
        entries = []
        for line in src.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            p = line if os.path.isabs(line) else os.path.normpath(os.path.join(src.parent, line))
            if re.match(r"^[a-z]+://", line) is None:
                entries.append(p)
        name = self.create(name)
        self.set(name, entries)
        return name, len(entries)
