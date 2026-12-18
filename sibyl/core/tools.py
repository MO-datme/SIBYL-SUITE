"""External tools (FFmpeg, FFprobe) and process helpers that behave the same on Windows and Linux."""
from __future__ import annotations

import functools
import os
import re
import shutil
import signal
import subprocess
import sys
from pathlib import Path

from sibyl.core.store import Settings

IS_WINDOWS = sys.platform.startswith("win")
_settings = Settings("tools", {"ffmpeg": "", "ffprobe": ""})


def no_window() -> dict:
    """Keyword arguments that stop a console window flashing up on Windows."""
    if IS_WINDOWS:
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        return {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP, "startupinfo": si}
    return {"start_new_session": True}


def _bundled_ffmpeg() -> str | None:
    try:
        import imageio_ffmpeg  # optional
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        return exe if exe and Path(exe).exists() else None
    except Exception:
        return None


def ffmpeg_path() -> str | None:
    custom = _settings.get("ffmpeg")
    if custom and Path(custom).is_file():
        return custom
    return shutil.which("ffmpeg") or _bundled_ffmpeg()


def ffmpeg_candidates() -> list[str]:
    """Every FFmpeg Sibyl could use, best first: the one chosen in Settings, the system's, then the bundled one."""
    found = []
    custom = _settings.get("ffmpeg")
    for exe in (custom if custom and Path(custom).is_file() else None, shutil.which("ffmpeg"), _bundled_ffmpeg()):
        if exe and exe not in found:
            found.append(exe)
    return found


def ffmpeg_for(*needed: str) -> str | None:
    """The first FFmpeg (in ffmpeg_candidates order) that has every encoder named, or None.
    A system FFmpeg without SVT-AV1 or Opus then falls back to the bundled build instead of blocking conversion."""
    for exe in ffmpeg_candidates():
        if set(needed) <= encoders_of(exe):
            return exe
    return None


def ffprobe_path() -> str | None:
    custom = _settings.get("ffprobe")
    if custom and Path(custom).is_file():
        return custom
    found = shutil.which("ffprobe")
    if found:
        return found
    ff = ffmpeg_path()
    if ff:
        sibling = Path(ff).with_name("ffprobe.exe" if IS_WINDOWS else "ffprobe")
        if sibling.exists():
            return str(sibling)
    return None


def set_custom(tool: str, path: str) -> None:
    _settings.set(tool, path)
    clear_caches()


def clear_caches() -> None:
    encoders.cache_clear()
    encoders_of.cache_clear()


@functools.lru_cache(maxsize=1)
def encoders() -> frozenset[str]:
    """Encoders of the FFmpeg shown in Settings (ffmpeg_path)."""
    ff = ffmpeg_path()
    return encoders_of(ff) if ff else frozenset()


@functools.lru_cache(maxsize=8)
def encoders_of(ff: str) -> frozenset[str]:
    try:
        out = subprocess.run([ff, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=20,
                             **no_window()).stdout
    except (OSError, subprocess.SubprocessError):
        return frozenset()
    names = set()
    for line in out.splitlines():
        m = re.match(r"\s*[VAS][\w.]{5}\s+(\S+)", line)
        if m:
            names.add(m.group(1))
    return frozenset(names)


def ffmpeg_version() -> str:
    ff = ffmpeg_path()
    if not ff:
        return ""
    try:
        out = subprocess.run([ff, "-hide_banner", "-version"], capture_output=True, text=True, timeout=10,
                             **no_window()).stdout
        return out.splitlines()[0] if out else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def stop_process_tree(proc: subprocess.Popen, timeout: float = 5.0) -> None:
    """Stop a process and anything it started. Safe to call on a finished process."""
    if proc.poll() is not None:
        return
    try:
        if IS_WINDOWS:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, **no_window())
        else:
            os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        try:
            if not IS_WINDOWS:
                os.killpg(proc.pid, signal.SIGKILL)
            else:
                proc.kill()
        except OSError:
            pass


def open_path(path: str | Path) -> None:
    """Open a file or folder with the desktop's default handler."""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


SAFE_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def safe_filename(name: str, limit: int = 150) -> str:
    """A file or folder name that is valid on Windows and Linux, never a path."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", str(name))
    s = re.sub(r"\s+", " ", s).strip(" .")
    s = re.sub(r"\.{2,}", ".", s)
    if not s:
        s = "Untitled"
    if s.split(".")[0].upper() in SAFE_RESERVED:
        s = "_" + s
    return s[:limit].rstrip(" .") or "Untitled"


def unique_path(path: Path) -> Path:
    """path, or path with ' (2)', ' (3)' ... so an existing file is never overwritten."""
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    for i in range(2, 10_000):
        candidate = path.with_name(f"{stem} ({i}){suffix}")
        if not candidate.exists():
            return candidate
    raise FileExistsError(path)


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def human_time(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        return "--:--"
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
