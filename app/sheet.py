"""The storyboard sheet: a video's scenes on paper - frame, number, time, part of the song, camera, the scene's words -
as one long PNG or a paged PDF (A4), to look through before shooting, to show a friend, to keep in notes.

Made in memory at the press of the button (nothing is written into the project), drawn with Pillow alone. A scene's
picture is its start frame; a scene without one that is shot shows the first frame of its shot."""
from __future__ import annotations

import io
import os
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import config, fsio, i18n, projects, render
from .planner import prompts

FFMPEG_TIMEOUT = 20
MAX_SCENES = 300

INK, SOFT, MUTED, RULE, PAPER, BLANK = (24, 24, 32), (62, 62, 76), (118, 118, 134), (220, 220, 228), (255, 255, 255), (240, 240, 244)
GRAD = ((147, 51, 234), (219, 39, 119))   # studio.css --grad, the title's one mark of colour
MARGIN, GAP, TOP = 60, 28, 118            # page pixels at 150 dpi
LH_HEAD, LH_CAM, LH = 34, 27, 27

# what the page calls them (frontend locales/board.ts `framing`, `cam`), said by the server for the sheet
FRAMINGS = {"extreme_wide": ("Дальний план", "Extreme wide"), "wide": ("Общий план", "Wide shot"), "full": ("Полный рост", "Full shot"),
            "medium": ("Средний (по пояс)", "Medium"), "medium_close": ("Средне-крупный", "Medium close-up"),
            "close": ("Крупный план", "Close-up"), "detail": ("Деталь", "Detail")}
MOVES = {"static": ("статично", "static"), "push_in": ("медленный наезд", "slow push in"), "pull_back": ("отъезд", "pull back"),
         "track_side": ("сопровождение сбоку", "tracking from the side"), "track_front": ("камера пятится перед героем", "camera backs away"),
         "follow": ("следом сзади", "following"), "orbit": ("облёт", "orbit"), "pan": ("панорама", "pan"), "rise": ("подъём камеры", "rise"),
         "handheld": ("с рук", "handheld")}
PARTS = {"intro": ("вступление", "intro"), "groove": ("куплет", "verse"), "chorus": ("припев", "chorus"), "drop": ("дроп", "drop"),
         "break": ("брейк", "break"), "outro": ("концовка", "outro")}   # a clip scene's `part`, the page's words (locales/idea.ts)


@dataclass
class Card:
    n: int
    at: float
    seconds: float
    part: str
    camera: str
    text: str
    image: Optional[Image.Image]
    note: str          # what stands where there is no picture


def _said(table: dict, key: object) -> str:
    pair = table.get(str(key or ""))
    return i18n.L(*pair) if pair else ""


def mmss(s: float) -> str:
    s = int(s + 1e-6)
    return f"{s // 60}:{s % 60:02d}"


def _open(path: Path) -> Optional[Image.Image]:
    try:
        with Image.open(path) as im:
            im.draft("RGB", (1200, 1200))   # a large JPEG is read small
            return ImageOps.exif_transpose(im).convert("RGB")
    except Exception:  # noqa: BLE001 - a broken picture is a blank card, not a failed sheet
        return None


def _first_frame(mp4: Path) -> Optional[Image.Image]:
    try:
        r = subprocess.run([config.FFMPEG, "-v", "error", "-nostdin", "-i", str(mp4), "-frames:v", "1", "-f", "image2pipe",
                            "-c:v", "png", "-"], capture_output=True, timeout=FFMPEG_TIMEOUT,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return Image.open(io.BytesIO(r.stdout)).convert("RGB") if r.returncode == 0 and r.stdout else None
    except Exception:  # noqa: BLE001
        return None


def _shots(proj: dict) -> dict[str, str]:
    """{scene id: its shot's file} of the newest renders (an older one fills what the newest does not have)."""
    out: dict[str, str] = {}
    for r in sorted((proj.get("renders") or {}).values(), key=lambda r: r.get("finished") or 0):
        for x in r.get("shots") or []:
            if x.get("id") and x.get("file"):
                out[x["id"]] = x["file"]
    return out


def cards(proj: dict) -> list[Card]:
    plan = proj.get("plan") or {}
    scenes = (plan.get("scenes") or [])[:MAX_SCENES]
    base, shots, out, at = projects.folder(proj["id"]), _shots(proj), [], 0.0
    for i, s in enumerate(scenes):
        seconds = render.scene_seconds(s)
        if plan.get("clip") and isinstance(s.get("start"), (int, float)):
            at = float(s["start"])
        image = None
        if (f := projects.node_file(base, s.get("start_photo"), library=True)) and f.is_file():
            image = _open(f)
        if image is None and (f := projects.node_file(base, shots.get(render.sid(s)))) and fsio.ready(f):
            image = _first_frame(f)
        note = ""
        if image is None:
            src = prompts.from_of(plan, s) if s.get("kind") == "continue" else None
            note = (i18n.L(f"продолжение сцены {src['index'] + 1}", f"goes on from scene {src['index'] + 1}") if src
                    else i18n.L("без кадра — по тексту", "no frame: from the words"))
        beats = s.get("beats_ru") or s.get("beats_en") or []
        text = " ".join(" ".join(str(b).split()) for b in beats if str(b or "").strip())
        camera = " · ".join(x for x in (_said(FRAMINGS, s.get("framing")), _said(MOVES, s.get("camera"))) if x)
        out.append(Card(i + 1, at, seconds, _said(PARTS, s.get("part")), camera, text, image, note))
        at += seconds
    return out


# ---------- drawing ----------

@lru_cache(maxsize=32)
def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    """A face with Cyrillic: Segoe UI or Arial on Windows, DejaVu or Liberation elsewhere."""
    win = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    names = ([win / "segoeuib.ttf", win / "arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"] if bold
             else [win / "segoeui.ttf", win / "arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"])
    for f in names:
        try:
            return ImageFont.truetype(str(f), size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def clip_line(text: str, f: ImageFont.FreeTypeFont, width: int) -> str:
    """One line no wider than `width`, with «…» when cut."""
    if f.getlength(text) <= width:
        return text
    while text and f.getlength(text + "…") > width:
        text = text[:-1]
    return text.rstrip(" ,.;:—-·") + "…"


def wrap(text: str, f: ImageFont.FreeTypeFont, width: int, lines: int) -> list[str]:
    """Words into at most `lines` lines; a word longer than a line is broken; what did not fit ends the last with «…»."""
    words, out, cur = text.split(), [], ""
    while words and len(out) < lines:
        w = words.pop(0)
        if f.getlength(f"{cur} {w}".strip()) <= width:
            cur = f"{cur} {w}".strip()
            continue
        if cur:
            out.append(cur)
            cur = ""
            words.insert(0, w)
            continue
        cut = len(w)
        while cut > 1 and f.getlength(w[:cut]) > width:
            cut -= 1
        out.append(w[:cut])
        words.insert(0, w[cut:])
    if cur and len(out) < lines:
        out.append(cur)
        cur = ""
    if (words or cur) and out:
        out[-1] = clip_line(out[-1] + "…", f, width).replace("……", "…")
    return out


@dataclass
class Layout:
    width: int
    height: int      # a PDF page's
    cols: int
    cell: int        # a column's width
    frame: int       # a picture's height
    rows: int        # on a page
    lines: int       # of a scene's words

    @property
    def card(self) -> int:
        return self.frame + 10 + LH_HEAD + LH_CAM + self.lines * LH + 8


def layout(ratio: float) -> Layout:
    """A4 at 150 dpi by the video's frame: wide and square videos on a landscape page, tall ones on an upright page."""
    ratio = min(2.4, max(0.45, ratio or 16 / 9))
    width, height = (1754, 1240) if ratio >= 0.9 else (1240, 1754)
    cols = 3 if ratio >= 1.3 else 4
    cell = (width - 2 * MARGIN - (cols - 1) * GAP) // cols
    frame = round(cell / ratio)
    room = height - TOP - MARGIN
    fixed = frame + 10 + LH_HEAD + LH_CAM + 8
    rows = max(1, (room + GAP) // (fixed + 3 * LH + GAP))
    lines = min(8, max(2, ((room + GAP) // rows - GAP - fixed) // LH))
    return Layout(width, height, cols, cell, frame, rows, lines)


def _header(img: Image.Image, d: ImageDraw.ImageDraw, lay: Layout, title: str, about: str, page: str) -> None:
    bold, small = font(34, True), font(19)
    right = d.textlength(page, font=small) if page else 0
    d.text((MARGIN, 34), clip_line(title, bold, lay.width - 2 * MARGIN - int(right) - 30), font=bold, fill=INK)
    d.text((MARGIN, 76), clip_line(about, small, lay.width - 2 * MARGIN), font=small, fill=MUTED)
    if page:
        d.text((lay.width - MARGIN - right, 46), page, font=small, fill=MUTED)
    bar = Image.linear_gradient("L").rotate(90).resize((96, 5))
    img.paste(Image.composite(Image.new("RGB", bar.size, GRAD[1]), Image.new("RGB", bar.size, GRAD[0]), bar), (MARGIN, 24))


def _card(img: Image.Image, d: ImageDraw.ImageDraw, lay: Layout, c: Card, x: int, y: int) -> None:
    box = (x, y, x + lay.cell, y + lay.frame)
    if c.image is not None:
        img.paste(ImageOps.fit(c.image, (lay.cell, lay.frame), Image.LANCZOS), (x, y))
        d.rectangle(box, outline=RULE)
    else:
        d.rectangle(box, fill=BLANK, outline=RULE)
        small = font(19)
        note = clip_line(c.note, small, lay.cell - 24)
        d.text((x + (lay.cell - d.textlength(note, font=small)) / 2, y + lay.frame / 2 - 12), note, font=small, fill=MUTED)
    y += lay.frame + 10
    num, meta = font(25, True), font(18)
    d.text((x, y), str(c.n), font=num, fill=INK)
    left = x + d.textlength(str(c.n), font=num) + 12
    when = f"{mmss(c.at)}–{mmss(c.at + c.seconds)} · {c.seconds:g} {i18n.L('с', 's')}"
    d.text((left, y + 8), clip_line(" · ".join(z for z in (when, c.part) if z), meta, int(x + lay.cell - left)), font=meta, fill=MUTED)
    y += LH_HEAD
    cam = font(18, True)
    d.text((x, y), clip_line(c.camera, cam, lay.cell), font=cam, fill=SOFT)
    y += LH_CAM
    words = font(19)
    for line in wrap(c.text or i18n.L("Сцена ещё не расписана", "Not written yet"), words, lay.cell, lay.lines):
        d.text((x, y), line, font=words, fill=INK if c.text else MUTED)
        y += LH


def pages(proj: dict, paged: bool = True) -> list[Image.Image]:
    """The sheet's pictures: A4 pages, or (not `paged`) one as long as it needs."""
    from . import videomodels
    st = proj.get("settings") or {}
    try:
        w, h = render.size(st, videomodels.card(st.get("video_model")))
    except Exception:  # noqa: BLE001 - a setting this build does not know: a wide sheet
        w, h = 16, 9
    lay, xs = layout(w / h), cards(proj)
    per = lay.rows * lay.cols if paged else max(1, len(xs))
    total = max(1, (len(xs) + per - 1) // per)
    seconds = xs[-1].at + xs[-1].seconds - xs[0].at if xs else 0
    about = " · ".join(z for z in (str(st.get("aspect") or "") if ":" in str(st.get("aspect") or "") else "",
                                   i18n.L(f"сцен: {len(xs)}", f"scenes: {len(xs)}"), mmss(seconds)) if z)
    title = proj.get("name") or i18n.L("Без названия", "Untitled")
    out = []
    for p in range(total):
        part = xs[p * per:(p + 1) * per]
        rows = max(1, (len(part) + lay.cols - 1) // lay.cols)
        height = lay.height if paged else TOP + rows * (lay.card + GAP) - GAP + MARGIN
        img = Image.new("RGB", (lay.width, height), PAPER)
        d = ImageDraw.Draw(img)
        _header(img, d, lay, title, about, f"{p + 1} / {total}" if total > 1 else "")
        for k, c in enumerate(part):
            _card(img, d, lay, c, MARGIN + (k % lay.cols) * (lay.cell + GAP), TOP + (k // lay.cols) * (lay.card + GAP))
        out.append(img)
    return out


def build(proj: dict, kind: str) -> bytes:
    buf = io.BytesIO()
    if kind == "pdf":
        first, *rest = pages(proj)
        first.save(buf, "PDF", save_all=True, append_images=rest, resolution=150.0, quality=90)
    else:
        pages(proj, paged=False)[0].save(buf, "PNG")
    return buf.getvalue()


# ---------- the page's button ----------

router = APIRouter()


@router.get("/api/projects/{pid}/sheet.{kind}")
def sheet(pid: str, kind: str):
    if kind not in ("png", "pdf"):
        raise HTTPException(404, i18n.L("Лист бывает PNG или PDF", "The sheet is a PNG or a PDF"))
    try:
        proj = projects.load(pid)
    except projects.NotFound as e:
        raise HTTPException(404, i18n.L("Проект не найден", "Project not found")) from e
    if not (proj.get("plan") or {}).get("scenes"):
        raise HTTPException(400, i18n.L("В ролике ещё нет сцен: сначала распишите сценарий", "The video has no scenes yet: write the script first"))
    name = "".join(c for c in (proj.get("name") or "storyboard") if c.isalnum() or c in " -_.,").strip()[:60] or "storyboard"
    name = f"{name} — {i18n.L('лист', 'sheet')}.{kind}"
    return Response(build(proj, kind), media_type="application/pdf" if kind == "pdf" else "image/png",
                    headers={"Content-Disposition": f"attachment; filename=\"sheet.{kind}\"; filename*=UTF-8''{quote(name)}"})
