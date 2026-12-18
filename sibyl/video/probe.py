"""Read what is inside a video file with FFprobe (or FFmpeg's own report when FFprobe is missing)."""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field

from sibyl.core import tools

VIDEO_EXT = {".mkv", ".mp4", ".m4v", ".mov", ".avi", ".webm", ".wmv", ".ts", ".m2ts", ".mts", ".flv", ".mpg",
             ".mpeg", ".vob", ".3gp", ".ogv"}
HDR_TRANSFERS = {"smpte2084", "arib-std-b67"}


@dataclass
class Stream:
    index: int
    kind: str
    codec: str
    language: str = ""
    title: str = ""
    width: int = 0
    height: int = 0
    fps: float = 0.0
    pix_fmt: str = ""
    transfer: str = ""
    channels: int = 0
    default: bool = False


@dataclass
class MediaInfo:
    path: str
    duration: float = 0.0
    size: int = 0
    bitrate: int = 0
    container: str = ""
    streams: list[Stream] = field(default_factory=list)
    chapters: int = 0
    error: str = ""

    @property
    def video(self) -> Stream | None:
        return next((s for s in self.streams if s.kind == "video"), None)

    @property
    def audio(self) -> list[Stream]:
        return [s for s in self.streams if s.kind == "audio"]

    @property
    def subtitles(self) -> list[Stream]:
        return [s for s in self.streams if s.kind == "subtitle"]

    @property
    def hdr(self) -> bool:
        v = self.video
        return bool(v and v.transfer in HDR_TRANSFERS)

    @property
    def ten_bit(self) -> bool:
        v = self.video
        return bool(v and re.search(r"(10|12)(le|be)", v.pix_fmt or ""))

    def summary(self) -> str:
        v = self.video
        parts = []
        if v:
            parts.append(f"{v.width}×{v.height} {v.codec.upper()}" + (f" {v.fps:.3g} fps" if v.fps else ""))
            if self.hdr:
                parts.append("HDR")
        if self.audio:
            a = self.audio[0]
            parts.append(f"{a.codec.upper()} {a.channels}ch" + (f" +{len(self.audio) - 1}" if len(self.audio) > 1 else ""))
        if self.subtitles:
            parts.append(f"{len(self.subtitles)} subtitles")
        parts.append(tools.human_time(self.duration))
        parts.append(tools.human_size(self.size))
        return " · ".join(parts)


def _fps(rate: str) -> float:
    try:
        n, d = rate.split("/")
        return float(n) / float(d) if float(d) else 0.0
    except (ValueError, AttributeError):
        return 0.0


def probe(path: str) -> MediaInfo:
    info = MediaInfo(path)
    fp = tools.ffprobe_path()
    try:
        if fp:
            out = subprocess.run([fp, "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                                  "-show_chapters", path], capture_output=True, text=True, timeout=60,
                                 errors="replace", **tools.no_window())
            if out.returncode != 0:
                info.error = (out.stderr.strip().splitlines() or ["FFprobe could not read the file"])[-1]
                return info
            return _from_json(info, json.loads(out.stdout or "{}"))
        ff = tools.ffmpeg_path()
        if not ff:
            info.error = "FFmpeg is not installed."
            return info
        out = subprocess.run([ff, "-hide_banner", "-i", path], capture_output=True, text=True, timeout=60,
                             errors="replace", **tools.no_window())
        return _from_banner(info, out.stderr)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        info.error = str(exc)
        return info


def _from_json(info: MediaInfo, data: dict) -> MediaInfo:
    fmt = data.get("format", {})
    info.duration = float(fmt.get("duration") or 0)
    info.size = int(fmt.get("size") or 0)
    info.bitrate = int(fmt.get("bit_rate") or 0)
    info.container = fmt.get("format_name", "")
    info.chapters = len(data.get("chapters") or [])
    for s in data.get("streams", []):
        kind = s.get("codec_type", "")
        if kind not in ("video", "audio", "subtitle"):
            continue
        if kind == "video" and (s.get("disposition") or {}).get("attached_pic"):
            continue  # cover art, not a picture stream
        tags = s.get("tags") or {}
        info.streams.append(Stream(
            int(s.get("index", 0)), kind, s.get("codec_name", "?"), tags.get("language", ""), tags.get("title", ""),
            int(s.get("width") or 0), int(s.get("height") or 0), _fps(s.get("avg_frame_rate") or s.get("r_frame_rate", "")),
            s.get("pix_fmt", ""), s.get("color_transfer", ""), int(s.get("channels") or 0),
            bool((s.get("disposition") or {}).get("default"))))
    return info


def _from_banner(info: MediaInfo, text: str) -> MediaInfo:
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", text)
    if m:
        info.duration = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    try:
        import os
        info.size = os.path.getsize(info.path)
    except OSError:
        pass
    for m in re.finditer(r"Stream #0:(\d+)(?:\[\w+\])?(?:\((\w+)\))?: (Video|Audio|Subtitle): (\w+)([^\n]*)", text):
        idx, lang, kind, codec, rest = m.groups()
        st = Stream(int(idx), kind.lower(), codec, lang or "", default="(default)" in rest)
        if kind == "Video":
            if "attached pic" in rest:
                continue
            r = re.search(r"(\d{2,5})x(\d{2,5})", rest)
            if r:
                st.width, st.height = int(r.group(1)), int(r.group(2))
            f = re.search(r"([\d.]+) fps", rest)
            st.fps = float(f.group(1)) if f else 0.0
            pf = re.search(r", (yuv\w+|rgb\w+|p010\w*)", rest)
            st.pix_fmt = pf.group(1) if pf else ""
            if "smpte2084" in rest or "arib-std-b67" in rest:
                st.transfer = "smpte2084" if "smpte2084" in rest else "arib-std-b67"
        elif kind == "Audio":
            st.channels = 6 if "5.1" in rest else 8 if "7.1" in rest else 2 if "stereo" in rest else 1 if "mono" in rest else 0
        info.streams.append(st)
    if not info.streams:
        info.error = "No audio or video streams were found."
    return info
