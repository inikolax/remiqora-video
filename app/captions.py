"""«Слова на экране»: the captions of a montage, kept inside it (project.json -> "edit"."captions", or a graph's
«Монтаж» node -> data.edit.captions) and burnt into the video by edit.render with libass.

  {"on": bool, "style": id, "pos": "top"|"middle"|"bottom", "size": 0.6..1.6, "color": "#rrggbb"|"", "accent": ...,
   "karaoke": bool, "items": [{"id", "start", "end", "text", "t": [[s, e] per word]?, "low": [word numbers]?}]}

Times are seconds of the built video. They are a copy of the song's words made when the user asks for it, not a link:
nothing here changes by itself. The preview on the page is drawn by the same libass as the burn (sprites), so what is
seen is what is built."""
from __future__ import annotations

import base64
import collections
import difflib
import functools
import hashlib
import io
import json
import math
import os
import re
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import config, i18n, proc, projects, song
from .engine.comfy import EngineError

router = APIRouter()
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

POSITIONS = {"top": 8, "middle": 5, "bottom": 2}   # ASS numpad alignment
SIZE_RANGE = (0.6, 1.6)
MAX_ITEMS, MAX_TEXT = 2000, 300

# The six looks. `size` is libass's font size on a frame whose short side is 1080; `outline` / `shadow` / `blur` in the
# same pixels. `files`: the Windows fonts' files (to say when one is missing and to measure long words).
STYLES: dict[str, dict] = {
    "clean": {"font": "Segoe UI Semibold", "files": ("seguisb.ttf",), "bold": True, "italic": False, "size": 80,
              "upper": False, "spacing": 0, "box": False, "outline": 2.4, "shadow": 2.4, "blur": 0.8,
              "color": "#ffffff", "accent": "#ffd84d", "edge": "#101014"},
    "poster": {"font": "Impact", "files": ("impact.ttf",), "bold": False, "italic": False, "size": 116,
               "upper": True, "spacing": 1, "box": False, "outline": 6, "shadow": 5, "blur": 0,
               "color": "#ffffff", "accent": "#ffe100", "edge": "#000000"},
    "plate": {"font": "Arial", "files": ("arialbd.ttf",), "bold": True, "italic": False, "size": 70,
              "upper": False, "spacing": 0, "box": True, "outline": 12, "shadow": 0, "blur": 0,
              "color": "#ffffff", "accent": "#6ee7ff", "edge": "#121216"},
    "marker": {"font": "Arial Black", "files": ("ariblk.ttf",), "bold": False, "italic": False, "size": 80,
               "upper": False, "spacing": 0, "box": False, "outline": 4, "shadow": 0, "blur": 0,
               "color": "#ffffff", "accent": "#c6ff3d", "edge": "#14141a"},
    "cinema": {"font": "Georgia", "files": ("georgiai.ttf",), "bold": False, "italic": True, "size": 76,
               "upper": False, "spacing": 0.6, "box": False, "outline": 0.8, "shadow": 3, "blur": 3,
               "color": "#fff3dc", "accent": "#ffb86b", "edge": "#0b0805"},
    "neon": {"font": "Bahnschrift", "files": ("bahnschrift.ttf",), "bold": True, "italic": False, "size": 92,
             "upper": True, "spacing": 3, "box": False, "outline": 1.2, "shadow": 0, "blur": 0.6,
             "color": "#ffffff", "accent": "#ff4fd8", "edge": "#ff4fd8"},
}
DEFAULT_STYLE = "clean"

# The platforms' interface over a 1080x1920 frame, the worst of the three on every side: the «all» row of SAFE in
# frontend/src/lib/release.ts (tools/test_captions.py compares the two). Approximate, as said there.
SAFE_VERTICAL = {"top": 220, "bottom": 480, "left": 60, "right": 150}


# ---------- what is kept ----------
def _num(x, lo: float, hi: float, default: float) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return default
    return min(hi, max(lo, v)) if math.isfinite(v) else default


def _hex(x) -> str:
    return x.lower() if isinstance(x, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", x) else ""


def plain(text: str) -> str:
    """A caption's text as kept: no control characters, spaces collapsed, at most one typed line break at a place."""
    text = re.sub(r"\r\n?|[\u2028\u2029\x0b\x0c\x85]", "\n", str(text or ""))
    text = "".join(c for c in text if c == "\n" or c == "\t" or ord(c) >= 32 and not 0x7f <= ord(c) < 0xa0)
    lines = [" ".join(l.split()) for l in text.split("\n")]
    return "\n".join(l for l in lines if l)[:MAX_TEXT].strip()


def clean(value) -> Optional[dict]:
    """The captions of a montage from what the page sends or the project holds: checked, sorted, never overlapping.
    None: there are none to keep (a montage that never had captions stays exactly as it was)."""
    if not isinstance(value, dict):
        return None
    items, seen = [], set()
    for x in (value.get("items") or [])[:MAX_ITEMS] if isinstance(value.get("items"), list) else []:
        if not isinstance(x, dict):
            continue
        text = plain(x.get("text"))
        start = round(_num(x.get("start"), 0, 36000, 0), 2)
        end = round(_num(x.get("end"), 0, 36000, 0), 2)
        if not text or end - start < 0.05:
            continue
        cid = str(x.get("id") or "")[:16]
        if not re.fullmatch(r"[\w-]+", cid) or cid in seen:
            cid = uuid.uuid4().hex[:8]
        seen.add(cid)
        item = {"id": cid, "start": start, "end": end, "text": text}
        n = len(text.split())
        times = x.get("t")
        if isinstance(times, list) and len(times) == n and all(isinstance(p, (list, tuple)) and len(p) == 2 for p in times):
            out, at = [], start
            for a, b in times:
                a = round(_num(a, at, end, at), 2)
                b = round(_num(b, a, end, end), 2)
                out.append([a, b])
                at = a
            item["t"] = out
        low = [i for i in x.get("low") or [] if isinstance(i, int) and 0 <= i < n] if isinstance(x.get("low"), list) else []
        if low:
            item["low"] = low
        items.append(item)
    items.sort(key=lambda i: (i["start"], i["end"]))
    for a, b in zip(items, items[1:]):   # one caption on screen at a time: libass would push an overlap aside
        if a["end"] > b["start"]:
            a["end"] = b["start"]
    items = [i for i in items if i["end"] - i["start"] >= 0.05]
    for i in items:
        if "t" in i:
            i["t"] = [[min(a, i["end"]), min(b, i["end"])] for a, b in i["t"]]
    on = bool(value.get("on"))
    if not items and not on:
        return None
    style = value.get("style") if value.get("style") in STYLES else DEFAULT_STYLE
    return {"on": on, "style": style, "pos": value.get("pos") if value.get("pos") in POSITIONS else "bottom",
            "size": round(_num(value.get("size"), *SIZE_RANGE, 1.0), 2), "color": _hex(value.get("color")),
            "accent": _hex(value.get("accent")), "karaoke": bool(value.get("karaoke", True)), "items": items}


def burning(value) -> Optional[dict]:
    """The captions that go into the video, or None (off, or nothing to say)."""
    c = clean(value)
    return c if c and c["on"] and c["items"] else None


def key_of(value) -> Optional[list]:
    """What of them the built video depends on (edit.signature): None when nothing is burnt, so turning captions off
    gives the very key the video had without them."""
    c = burning(value)
    if not c:
        return None
    return [c["style"], c["pos"], c["size"], c["color"], c["accent"], c["karaoke"],
            [[i["start"], i["end"], i["text"], i.get("t") if c["karaoke"] else None] for i in c["items"]]]


# ---------- ASS ----------
def escape(text: str) -> str:
    """The user's words as ASS text that draws exactly them: a word joiner after a backslash keeps «\\N», «\\h» and
    the override tags from being read, braces are libass's «\\{» «\\}», a typed line break is «\\N»."""
    text = "".join(c for c in text if c == "\n" or ord(c) >= 32)
    text = text.replace("\\", "\\\u2060").replace("{", "\\{").replace("}", "\\}")
    return text.replace("\n", "\\N")


def _colour(hex_: str, alpha: int = 0) -> str:
    """&HAABBGGRR (ASS: blue first, alpha 00 - opaque)."""
    h = hex_.lstrip("#")
    return f"&H{alpha:02X}{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def _inline(hex_: str) -> str:
    return "&H" + _colour(hex_)[4:] + "&"


def font_dirs() -> list[Path]:
    win = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts"
    return [win, local, Path("/usr/share/fonts/truetype/msttcorefonts")]


def font_file(style: str) -> Optional[Path]:
    for name in STYLES[style]["files"]:
        for d in font_dirs():
            if (d / name).is_file():
                return d / name
    return None


@functools.lru_cache(maxsize=64)
def _pil_font(path: str, size: int):
    from PIL import ImageFont
    return ImageFont.truetype(path, size)


def _fit(style: str, words: list[str], size: float, room: float, spacing: float) -> float:
    """The font size at which the longest word still fits the line: libass breaks lines only between words. PIL's size
    is the em, libass's the line height, so PIL's width is the larger of the two - the fit errs on the small side."""
    f = font_file(style)
    if not f or not words:
        return size
    font = _pil_font(str(f), max(8, round(size)))
    widest = max(font.getlength(w) * 0.95 + spacing * len(w) for w in words)
    return size if widest <= room else max(8.0, size * room / widest)


def margins(w: int, h: int) -> dict:
    """The room for the text: a vertical frame keeps out of the platforms' interface (SAFE_VERTICAL), the same on both
    sides so a line stays in the middle; a wide or square one keeps a plain margin."""
    if h > w * 1.2:
        side = max(SAFE_VERTICAL["left"], SAFE_VERTICAL["right"]) * w / 1080
        return {"side": round(side), "top": round(SAFE_VERTICAL["top"] * h / 1920), "bottom": round(SAFE_VERTICAL["bottom"] * h / 1920)}
    return {"side": round(w * 0.07), "top": round(h * 0.07), "bottom": round(h * 0.08)}


def _stamp(t: float) -> str:
    cs = max(0, round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _text(words: list[str], seps: list[str], marks: dict[int, tuple[str, str]]) -> str:
    """The caption's words with override tags around the marked ones: {word number: (before, after)}."""
    out = ""
    for i, (word, sep) in enumerate(zip(words, seps)):
        before, after = marks.get(i, ("", ""))
        out += before + escape(word) + after + ("\\N" if sep == "\n" else " " if sep else "")
    return out


class Sheet:
    """An ASS file for one frame size: a libass style per look and settings used, events added per caption state."""

    def __init__(self, w: int, h: int):
        self.w, self.h = w, h
        self.styles: dict[str, str] = {}
        self.events: list[str] = []

    def _style(self, style: str, pos: str, color: str) -> str:
        s, m = STYLES[style], margins(self.w, self.h)
        u = min(self.w, self.h) / 1080
        name = f"{style}-{pos}-{color.lstrip('#')}"
        if name not in self.styles:
            edge = _colour(s["edge"], 0x00 if s["box"] else 0x10)
            back = _colour("#000000", 0x60)
            self.styles[name] = (f"Style: {name},{s['font']},{s['size']},{_colour(color)},{_colour(color)},{edge},{back},"
                                 f"{-1 if s['bold'] else 0},{-1 if s['italic'] else 0},0,0,100,100,{s['spacing'] * u:.2f},0,"
                                 f"{3 if s['box'] else 1},{s['outline'] * u:.2f},{s['shadow'] * u:.2f},{POSITIONS[pos]},"
                                 f"{m['side']},{m['side']},{m['top'] if pos == 'top' else m['bottom'] if pos == 'bottom' else 0},1")
        return name

    def add(self, start: float, end: float, text: str, look: dict, hl: int = -1) -> None:
        """One state of a caption from start to end, the word `hl` (-1: none) marked as the sung one."""
        style = look["style"]
        s = STYLES[style]
        color, accent = look.get("color") or s["color"], look.get("accent") or s["accent"]
        parts = re.split(r"(\s+)", plain(text).upper() if s["upper"] else plain(text))
        words, seps = parts[::2], ["\n" if "\n" in x else " " for x in parts[1::2]] + [""]
        if not words or not words[0]:
            return
        u = min(self.w, self.h) / 1080
        tall = 1.2 if self.h > self.w * 1.2 else 1.0   # a vertical clip is watched on a phone: bigger letters
        size = s["size"] * u * tall * look.get("size", 1.0)
        room = self.w - 2 * margins(self.w, self.h)["side"] - 2 * s["outline"] * u
        size = _fit(style, words, size, room, s["spacing"] * u)
        name = self._style(style, look["pos"], color)
        head = f"\\fs{size:.1f}" + (f"\\blur{s['blur'] * u:.2f}" if s["blur"] else "")

        def event(layer: int, tags: str, body: str) -> None:
            self.events.append(f"Dialogue: {layer},{_stamp(start)},{_stamp(end)},{name},,0,0,0,,{{{tags}}}{body}")

        on = 0 <= hl < len(words)
        if style == "neon":   # a soft glow of the accent under the letters
            event(0, f"\\fs{size:.1f}\\bord{7 * u:.2f}\\blur{11 * u:.2f}\\1c{_inline(accent)}\\3c{_inline(accent)}\\3a&H20&", _text(words, seps, {}))
            marks = {hl: (f"{{\\1c{_inline(accent)}\\3c{_inline('#ffffff')}}}", f"{{\\1c{_inline(color)}\\3c{_inline(s['edge'])}}}")} if on else {}
            event(1, head + f"\\3c{_inline(accent)}", _text(words, seps, marks))
        elif style == "marker":   # the sung word on a rounded stroke of the accent, dark letters
            if on:
                under = {hl: (f"{{\\alpha&H00&\\bord{15 * u:.2f}\\1c{_inline(accent)}\\3c{_inline(accent)}}}", "{\\alpha&HFF&}")}
                event(0, f"\\fs{size:.1f}\\shad0\\alpha&HFF&", _text(words, seps, under))
            marks = {hl: (f"{{\\bord0\\1c{_inline(s['edge'])}}}", f"{{\\bord{s['outline'] * u:.2f}\\1c{_inline(color)}}}")} if on else {}
            event(1, head, _text(words, seps, marks))
        else:
            marks = {hl: (f"{{\\1c{_inline(accent)}}}", f"{{\\1c{_inline(color)}}}")} if on else {}
            event(1, head, _text(words, seps, marks))

    def text(self) -> str:
        return ("[Script Info]\nScriptType: v4.00+\n"
                f"PlayResX: {self.w}\nPlayResY: {self.h}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
                "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
                "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
                "MarginR, MarginV, Encoding\n" + "\n".join(self.styles.values()) +
                "\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n" +
                "\n".join(self.events) + "\n")


def states(item: dict, karaoke: bool) -> list[tuple[float, float, int]]:
    """(from, to, the sung word or -1) of a caption: the whole line, or with word times one state a word - a word stays
    marked until the next one starts."""
    a, b, t = item["start"], item["end"], item.get("t")
    if not karaoke or not t:
        return [(a, b, -1)]
    edges = [max(a, min(b, x[0])) for x in t]
    out = [(a, edges[0], -1)] + [(x, edges[i + 1] if i + 1 < len(edges) else b, i) for i, x in enumerate(edges)]
    return [(x, y, i) for x, y, i in out if y - x >= 0.005]


def ass(c: dict, w: int, h: int) -> str:
    """The burnt file's ASS: every state of every caption."""
    sheet = Sheet(w, h)
    for item in c["items"]:
        for a, b, hl in states(item, c["karaoke"]):
            sheet.add(a, b, item["text"], c, hl)
    return sheet.text()


# ---------- the tool ----------
@functools.lru_cache(maxsize=4)
def _has_ass(exe: str) -> bool:
    try:
        r = proc.run([exe, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return False
    return bool(re.search(r"^\s*\S+\s+ass\s", r.stdout or "", re.M))


def problem() -> Optional[str]:
    """A line for the user when this ffmpeg cannot draw captions."""
    if _has_ass(str(config.FFMPEG)):
        return None
    return i18n.L(f"Этот ffmpeg ({config.FFMPEG}) собран без libass и не умеет вжигать слова. Поставьте полную сборку ffmpeg "
                  "и укажите её в «Настройки», или выключите слова в монтаже.",
                  f"This ffmpeg ({config.FFMPEG}) is built without libass and can't burn the captions. Install a full ffmpeg build "
                  "and set it in «Settings», or turn the captions off in the montage.")


def burn_filter(c: dict, size: tuple[int, int], script: Path) -> str:
    """Writes the ASS to `script` and returns the video filter that draws it."""
    from .edit import filter_value
    if why := problem():
        raise EngineError(why)
    script.write_text(ass(c, *size), encoding="utf-8")
    return f"ass=filename={filter_value(script.as_posix())}"


# ---------- the preview: libass draws, the page lays it over the video ----------
_cache: "collections.OrderedDict[str, Optional[dict]]" = collections.OrderedDict()
_cache_lock = threading.Lock()
CACHE = 600
BATCH = 12   # frames held in memory at once (1080x1920: 6 MB a frame)


def _draw(script: Path, w: int, h: int, n: int, ground: int) -> bytes:
    from .edit import filter_value
    # the ground comes in as raw RGB: a lavfi colour source is tagged «limited range», and libass would then draw
    # white as 235
    r = proc.run([config.FFMPEG, "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", "1", "-i", "-",
                  "-vf", f"ass=filename={filter_value(script.as_posix())}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                 input=bytes([ground]) * (w * h * 3 * n), capture_output=True, timeout=120, creationflags=NO_WINDOW)
    if r.returncode or len(r.stdout) != w * h * 3 * n:
        raise EngineError("ffmpeg: " + (r.stderr or b"").decode("utf-8", "replace").strip()[-600:])
    return r.stdout


@functools.lru_cache(maxsize=4)
def _white(exe: str) -> int:
    """What this ffmpeg draws for white on raw RGB: 9.x treats it as «limited range» (235), so the sprite's colours
    are stretched back. Measured once by drawing a white square."""
    sheet = ("[Script Info]\nPlayResX: 64\nPlayResY: 64\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, Outline, "
             "Shadow, Alignment\nStyle: a,Arial,64,&H00FFFFFF,0,0,7\n[Events]\nFormat: Layer, Start, End, Style, Text\n"
             "Dialogue: 0,0:00:00.00,0:00:05.00,a,{\\pos(0,0)\\p1}m 0 0 l 64 0 64 64 0 64\n")
    with tempfile.TemporaryDirectory(prefix="rv-cap-") as d:
        script = Path(d) / "w.ass"
        script.write_text(sheet, encoding="utf-8")
        v = _draw(script, 64, 64, 1, 0)[(32 * 64 + 32) * 3]
    return v if v >= 200 else 255


def sprites(wanted: list[dict], w: int, h: int) -> list[Optional[dict]]:
    """For each state {text, hl, style, pos, size, color, accent} the picture of its text as libass draws it on a w x h
    frame: {x, y, w, h, url: a PNG with alpha}; None for nothing to draw. Drawn over black and over white, the
    difference is the alpha - laid over any picture it gives what libass drawing on that picture would."""
    import numpy as np
    from PIL import Image
    if why := problem():
        raise EngineError(why)
    keys = [hashlib.sha1(json.dumps([w, h, x], sort_keys=True).encode()).hexdigest() for x in wanted]
    with _cache_lock:
        found = {k: _cache[k] for k in keys if k in _cache}
    todo = list({k: x for k, x in zip(keys, wanted) if k not in found}.items())
    for at in range(0, len(todo), BATCH):
        batch = todo[at:at + BATCH]
        sheet = Sheet(w, h)
        for i, (_, x) in enumerate(batch):
            sheet.add(i, i + 1, x["text"], x, x.get("hl", -1))
        with tempfile.TemporaryDirectory(prefix="rv-cap-") as d:
            script = Path(d) / "s.ass"
            script.write_text(sheet.text(), encoding="utf-8")
            black, white = _draw(script, w, h, len(batch), 0), _draw(script, w, h, len(batch), 255)
        for i, (k, _) in enumerate(batch):
            n = w * h * 3
            b = np.frombuffer(black, np.uint8, n, i * n).reshape(h, w, 3).astype(np.int16)
            v = np.frombuffer(white, np.uint8, n, i * n).reshape(h, w, 3).astype(np.int16)
            alpha = np.clip(255 - (v - b).mean(axis=2), 0, 255)
            ys, xs = np.nonzero(alpha > 1)
            if not len(ys):
                found[k] = None
                continue
            y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
            al = alpha[y0:y1, x0:x1]
            rgb = b[y0:y1, x0:x1] * 255.0 / np.maximum(al, 1)[..., None]
            if (white_is := _white(str(config.FFMPEG))) < 255:
                black_is = 16 if white_is == 235 else 0
                rgb = (rgb - black_is) * 255.0 / (white_is - black_is)
            rgb = np.clip(rgb, 0, 255)
            buf = io.BytesIO()
            Image.fromarray(np.dstack([rgb, al]).round().astype(np.uint8), "RGBA").save(buf, "PNG", compress_level=3)
            found[k] = {"x": int(x0), "y": int(y0), "w": int(x1 - x0), "h": int(y1 - y0),
                        "url": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()}
    with _cache_lock:
        for k in keys:
            _cache[k] = found[k]
            _cache.move_to_end(k)
        while len(_cache) > CACHE:
            _cache.popitem(last=False)
    return [found[k] for k in keys]


# ---------- from the song's words ----------
def _norm(word: str) -> str:
    return song._norm(word)


def song_lines(rec: Optional[dict], written: str) -> list[list[dict]]:
    """The song's words with times, line by line [{s, e, word, p}]: the user's own lines and spelling when their text
    is this song's (aligned as song.timed_lines does, a word that was not heard placed between its neighbours), else
    the lines as recognised."""
    heard = [w for line in (rec or {}).get("lines", []) for w in line.get("words", [])]
    if not heard:
        return []
    mine = [l.split() for l in re.sub(r"\[[^\]]*\]", " ", written or "").splitlines() if l.split()]
    flat = [(li, w) for li, line in enumerate(mine) for w in line]
    if flat:
        a = [_norm(str(w["word"])) or f"\0{i}" for i, w in enumerate(heard)]
        b = [_norm(w) or f"\1{i}" for i, (_, w) in enumerate(flat)]
        found: list = [None] * len(flat)
        matched = 0
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if tag == "equal" or tag == "replace" and i2 - i1 == j2 - j1:
                for k in range(i2 - i1):
                    w = heard[i1 + k]
                    found[j1 + k] = (w["start"], w["end"], w.get("p") if tag == "equal" else 0.0)
                    matched += tag == "equal"
        if matched >= song.MIN_MATCH_FRACTION * len(flat):
            i = 0
            while i < len(found):
                if found[i] is not None:
                    i += 1
                    continue
                j = i
                while j < len(found) and found[j] is None:
                    j += 1
                lo = found[i - 1][1] if i else max(0.0, (found[j][0] if j < len(found) else 0.0) - 0.4 * (j - i))
                hi = found[j][0] if j < len(found) else lo + 0.4 * (j - i)
                span = max(hi - lo, 0.02 * (j - i))
                for k in range(i, j):
                    found[k] = (lo + span * (k - i) / (j - i), lo + span * (k - i + 1) / (j - i), 0.0)
                i = j
            out: dict[int, list[dict]] = {}
            for (li, word), (s, e, p) in zip(flat, found):
                out.setdefault(li, []).append({"s": s, "e": e, "word": word, "p": p})
            return [out[k] for k in sorted(out)]
    return [[{"s": w["start"], "e": w["end"], "word": str(w["word"]).strip(), "p": w.get("p")} for w in line["words"]]
            for line in rec.get("lines", []) if line.get("words")]


def _pieces(words: list[dict], most: int) -> list[list[dict]]:
    """A sung line cut into captions of at most `most` characters: at the longest pause among the places near the middle."""
    if len(words) < 2 or len(" ".join(w["word"] for w in words)) <= most:
        return [words]
    n = len(" ".join(w["word"] for w in words))

    def score(k: int) -> float:
        left = len(" ".join(w["word"] for w in words[:k]))
        return min(1.0, max(0.0, words[k]["s"] - words[k - 1]["e"])) - abs(left / n - 0.5) * 1.6
    k = max(range(1, len(words)), key=score)
    return _pieces(words[:k], most) + _pieces(words[k:], most)


def from_words(lines: list[list[dict]], offset: float, delay: float, duration: float, w: int, h: int) -> list[dict]:
    """Captions in the video's time from the song's lines: the video plays the song from `offset`, `delay` seconds
    after its start."""
    most = 22 if h > w * 1.2 else 30 if h >= w * 0.9 else 42
    shift = delay - offset
    items = []
    for line in lines:
        here = [{**x, "s": x["s"] + shift, "e": x["e"] + shift} for x in line]
        here = [x for x in here if x["e"] > max(0.0, delay) + 0.05 and x["s"] < duration - 0.05]
        for piece in _pieces(here, most) if here else []:
            a = max(0.0, piece[0]["s"])
            b = min(duration, max(piece[-1]["e"], a + 0.4))
            times = [[round(max(a, x["s"]), 2), round(min(b, max(x["e"], x["s"])), 2)] for x in piece]
            items.append({"id": uuid.uuid4().hex[:8], "start": round(a, 2), "end": round(b, 2),
                          "text": " ".join(x["word"] for x in piece), "t": times,
                          "low": [i for i, x in enumerate(piece) if x["p"] is not None and x["p"] < 0.5]})
    for a, b in zip(items, items[1:]):   # a short breath between lines: the line stays until the next one
        if 0 < b["start"] - a["end"] < 0.35:
            a["end"] = b["start"]
    return (clean({"on": True, "items": items}) or {}).get("items") or []


# ---------- .srt ----------
def srt(items: list[dict]) -> str:
    def at(t: float) -> str:
        ms = round(t * 1000)
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    # «-->» would read as a time line, an empty line would end the block
    return "".join(f"{n}\r\n{at(i['start'])} --> {at(i['end'])}\r\n" + plain(i["text"]).replace("-->", "→").replace("\n", "\r\n") + "\r\n\r\n"
                   for n, i in enumerate(items, 1))


# ---------- API ----------
def _project(pid: str) -> dict:
    try:
        return projects.load(pid)
    except projects.NotFound as e:
        raise HTTPException(404, i18n.L("Проект не найден", "Project not found")) from e


def _node(proj: dict, node: str):
    """(graph context, the «Монтаж» node)."""
    from . import graph
    g = graph.load(proj["id"])
    n = graph.node(g, node)
    if not n or n["type"] != "montage":
        raise HTTPException(404, i18n.L("Нет такого узла «Монтаж»", "No such «Montage» node"))
    return graph.Ctx(proj, g), n


def _song_of_file(path: Path) -> Optional[str]:
    """The id of the song library's entry that is this very file (song.store names them by their bytes)."""
    if not path.is_file():
        return None
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    sid = h.hexdigest()[:12]
    return sid if (song.SONGS / sid).is_dir() else None


def track_of(proj: dict, node: Optional[str]) -> tuple[Optional[str], Optional[str], float, float]:
    """(the song's id, the track's name, from which second of it the video plays it, how late in the video)."""
    if node:
        from . import graph
        c, _ = _node(proj, node)
        try:
            track = graph.montage_track(c, node, graph.montage_of(c, node))
        except EngineError:
            track = None
        if not track:
            return None, None, 0.0, 0.0
        src = c.inputs(node, "track")[0]
        sid = graph._out(c, *src).song
        path = c.folder / track["file"]
    else:
        track = proj.get("settings", {}).get("track") or {}
        if not track.get("file"):
            return None, None, 0.0, 0.0
        sid, path = None, projects.folder(proj["id"]) / track["file"]
    sid = sid or _song_of_file(path)
    name = song.name_of(sid) if sid else track.get("name") or path.name
    return sid, name, float(track.get("offset") or 0), float(track.get("delay") or 0)


@router.get("/api/captions/info")
def info():
    return {"problem": problem(), "safe": SAFE_VERTICAL,
            "styles": [{"id": k, "font": s["font"], "color": s["color"], "accent": s["accent"], "missing": font_file(k) is None}
                       for k, s in STYLES.items()]}


class State(BaseModel):
    text: str = Field("", max_length=600)
    hl: int = -1
    style: str = DEFAULT_STYLE
    pos: str = "bottom"
    size: float = 1.0
    color: str = ""
    accent: str = ""


class SpriteRequest(BaseModel):
    width: int = Field(ge=64, le=4096)
    height: int = Field(ge=64, le=4096)
    states: list[State] = Field(max_length=48)


@router.post("/api/captions/sprites")
def draw_sprites(req: SpriteRequest):
    wanted = [{"text": plain(s.text), "hl": s.hl, "style": s.style if s.style in STYLES else DEFAULT_STYLE,
               "pos": s.pos if s.pos in POSITIONS else "bottom", "size": round(_num(s.size, *SIZE_RANGE, 1.0), 2),
               "color": _hex(s.color), "accent": _hex(s.accent)} for s in req.states]
    try:
        return {"sprites": sprites(wanted, req.width, req.height)}
    except (EngineError, OSError, subprocess.SubprocessError) as e:
        raise HTTPException(400, str(e)) from e


def hdr_output(proj: dict, node: str) -> bool:
    """Whether the video leaves through the HDR pass: the storyboard's output setting; on a canvas - any «Выход» node's."""
    if not node:
        return bool(((proj.get("settings") or {}).get("output") or {}).get("hdr"))
    from . import graph
    g = graph.load(proj["id"]) or {}
    return any(n.get("type") == "output" and ((n.get("data") or {}).get("output") or {}).get("hdr") for n in g.get("nodes") or [])


@router.get("/api/projects/{pid}/captions/source")
def source(pid: str, duration: float = Query(ge=0, le=36000), width: int = Query(ge=64, le=8192),
           height: int = Query(ge=64, le=8192), node: str = ""):
    """What «Из песни» would give: the captions from the song's words, or why there are none. Nothing is recognised or
    saved here."""
    proj = _project(pid)
    sid, name, offset, delay = track_of(proj, node or None)
    out = {"song": sid, "name": name, "items": [], "reason": None, "hdr": hdr_output(proj, node)}
    if not name:
        out["reason"] = "no_track"
    elif not sid:
        out["reason"] = "not_song"
    else:
        rec = song.recognised(sid)
        if not rec:
            out["reason"] = "no_words"
        else:
            out["items"] = from_words(song_lines(rec, song.text_of(sid)), offset, delay, duration, width, height)
            if not out["items"]:
                out["reason"] = "none_here"
    return out


@router.get("/api/projects/{pid}/captions.srt")
def download_srt(pid: str, node: str = ""):
    proj = _project(pid)
    if node:
        _, n = _node(proj, node)
        ed = n["data"].get("edit") or {}
    else:
        ed = proj.get("edit") or {}
    items = (clean(ed.get("captions")) or {}).get("items")
    if not items:
        raise HTTPException(400, i18n.L("Слов в монтаже ещё нет", "The montage has no captions yet"))
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", str(proj.get("name") or "")).strip()[:80] or "captions"
    return Response("\ufeff" + srt(items), media_type="application/x-subrip; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=\"captions.srt\"; filename*=UTF-8''{quote(name)}.srt"})
