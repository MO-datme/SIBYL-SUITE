"""Video conversion: profiles, safe output names, and a queue that keeps going past a failed job."""
from __future__ import annotations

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

# name, encoder, family, quality flag and range/default, extra args, label for the quality slider
PROFILES = {
    "av1": {"label": "AV1 · archive (SVT-AV1, 10-bit)", "encoder": "libsvtav1", "codec": "AV1",
            "q": ("-crf", 18, 45, 28), "args": ["-preset", "{preset}", "-pix_fmt", "yuv420p10le",
                                                "-svtav1-params", "tune=0"], "presets": ["4", "5", "6", "8", "10"],
            "preset": "5", "note": "Smallest files at a given quality. Slow on older CPUs; plays on most devices "
                                   "from 2020 onward."},
    "hevc": {"label": "HEVC / H.265 (x265, 10-bit)", "encoder": "libx265", "codec": "HEVC",
             "q": ("-crf", 16, 32, 22), "args": ["-preset", "{preset}", "-pix_fmt", "yuv420p10le", "-x265-params",
                                                 "log-level=error"],
             "presets": ["slower", "slow", "medium", "fast", "faster"], "preset": "medium",
             "note": "Good compression and wide hardware support (TVs, phones)."},
    "h264": {"label": "H.264 · most compatible (x264)", "encoder": "libx264", "codec": "H.264",
             "q": ("-crf", 14, 30, 20), "args": ["-preset", "{preset}", "-pix_fmt", "yuv420p"],
             "presets": ["slower", "slow", "medium", "fast", "veryfast"], "preset": "slow",
             "note": "Plays everywhere. Larger files than HEVC or AV1."},
    "hevc_nvenc": {"label": "HEVC · NVIDIA GPU (fast)", "encoder": "hevc_nvenc", "codec": "HEVC",
                   "q": ("-cq", 18, 36, 26), "args": ["-preset", "{preset}", "-rc", "vbr", "-b:v", "0"],
                   "presets": ["p7", "p6", "p5", "p4"], "preset": "p6", "gpu": True,
                   "note": "Hardware encoding: very fast, slightly larger files than x265."},
    "av1_nvenc": {"label": "AV1 · NVIDIA GPU (RTX 40 and newer)", "encoder": "av1_nvenc", "codec": "AV1",
                  "q": ("-cq", 18, 45, 30), "args": ["-preset", "{preset}", "-rc", "vbr", "-b:v", "0"],
                  "presets": ["p7", "p6", "p5"], "preset": "p6", "gpu": True, "note": "Hardware AV1."},
    "hevc_qsv": {"label": "HEVC · Intel GPU (Quick Sync)", "encoder": "hevc_qsv", "codec": "HEVC",
                 "q": ("-global_quality", 18, 36, 25), "args": ["-preset", "{preset}"],
                 "presets": ["veryslow", "slow", "medium", "fast"], "preset": "slow", "gpu": True,
                 "note": "Hardware encoding on Intel graphics."},
    "hevc_amf": {"label": "HEVC · AMD GPU (Windows)", "encoder": "hevc_amf", "codec": "HEVC",
                 "q": ("-qp_i", 18, 36, 24), "args": ["-quality", "{preset}", "-rc", "cqp"],
                 "presets": ["quality", "balanced", "speed"], "preset": "quality", "gpu": True,
                 "note": "Hardware encoding on AMD graphics under Windows."},
    "hevc_vaapi": {"label": "HEVC · VA-API GPU (Linux)", "encoder": "hevc_vaapi", "codec": "HEVC",
                   "q": ("-qp", 18, 36, 25), "args": [], "presets": ["default"], "preset": "default", "gpu": True,
                   "vaapi": True, "note": "Hardware encoding through VA-API on Linux (AMD and Intel)."},
}
AUDIO_MODES = {"copy": "Keep original audio", "opus": "Opus 96 kb/s per channel", "aac": "AAC 192 kb/s (stereo)"}
CONTAINERS = {"mkv": "MKV (keeps everything)", "mp4": "MP4 (most compatible)"}

LOG_DIR = paths.folder("state", "video_logs")
QUEUE_FILE = paths.folder("state") / "video_queue.json"


def available_profiles() -> dict:
    enc = tools.encoders()
    return {k: v for k, v in PROFILES.items() if v["encoder"] in enc}


_gpu_ok: dict[str, bool] = {}


def gpu_works(key: str) -> bool:
    """A one-second test encode: listing an encoder does not mean the hardware is there."""
    if key in _gpu_ok:
        return _gpu_ok[key]
    spec = PROFILES[key]
    ff = tools.ffmpeg_path()
    ok = False
    if ff:
        cmd = [ff, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30",
               "-t", "1"]
        if spec.get("vaapi"):
            cmd = [ff, "-hide_banner", "-loglevel", "error", "-vaapi_device", "/dev/dri/renderD128", "-f", "lavfi",
                   "-i", "testsrc2=size=640x360:rate=30", "-t", "1", "-vf", "format=nv12,hwupload"]
        cmd += ["-c:v", spec["encoder"], "-f", "null", "-"]
        try:
            ok = subprocess.run(cmd, capture_output=True, timeout=30, **tools.no_window()).returncode == 0
        except (OSError, subprocess.SubprocessError):
            ok = False
    _gpu_ok[key] = ok
    return ok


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


def output_path(src: str, out_dir: str, container: str, codec: str, tidy: bool) -> Path:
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
    profile: str
    quality: int
    preset: str
    audio: str = "copy"
    container: str = "mkv"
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
    spec = PROFILES[job.profile]
    cmd = [ff, "-hide_banner", "-nostdin", "-y", "-progress", "pipe:1", "-nostats"]
    if spec.get("vaapi"):
        cmd += ["-vaapi_device", "/dev/dri/renderD128"]
    if start is not None:
        cmd += ["-ss", f"{start:.2f}"]
    cmd += ["-i", job.src]
    if length is not None:
        cmd += ["-t", f"{length:.2f}"]
    cmd += ["-map", "0:v:0", "-map", "0:a?", "-map_metadata", "0", "-map_chapters", "0"]
    if job.container == "mkv":
        cmd += ["-map", "0:s?", "-c:s", "copy"]
    else:
        text_subs = [s for s in info.subtitles if s.codec in ("subrip", "ass", "ssa", "mov_text", "webvtt")]
        if text_subs:
            cmd += ["-map", "0:s?", "-c:s", "mov_text"]
    if spec.get("vaapi"):
        cmd += ["-vf", "format=nv12|vaapi,hwupload"]
    flag = spec["q"][0]
    cmd += ["-c:v", spec["encoder"], flag, str(job.quality)]
    cmd += [a.replace("{preset}", job.preset) for a in spec["args"]]
    if job.profile == "hevc_amf":
        cmd += ["-qp_p", str(job.quality)]
    if job.audio == "copy":
        cmd += ["-c:a", "copy"] if job.container == "mkv" else ["-c:a", "aac", "-b:a", "192k"]
    elif job.audio == "opus" and job.container == "mkv":
        cmd += ["-c:a", "libopus", "-b:a", "96k", "-ac", "2"] if not info.audio or info.audio[0].channels <= 2 else \
            ["-c:a", "libopus", "-b:a", f"{96 * min(info.audio[0].channels, 8)}k", "-mapping_family", "1"]
    else:
        cmd += ["-c:a", "aac", "-b:a", "192k", "-ac", "2"]
    if job.container == "mp4":
        cmd += ["-movflags", "+faststart"]
        if spec["codec"] == "HEVC":
            cmd += ["-tag:v", "hvc1"]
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
                ff = tools.ffmpeg_path()
                if not ff:
                    raise RuntimeError("FFmpeg was not found. Install it from Settings › Components.")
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
                if len(out.audio) < len(info.audio):
                    raise RuntimeError("Some audio tracks are missing from the output.")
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
    ff = tools.ffmpeg_path()
    if not ff:
        raise RuntimeError("FFmpeg was not found.")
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
