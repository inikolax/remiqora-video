"""The user's own video (the graph's «Своё видео» node): checking an upload and making the clip the other nodes read.

A scene's shot is 24 fps H.264 with a sound track and even sides, and the nodes after it (join, montage, «Видео →
видео», «Лица», «Бит-монтаж») count on all of that. A phone video is none of it for sure (30 or variable fps, no sound,
rotation metadata, 4K), so the node never hands the upload on: it makes a normalised copy of the piece asked for.

ffmpeg and ffprobe read the upload with the demuxer its extension names (never by guessing from the content): a file
that is really a playlist or a concat list fails instead of pulling other files in.
"""
from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import Optional

from . import children, config, i18n, proc

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DEMUXER = {".mp4": "mov", ".m4v": "mov", ".mov": "mov", ".webm": "matroska", ".mkv": "matroska"}
EXT = set(DEMUXER)
MAX_BYTES = 500 * 1024 * 1024
MAX_SIDE = 8192          # a larger frame is refused at the upload
FPS = 24
MAX_SECONDS = 180.0      # the longest piece a node takes
VERSION = 1              # of the normalised copy: part of its key

_probes: dict[tuple, Optional[dict]] = {}   # (path, size, mtime) -> probe(): the canvas asks on every save


def _probe_run(args: list[str]) -> str:
    try:
        r = proc.run([config.FFPROBE, "-v", "error", "-protocol_whitelist", "file", *args], capture_output=True, text=True, creationflags=NO_WINDOW, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout if r.returncode == 0 else ""


def _num(x) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return 0.0
    return v if math.isfinite(v) and v > 0 else 0.0


def _read(path: Path, fmt: str) -> Optional[dict]:
    try:
        d = json.loads(_probe_run(["-f", fmt, "-show_streams", "-show_format", "-of", "json", str(path)]))
    except ValueError:
        return None
    streams = d.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")), None)
    if not v or not v.get("width") or not v.get("height"):
        return None
    w, h = int(v["width"]), int(v["height"])
    sar = str(v.get("sample_aspect_ratio") or "").split(":")
    if len(sar) == 2 and _num(sar[0]) and _num(sar[1]):
        w = max(2, round(w * _num(sar[0]) / _num(sar[1])))
    rot = (v.get("tags") or {}).get("rotate")
    for s in v.get("side_data_list") or []:
        rot = s.get("rotation", rot)
    try:
        if round(float(rot or 0)) % 180:   # ffmpeg turns the frames itself: the sides swap
            w, h = h, w
    except (TypeError, ValueError):
        pass
    seconds = _num(v.get("duration"))
    if not seconds:   # webm / mkv: only the file's length is in the header, and its sound may outlast the picture (or, recorded in a
        # browser, there is none at all): where the last picture packet ends
        times = _probe_run(["-f", fmt, "-select_streams", str(v.get("index", "v:0")), "-show_entries", "packet=pts_time,duration_time",
                            "-of", "csv=p=0", str(path)])
        seconds = max((sum(_num(x) for x in t.split(",")[:2]) for t in times.split()), default=0.0) or _num((d.get("format") or {}).get("duration"))
    if not seconds:
        return None
    return {"w": w, "h": h, "seconds": seconds, "audio": any(s.get("codec_type") == "audio" for s in streams)}


def probe(path: Path) -> Optional[dict]:
    """{w, h (as shown: rotation and pixel shape applied), seconds, audio} of an uploaded video; None: not one."""
    fmt = DEMUXER.get(path.suffix.lower())
    if not fmt:
        return None
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_size, st.st_mtime_ns)
    if key not in _probes:
        if len(_probes) > 500:
            _probes.clear()
        _probes[key] = _read(path, fmt)
    return _probes[key]


class Refused(ValueError):
    """An upload that is not kept, with the reason and the HTTP status it means."""
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def receive(stream, dest: Path) -> dict:
    """An upload into `dest`: written in pieces up to the size limit, then probed - a file that is no video (or one too
    large a frame) is not kept. -> probe(dest); Refused."""
    ok = False
    try:
        size = 0
        with open(dest, "wb") as f:
            while chunk := stream.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_BYTES:
                    mb = MAX_BYTES // (1024 * 1024)
                    raise Refused(413, i18n.L(f"Видео больше {mb} МБ", f"The video is over {mb} MB"))
                f.write(chunk)
        info = probe(dest)
        if not info:
            raise Refused(400, i18n.L("Видео не читается: в файле нет картинки или это не mp4, mov, webm или mkv",
                                      "The video can't be read: no picture in the file, or it is not an mp4, mov, webm or mkv"))
        if max(info["w"], info["h"]) > MAX_SIDE:
            raise Refused(400, i18n.L(f"Кадр {info['w']}×{info['h']} слишком большой", f"The frame {info['w']}×{info['h']} is too large"))
        ok = True
        return info
    finally:
        if not ok:
            dest.unlink(missing_ok=True)


def fit(w: int, h: int, box_w: int, box_h: int) -> tuple[int, int]:
    """The copy's size: the video's own proportions inside the project's frame turned to the video's orientation
    (long side to long side), never enlarged, even sides."""
    s = min(1.0, max(box_w, box_h) / max(w, h), min(box_w, box_h) / min(w, h))
    even = lambda x: max(16, round(x * s / 2) * 2)   # noqa: E731
    return even(w), even(h)


def _ffmpeg(args: list[str]) -> None:
    from .engine.comfy import EngineError
    r = children.run([config.FFMPEG, "-nostdin", "-y", "-v", "error", *args], capture_output=True, text=True, creationflags=NO_WINDOW)
    if r.returncode:
        raise EngineError("ffmpeg: " + (r.stderr or "").strip()[-600:])


def make(src: Path, dest: Path, start: float, frames: int, w: int, h: int, audio: bool) -> None:
    """[start, start + frames / 24) of the upload -> dest: exactly `frames` frames at 24 fps, w x h, a stereo 48 kHz
    sound track (silence when the video has none)."""
    secs = f"{frames / FPS:.6f}"
    silence = [] if audio else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    _ffmpeg(["-protocol_whitelist", "file", "-f", DEMUXER[src.suffix.lower()], "-ss", f"{start:.3f}", "-i", str(src), *silence,
             "-map", "0:v:0", "-map", "0:a:0" if audio else "1:a:0",
             "-vf", f"fps={FPS},scale={w}:{h}:flags=lanczos,setsar=1,tpad=stop_mode=clone:stop_duration=1,format=yuv420p",
             "-af", "aresample=48000:async=1:first_pts=0,aformat=channel_layouts=stereo,apad",
             "-frames:v", str(frames), "-t", secs, "-c:v", "libx264", "-crf", "17", "-preset", "fast",
             "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(dest)])


def last_frame(clip: Path, dest: Path) -> None:
    """The last frame of a normalised clip (every frame written over the file: the last one stays)."""
    _ffmpeg(["-sseof", "-0.5", "-i", str(clip), "-update", "1", str(dest)])


def first_frame(src: Path, dest: Path) -> bool:
    """A picture of the upload for its node's card; False when it can't be made (the card then has none)."""
    from .engine.comfy import EngineError
    try:
        _ffmpeg(["-protocol_whitelist", "file", "-f", DEMUXER[src.suffix.lower()], "-i", str(src), "-map", "0:v:0", "-frames:v", "1",
                 "-vf", "scale='min(640,iw)':-2", str(dest)])
    except (EngineError, KeyError):
        return False
    return dest.exists()
