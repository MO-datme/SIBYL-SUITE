"""Batch audio conversion into a separate library. Originals are only ever read."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from sibyl.core import tools
from sibyl.music.library import AUDIO_EXT, embedded_art, folder_art, read_tags

# One fixed output, chosen for small files at good quality (see docs/DESIGN.md, "Converters"):
# Opus at 80 kb/s VBR stereo (40 kb/s for mono, and for "stereo" files whose two channels are the same).
# In listening tests Opus at 96 kb/s beat AAC, Vorbis and 128 kb/s MP3; 80 kb/s trades a little of that margin for
# size. Covers are not embedded: each album folder gets one small cover.jpg, which Sibyl and most players read.
OUT_EXT = ".opus"
ENCODER = "libopus"
STEREO_KBPS, MONO_KBPS = 80, 40
COVER_MAX_PX = 400         # the folder cover is re-saved as a JPEG no larger than this
KEEP_IF_SAVING_UNDER = 0.10  # if the Opus copy is not at least 10% smaller, copy the original instead


def audio_args(channels: int) -> list[str]:
    if channels == 1:
        return ["-c:a", ENCODER, "-b:a", f"{MONO_KBPS}k", "-vbr", "on", "-ac", "1"]
    return ["-c:a", ENCODER, "-b:a", f"{STEREO_KBPS}k", "-vbr", "on", "-ac", "2"]


def is_fake_stereo(ff: str, path: str) -> bool:
    """True when both channels carry the same sound (old mono recordings stored as stereo): the difference
    between the channels is silent, or at least 45 dB quieter than the music."""
    graph = ("[0:a:0]asplit[a][b];"
             "[a]pan=mono|c0=0.5*c0-0.5*c1,astats@side=measure_perchannel=none:measure_overall=RMS_level[d];"
             "[b]pan=mono|c0=0.5*c0+0.5*c1,astats@mid=measure_perchannel=none:measure_overall=RMS_level[m]")
    try:
        r = subprocess.run([ff, "-hide_banner", "-nostats", "-nostdin", "-i", path, "-filter_complex", graph,
                            "-map", "[d]", "-f", "null", "-", "-map", "[m]", "-f", "null", "-"],
                           capture_output=True, text=True, errors="replace", timeout=300, **tools.no_window())
    except (OSError, subprocess.SubprocessError):
        return False
    levels = {}
    for m in re.finditer(r"\[astats@(side|mid) @ [^\]]+\] RMS level dB: (\S+)", r.stderr):
        try:
            levels[m.group(1)] = float(m.group(2))
        except ValueError:
            pass
    if "side" not in levels or "mid" not in levels or levels["mid"] == float("-inf"):
        return False
    return levels["side"] == float("-inf") or levels["side"] < levels["mid"] - 45


def channel_count(path: str) -> int:
    try:
        import mutagen
        f = mutagen.File(path)
        return int(getattr(f.info, "channels", 2) or 2) if f is not None else 2
    except Exception:
        return 2


def shrink_cover(ff: str, data: bytes) -> bytes:
    """Re-save cover art as a JPEG at most COVER_MAX_PX square. Covers are often 1-5 MB, as big as the song."""
    try:
        r = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-frames:v", "1", "-vf",
                            f"scale={COVER_MAX_PX}:{COVER_MAX_PX}:force_original_aspect_ratio=decrease:flags=lanczos,"
                            "format=yuvj420p", "-q:v", "5", "-f", "mjpeg", "pipe:1"],
                           input=data, capture_output=True, timeout=60, **tools.no_window())
    except (OSError, subprocess.SubprocessError):
        return data
    out = r.stdout
    return out if r.returncode == 0 and out[:2] == b"\xff\xd8" and len(out) < len(data) else data


@dataclass
class ConvertJob:
    src: str
    dst: str
    status: str = "planned"     # planned, exists, done, failed, cancelled
    message: str = ""


@dataclass
class Plan:
    jobs: list[ConvertJob] = field(default_factory=list)

    @property
    def todo(self) -> list[ConvertJob]:
        return [j for j in self.jobs if j.status == "planned"]


def target_name(tags: dict, src: Path, src_root: Path, ext: str, layout: str) -> Path:
    if layout == "mirror":
        rel = src.relative_to(src_root)
        return rel.with_suffix(ext)
    artist = tools.safe_filename(tags.get("album_artist") or tags.get("artist") or "Unknown artist", 80)
    album = tools.safe_filename(tags.get("album") or "Unknown album", 100)
    num = f"{tags['disc']}-{tags['track']:02d} " if tags.get("disc", 0) > 1 else (f"{tags['track']:02d} " if tags.get("track") else "")
    title = tools.safe_filename(num + (tags.get("title") or src.stem), 140)
    return Path(artist) / album / (title + ext)


def make_plan(src_root: Path, dst_root: Path, layout: str = "tags", only_ext: set[str] | None = None) -> Plan:
    src_root, dst_root = src_root.resolve(), dst_root.resolve()
    if dst_root == src_root or src_root in dst_root.parents:
        raise ValueError("Choose a destination outside the source folder, so originals and copies never mix.")
    ext = OUT_EXT
    plan = Plan()
    claimed = set()
    for dirpath, _d, names in os.walk(src_root):
        for n in sorted(names):
            e = os.path.splitext(n)[1].lower()
            if e not in AUDIO_EXT or (only_ext and e not in only_ext):
                continue
            src = Path(dirpath) / n
            tags = read_tags(src)
            dst = dst_root / target_name(tags, src, src_root, ext, layout)
            while str(dst).lower() in claimed:  # two sources mapping to one name
                dst = dst.with_name(dst.stem + " (2)" + dst.suffix)
            claimed.add(str(dst).lower())
            job = ConvertJob(str(src), str(dst))
            kept = dst.with_suffix(src.suffix.lower())  # where an original copied instead of converted lands
            if dst.exists() or (kept != dst and kept.exists()):
                job.status, job.message = "exists", "Already converted; left alone"
            plan.jobs.append(job)
    return plan


def _mime(data: bytes) -> str:
    return "image/png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"


class Converter:
    """Runs a plan one file at a time. Each output is written to '.partial', checked, then renamed."""

    def __init__(self, cover_for: Callable[[str, dict], bytes | None] | None = None):
        self.cover_for = cover_for
        self.cancel = threading.Event()
        self.proc: subprocess.Popen | None = None

    def run(self, plan: Plan, progress: Callable[[int, int, ConvertJob], None]) -> None:
        if not tools.ffmpeg_path():
            raise RuntimeError("FFmpeg was not found. Install it from Settings › Components.")
        ff = tools.ffmpeg_for(ENCODER)  # the system FFmpeg if it has libopus, else the bundled one
        if not ff:
            raise RuntimeError("No FFmpeg on this computer has the Opus encoder (libopus). "
                               "Install FFmpeg for Sibyl from Settings › Components.")
        todo = plan.todo
        for i, job in enumerate(todo):
            if self.cancel.is_set():
                job.status = "cancelled"
                continue
            progress(i, len(todo), job)
            self._one(ff, job)
            progress(i + 1, len(todo), job)

    def _one(self, ff, job: ConvertJob) -> None:
        dst = Path(job.dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        partial = dst.with_name(dst.stem + ".partial" + dst.suffix)
        channels = channel_count(job.src)
        if channels == 2 and is_fake_stereo(ff, job.src):
            channels = 1
        cmd = [ff, "-hide_banner", "-nostdin", "-y", "-i", job.src, "-map", "0:a:0", "-map_metadata", "0",
               *audio_args(channels), str(partial)]
        try:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                                         errors="replace", **tools.no_window())
            _, err = self.proc.communicate()
            if self.cancel.is_set():
                raise InterruptedError
            if self.proc.returncode != 0:
                raise RuntimeError((err or "").strip().splitlines()[-1] if err and err.strip() else "FFmpeg failed")
            src_tags = read_tags(Path(job.src))
            art = embedded_art(job.src)
            if not art:
                fa = folder_art(os.path.dirname(job.src))
                if fa:
                    art = Path(fa).read_bytes()
            if not art and self.cover_for:
                art = self.cover_for(job.src, src_tags)
            if art and len(art) < 16_000_000:
                try:
                    self._folder_cover(ff, dst.parent, art)
                except OSError as exc:
                    job.message = f"Converted; cover not saved ({exc})"
            out_tags = read_tags(partial)
            if src_tags["duration"] and abs(out_tags["duration"] - src_tags["duration"]) > 1.5:
                raise RuntimeError(f"Length check failed ({out_tags['duration']:.1f}s vs {src_tags['duration']:.1f}s)")
            src_size = os.path.getsize(job.src)
            if src_size and partial.stat().st_size > src_size * (1 - KEEP_IF_SAVING_UNDER):
                # Already small (for example a low-bitrate MP3): re-encoding would only lose quality.
                kept = dst.with_suffix(Path(job.src).suffix.lower())
                if kept.exists():
                    raise FileExistsError("A file with the output name appeared meanwhile; not overwritten")
                tmp = kept.with_name(kept.stem + ".partial" + kept.suffix)
                shutil.copy2(job.src, tmp)
                os.replace(tmp, kept)
                job.dst, job.status, job.message = str(kept), "done", "Original kept (already smaller)"
                return
            if dst.exists():
                raise FileExistsError("A file with the output name appeared meanwhile; not overwritten")
            os.replace(partial, dst)
            job.status = "done"
            saved = f" · {(1 - dst.stat().st_size / src_size) * 100:.0f}% smaller" if src_size else ""
            job.message = job.message or "Converted" + saved
        except InterruptedError:
            job.status, job.message = "cancelled", "Cancelled"
        except Exception as exc:
            job.status, job.message = "failed", str(exc)
        finally:
            if partial.exists():
                try:
                    partial.unlink()
                except OSError:
                    pass
            self.proc = None

    @staticmethod
    def _folder_cover(ff: str, folder: Path, art: bytes) -> None:
        """One small cover per album folder instead of a copy inside every song."""
        if folder_art(str(folder)):
            return
        art = shrink_cover(ff, art)
        target = folder / ("cover.png" if _mime(art) == "image/png" else "cover.jpg")
        tmp = target.with_name(target.stem + ".partial" + target.suffix)
        tmp.write_bytes(art)
        os.replace(tmp, target)

    def stop(self) -> None:
        self.cancel.set()
        if self.proc:
            tools.stop_process_tree(self.proc)
