"""Video conversion: one fixed AV1 + Opus recipe, safe output names, and a queue that keeps going past a failed job."""
from __future__ import annotations

import math
import os
import re
import subprocess
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from sibyl.core import paths, tools
from sibyl.core.store import load_json, save_json
from sibyl.video.probe import MediaInfo, probe

# One fixed recipe, chosen for small files at decent quality (see docs/DESIGN.md, "Converters"):
# AV1 (SVT-AV1) at CRF 32, preset 5, 10-bit, scaled so the short side is at most 720 px and at most 30 fps,
# with only the main audio track, as stereo Opus, in MKV. The owner asked for one format and no choices; file size first, quality second.
ENCODER = "libsvtav1"
CODEC = "AV1"
CONTAINER = "mkv"
CRF = 32
PRESET = "5"
MAX_SHORT_SIDE = 720       # 1080p and 4K sources come out as 720p; smaller sources are never upscaled
KEYFRAME_SECONDS = 10
MAX_FPS = 30               # 50/60 fps videos are halved (to 25/30); films at 24 fps are untouched
OPUS_KBPS = {1: 64, 2: 128}  # mono, or stereo (surround is downmixed to stereo)
KEEP_IF_SAVING_UNDER = 0.05  # an output not at least 5% smaller than the source is thrown away
TEXT_SUBS_FOR_MKV = {"mov_text": "srt"}  # MP4's subtitle format can't go into MKV as it is

LOG_DIR = paths.folder("state", "video_logs")
QUEUE_FILE = paths.folder("state") / "video_queue.json"


NO_ENCODER = ("No FFmpeg on this computer has the AV1 (SVT-AV1) and Opus encoders. "
              "Install FFmpeg for Sibyl from Settings › Components.")


def ffmpeg() -> str | None:
    """The FFmpeg that can run the recipe: the chosen or system one if it has SVT-AV1 and Opus, else the bundled one."""
    return tools.ffmpeg_for(ENCODER, "libopus")


def encoder_available() -> bool:
    return ffmpeg() is not None


def recipe_text() -> str:
    return (f"AV1 · {MAX_SHORT_SIDE}p and {MAX_FPS} fps at most · main audio track as stereo Opus · MKV. "
            "Smallest files at a decent quality; subtitles are kept. Outputs that would not be smaller are thrown away and the original kept. "
            "Sibyl's player shows AV1 on graphics chips with AV1 decoding (about 2021 onward); VLC plays it anywhere.")


def scale_filter(info: MediaInfo) -> str | None:
    """Shrink so the short side is at most MAX_SHORT_SIDE (portrait phone videos too); never upscale."""
    v = info.video
    if not v or not v.width or not v.height or min(v.width, v.height) <= MAX_SHORT_SIDE:
        return None
    if v.width >= v.height:
        return f"scale=-2:{MAX_SHORT_SIDE}:flags=lanczos"
    return f"scale={MAX_SHORT_SIDE}:-2:flags=lanczos"


def fps_divisor(info: MediaInfo) -> int:
    """Keep every 2nd (or 3rd, 4th...) frame so the rate is at most MAX_FPS: 60 -> 30, 50 -> 25, 120 -> 30."""
    fps = info.video.fps if info.video else 0
    return max(1, math.ceil(fps / (MAX_FPS + 0.5))) if fps else 1


def video_filter(info: MediaInfo) -> str | None:
    parts = [f for f in (scale_filter(info),) if f]
    n = fps_divisor(info)
    if n > 1:
        parts.append(f"fps={info.video.fps / n:.6f}")
    return ",".join(parts) or None


def main_audio(info: MediaInfo):
    """The track marked default, else the first one."""
    return next((a for a in info.audio if a.default), info.audio[0] if info.audio else None)


def audio_args(info: MediaInfo) -> list[str]:
    a = main_audio(info)
    if not a:
        return []
    ch = 1 if a.channels == 1 else 2
    return ["-map", f"0:{a.index}", "-c:a", "libopus", "-vbr", "on", "-b:a", f"{OPUS_KBPS[ch]}k", "-ac", str(ch)]


# ------------------------------------------------------------------ names
TV_RE = re.compile(r"^(?P<show>.+?)[ ._-]+[Ss](?P<s>\d{1,2})[ ._-]?[Ee](?P<e>\d{1,3})(?:[ ._-]?[Ee](?P<e2>\d{1,3}))?")
TV_X_RE = re.compile(r"^(?P<show>.+?)[ ._-]+(?P<s>\d{1,2})x(?P<e>\d{2,3})\b")
JUNK = re.compile(r"\b(2160p|1080p|720p|480p|4k|uhd|hdr10?\+?|dv|web-?dl|webrip|bluray|blu-ray|brrip|dvdrip|hdtv|"
                  r"x26[45]|h\.?26[45]|hevc|av1|aac[0-9.]*|ddp?[0-9.]*|atmos|10bit|remux|proper|repack)\b.*$", re.I)


def _clean(s: str) -> str:
    s = re.sub(r"[._]+", " ", s)
    s = JUNK.sub("", s)
    s = re.sub(r"\s+", " ", s).strip(" -[](){}")
    return s.title() if s.islower() or s.isupper() else s


def tidy_name(stem: str) -> str:
    """'Show.Name.S01E02.1080p.WEB-DL' -> 'Show Name - S01E02'; 'Film.Name.2019.1080p' -> 'Film Name (2019)'."""
    m = TV_RE.match(stem) or TV_X_RE.match(stem)
    if m:
        ep = f"S{int(m.group('s')):02d}E{int(m.group('e')):02d}"
        if m.groupdict().get("e2"):
            ep += f"-E{int(m.group('e2')):02d}"
        return f"{_clean(m.group('show'))} - {ep}"
    years = list(re.finditer(r"(?<![0-9])(19\d{2}|20\d{2})(?![0-9])", stem))
    for m in reversed(years):
        title = _clean(stem[: m.start()])
        if title:
            return f"{title} ({m.group(1)})"
    return _clean(stem) or stem


def output_path(src: str, out_dir: str, tidy: bool, container: str = CONTAINER, codec: str = CODEC) -> Path:
    s = Path(src)
    stem = tidy_name(s.stem) if tidy else s.stem
    folder = Path(out_dir) if out_dir else s.parent
    name = tools.safe_filename(f"{stem} [{codec}]" if folder == s.parent and not tidy else stem) + "." + container
    p = folder / name
    if p.resolve() == s.resolve():
        p = folder / (tools.safe_filename(stem + f" [{codec}]") + "." + container)
    return tools.unique_path(p)


# ------------------------------------------------------------------ jobs
@dataclass
class Job:
    src: str
    dst: str
    profile: str = "av1"           # kept so queues saved by older versions still load
    quality: int = CRF
    preset: str = PRESET
    audio: str = "opus"
    container: str = CONTAINER
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    status: str = "waiting"        # waiting, running, done, failed, cancelled
    progress: float = 0.0
    speed: str = ""
    eta: float | None = None
    message: str = ""
    src_size: int = 0
    out_size: int = 0
    duration: float = 0.0
    started: float = 0.0
    finished: float = 0.0
    log: str = ""
    sample: bool = False

    @property
    def name(self) -> str:
        return Path(self.src).name

    def saving(self) -> str:
        if self.out_size and self.src_size:
            return f"{(1 - self.out_size / self.src_size) * 100:.0f}% smaller" if self.out_size < self.src_size \
                else f"{(self.out_size / self.src_size - 1) * 100:.0f}% larger"
        return ""


def build_command(ff: str, job: Job, info: MediaInfo, partial: str, start: float | None = None,
                  length: float | None = None) -> list[str]:
    cmd = [ff, "-hide_banner", "-nostdin", "-y", "-progress", "pipe:1", "-nostats"]
    if start is not None:
        cmd += ["-ss", f"{start:.2f}"]
    cmd += ["-i", job.src]
    if length is not None:
        cmd += ["-t", f"{length:.2f}"]
    cmd += ["-map", "0:v:0"] + audio_args(info)
    cmd += ["-map", "0:s?", "-map", "0:t?", "-map_metadata", "0", "-map_chapters", "0", "-c:s", "copy", "-c:t", "copy"]
    for i, s in enumerate(info.subtitles):
        if s.codec in TEXT_SUBS_FOR_MKV:
            cmd += [f"-c:s:{i}", TEXT_SUBS_FOR_MKV[s.codec]]
    vf = video_filter(info)
    if vf:
        cmd += ["-vf", vf]
    fps = (info.video.fps if info.video and info.video.fps else 25.0) / fps_divisor(info)
    cmd += ["-c:v", ENCODER, "-crf", str(CRF), "-preset", PRESET, "-pix_fmt", "yuv420p10le",
            "-g", str(min(300, max(1, round(fps * KEYFRAME_SECONDS)))), "-svtav1-params", "tune=0"]
    cmd += [partial]
    return cmd


class QueueRunner:
    """Runs jobs one at a time on a background thread. Callbacks run on that thread; the GUI marshals them."""

    def __init__(self, on_update: Callable[[Job], None]):
        self.jobs: list[Job] = []
        self.on_update = on_update
        self.lock = threading.RLock()
        self.thread: threading.Thread | None = None
        self.proc: subprocess.Popen | None = None
        self.current: Job | None = None
        self.pause_after = False
        self._cancel_current = False
        self.load()

    # persistence
    def load(self) -> None:
        data = load_json(QUEUE_FILE, [])
        for d in data if isinstance(data, list) else []:
            try:
                j = Job(**{k: v for k, v in d.items() if k in Job.__dataclass_fields__})
            except TypeError:
                continue
            if j.status == "running":  # interrupted by a crash or a forced close
                j.status, j.message, j.progress = "waiting", "Interrupted last time; press Start to run it again", 0
            if j.status == "waiting" and (j.profile != "av1" or j.container != CONTAINER):
                # queued by an older version with other formats: it now runs with the one fixed recipe
                j.profile, j.quality, j.preset, j.audio, j.container = "av1", CRF, PRESET, "opus", CONTAINER
                j.dst = str(Path(j.dst).with_suffix("." + CONTAINER))
            self.jobs.append(j)

    def save(self) -> None:
        with self.lock:
            save_json(QUEUE_FILE, [asdict(j) for j in self.jobs if not j.sample])

    # control
    def add(self, job: Job) -> None:
        with self.lock:
            self.jobs.append(job)
        self.save()

    @property
    def running(self) -> bool:
        return bool(self.thread and self.thread.is_alive())

    def start(self) -> None:
        self.pause_after = False
        if not self.running:
            self.thread = threading.Thread(target=self._loop, daemon=True)
            self.thread.start()

    def cancel_current(self) -> None:
        self._cancel_current = True
        if self.proc:
            tools.stop_process_tree(self.proc)

    def stop_all(self) -> None:
        self.pause_after = True
        self.cancel_current()

    def remove(self, job_id: str) -> None:
        with self.lock:
            self.jobs = [j for j in self.jobs if j.id != job_id or j.status == "running"]
        self.save()

    def retry(self, job_id: str) -> None:
        with self.lock:
            for j in self.jobs:
                if j.id == job_id and j.status in ("failed", "cancelled"):
                    j.status, j.message, j.progress = "waiting", "", 0
        self.save()

    def move(self, job_id: str, delta: int) -> None:
        with self.lock:
            i = next((k for k, j in enumerate(self.jobs) if j.id == job_id), None)
            if i is None:
                return
            k = i + delta
            if 0 <= k < len(self.jobs):
                self.jobs[i], self.jobs[k] = self.jobs[k], self.jobs[i]
        self.save()

    def clear_finished(self) -> None:
        with self.lock:
            self.jobs = [j for j in self.jobs if j.status not in ("done", "cancelled")]
        self.save()

    # the loop
    def _next(self) -> Job | None:
        with self.lock:
            return next((j for j in self.jobs if j.status == "waiting"), None)

    def _loop(self) -> None:
        while not self.pause_after:
            job = self._next()
            if not job:
                break
            self.run_job(job)
            self.save()

    def run_job(self, job: Job) -> None:
        self.current = job
        self._cancel_current = False
        job.status, job.started, job.progress, job.message = "running", time.time(), 0.0, "Reading the source…"
        self.on_update(job)
        log_path = LOG_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{job.id}.log"
        job.log = str(log_path)
        dst = Path(job.dst)
        partial = dst.with_name(dst.stem + ".partial" + dst.suffix)
        try:
            with open(log_path, "w", encoding="utf-8", errors="replace") as log:
                ff = ffmpeg()
                if not ff:
                    raise RuntimeError(NO_ENCODER)
                if not os.path.exists(job.src):
                    raise FileNotFoundError("The source file is missing.")
                info = probe(job.src)
                if info.error:
                    raise RuntimeError(info.error)
                if not info.video:
                    raise RuntimeError("The source has no video stream.")
                if info.hdr:
                    raise RuntimeError("HDR source: refused rather than converted with wrong colours. Keep the "
                                       "original, or convert it with a tool that tone-maps HDR.")
                job.duration, job.src_size = info.duration, info.size
                if dst.exists():
                    dst = tools.unique_path(dst)
                    job.dst = str(dst)
                    partial = dst.with_name(dst.stem + ".partial" + dst.suffix)
                dst.parent.mkdir(parents=True, exist_ok=True)
                cmd = build_command(ff, job, info, str(partial))
                log.write("$ " + subprocess.list2cmdline(cmd) + "\n\n")
                log.write(f"Source: {info.summary()}\n\n")
                log.flush()
                job.message = ""
                self._run_ffmpeg(cmd, job, log)
                if self._cancel_current:
                    raise InterruptedError
                out = probe(str(partial))
                if out.error or not out.video:
                    raise RuntimeError("The output could not be read back: " + (out.error or "no video"))
                if info.duration and abs(out.duration - info.duration) > max(2.0, info.duration * 0.01):
                    raise RuntimeError(f"Length check failed: output {out.duration:.1f}s, source {info.duration:.1f}s")
                if info.audio and not out.audio:
                    raise RuntimeError("The audio track is missing from the output.")
                out_size = os.path.getsize(partial)
                if info.size and out_size > info.size * (1 - KEEP_IF_SAVING_UNDER):
                    job.out_size = 0
                    job.status, job.progress, job.eta = "done", 1.0, 0
                    job.message = (f"Original kept: the AV1 copy was not smaller ({tools.human_size(out_size)} vs "
                                   f"{tools.human_size(info.size)})")
                    log.write("\nNot smaller than the source; output discarded and original kept.\n")
                    return
                if dst.exists():
                    raise FileExistsError("A file with the output name appeared during conversion; not replaced.")
                os.replace(partial, dst)
                job.out_size = dst.stat().st_size
                job.status, job.progress, job.eta = "done", 1.0, 0
                job.message = f"Done · {tools.human_size(job.out_size)} · {job.saving()}"
                log.write(f"\nPublished {dst}\n")
        except InterruptedError:
            job.status, job.message = ("cancelled", "Cancelled")
        except Exception as exc:
            job.status, job.message = "failed", str(exc)
            try:
                with open(log_path, "a", encoding="utf-8") as log:
                    log.write(f"\nFAILED: {exc}\n")
            except OSError:
                pass
        finally:
            if partial.exists():  # only ever the file this job created
                try:
                    partial.unlink()
                except OSError:
                    pass
            job.finished = time.time()
            self.proc = None
            self.current = None
            self.on_update(job)

    def _run_ffmpeg(self, cmd, job: Job, log) -> None:
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     errors="replace", bufsize=1, **tools.no_window())
        tail: list[str] = []
        last_emit = 0.0
        for line in self.proc.stdout:
            line = line.strip()
            if "=" in line and not line.startswith(("[", "Input", "Output", "Stream")):
                k, _, v = line.partition("=")
                if k == "out_time_us" or k == "out_time_ms":
                    try:
                        t = int(v) / 1e6
                    except ValueError:
                        continue
                    if job.duration:
                        job.progress = max(0.0, min(0.999, t / job.duration))
                        elapsed = time.time() - job.started
                        if job.progress > 0.01:
                            job.eta = elapsed / job.progress - elapsed
                elif k == "speed":
                    job.speed = v
                elif k == "progress":
                    now = time.time()
                    if now - last_emit > 0.5:
                        last_emit = now
                        self.on_update(job)
                continue
            log.write(line + "\n")
            tail = (tail + [line])[-5:]
        self.proc.wait()
        if self.proc.returncode != 0 and not self._cancel_current:
            msg = next((l for l in reversed(tail) if l and not l.startswith("frame=")), "FFmpeg failed")
            raise RuntimeError(f"FFmpeg stopped: {msg}")


def estimate(job: Job, seconds: float = 20.0, on_proc: Callable | None = None) -> dict:
    """Encode a short sample from the middle of the source and project the full size and time."""
    import tempfile
    ff = ffmpeg()
    if not ff:
        raise RuntimeError(NO_ENCODER)
    info = probe(job.src)
    if info.error or not info.video:
        raise RuntimeError(info.error or "No video stream")
    if info.hdr:
        raise RuntimeError("HDR source: not converted (see Queue for why).")
    length = min(seconds, max(1.0, info.duration))
    start = max(0.0, info.duration / 2 - length / 2)
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "sample." + job.container)
        cmd = build_command(ff, job, info, out, start, length)
        t0 = time.time()
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace",
                                **tools.no_window())
        if on_proc:
            on_proc(proc)
        _, err = proc.communicate()
        took = time.time() - t0
        if proc.returncode != 0:
            raise RuntimeError((err or "").strip().splitlines()[-1] if err and err.strip() else "FFmpeg failed")
        size = os.path.getsize(out)
    ratio = info.duration / length if length else 1
    est = size * ratio
    return {"size": est, "src_size": info.size, "time": took * ratio, "ratio": est / info.size if info.size else 0,
            "sample": length}
