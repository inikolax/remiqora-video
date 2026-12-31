"""«Оживить фото»: the user's photo extended to the video's shape instead of cropped. A square or portrait photo in a
16:9 video was cut to a tight close-up (2026-12-10: the face filled the frame where the photo showed her to the waist).
The photo is put whole in the middle of a canvas of the video's frame, FLUX.2 Klein paints the empty sides (or top and
bottom) from it, and the photo itself is laid back over the middle with a soft edge - the person's pixels stay the
user's own. The result is a new file of the project (`start_ext_<hash>.png`) the scene starts from; the photo's own name
stays in `start_photo_src` («Вернуть исходное фото» puts it back, `start_ext` False then: not extended again).
No FLUX.2 Klein: nothing is done, the photo is cropped as before (render.fit_frame).
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Optional

from PIL import Image, ImageFilter

from . import jobs, projects

PREFIX = "start_ext_"   # extended photos in the project folder: start_ext_<hash>.png (frames.users_start: still the user's)
TOLERANCE = 0.08        # the photo's shape this far (relative) from the frame's: cropped as before, nothing to paint
FEATHER = 0.04          # the soft edge of the photo laid back, a share of the frame's width
FILL = "grey"           # the empty borders Klein paints over: "grey" (plain canvas) or "blur" (the photo stretched, blurred)
GREY = (127, 127, 127)
VERSION = 1             # in the file's hash: a new recipe makes new files
PROMPT = ("Extend this photo to fill the whole frame. The flat grey borders are empty canvas: paint the scene there, "
          "continuing the place, the light and the ground naturally into them. Keep the person and the middle of the photo "
          "exactly as they are: the same pose, the same size, the same framing and colours. "
          "No grey borders, no frame, no text, no watermark.")


def needs(iw: int, ih: int, w: int, h: int, tolerance: float = TOLERANCE) -> bool:
    """The photo's shape (iw x ih) differs from the frame's (w x h) by more than `tolerance`: worth extending."""
    if min(iw, ih, w, h) <= 0:
        return False
    return abs((iw / ih) / (w / h) - 1) > tolerance


def fit_box(iw: int, ih: int, w: int, h: int) -> tuple[int, int, int, int]:
    """(x, y, width, height) of an iw x ih photo scaled to fit inside a w x h frame, centred."""
    k = min(w / iw, h / ih)
    pw, ph = min(w, max(1, round(iw * k))), min(h, max(1, round(ih * k)))
    return (w - pw) // 2, (h - ph) // 2, pw, ph


def pad(photo: Image.Image, w: int, h: int, fill: str = FILL) -> tuple[Image.Image, Image.Image, tuple[int, int, int, int]]:
    """The photo on a canvas of the frame (w x h): -> (the canvas, the photo as scaled into it, its box)."""
    photo = photo.convert("RGB")
    x, y, pw, ph = fit_box(photo.width, photo.height, w, h)
    inner = photo if (pw, ph) == photo.size else photo.resize((pw, ph), Image.LANCZOS)
    if fill == "blur":   # the photo scaled to cover the frame, blurred: the borders keep its colours
        k = max(w / photo.width, h / photo.height)
        cw, ch = max(w, round(photo.width * k)), max(h, round(photo.height * k))
        cover = photo.resize((cw, ch), Image.BILINEAR).crop(((cw - w) // 2, (ch - h) // 2, (cw - w) // 2 + w, (ch - h) // 2 + h))
        canvas = cover.filter(ImageFilter.GaussianBlur(max(8, w // 40)))
    else:
        canvas = Image.new("RGB", (w, h), GREY)
    canvas.paste(inner, (x, y))
    return canvas, inner, (x, y, pw, ph)


def feather_mask(w: int, h: int, box: tuple[int, int, int, int], feather: int) -> Image.Image:
    """The mask the photo is laid back with: 255 over the box, ramping down to 0 at the box's edges that face a painted
    border (an edge on the frame's own edge stays hard), over `feather` pixels inside the box. Outside the box: 0."""
    x, y, pw, ph = box
    left, top, right, bottom = x > 0, y > 0, x + pw < w, y + ph < h
    inner = Image.new("L", (pw, ph), 255)
    f = max(0, min(feather, pw // 2 if (left and right) else pw, ph // 2 if (top and bottom) else ph))
    if f:
        px = inner.load()
        for i in range(f):
            v = round(255 * (i + 1) / (f + 1))
            for side, on in (("l", left), ("r", right), ("t", top), ("b", bottom)):
                if not on:
                    continue
                if side in "lr":
                    cx = i if side == "l" else pw - 1 - i
                    for yy in range(ph):
                        px[cx, yy] = min(px[cx, yy], v)
                else:
                    cy = i if side == "t" else ph - 1 - i
                    for xx in range(pw):
                        px[xx, cy] = min(px[xx, cy], v)
    mask = Image.new("L", (w, h), 0)
    mask.paste(inner, (x, y))
    return mask


def paste_back(painted: Image.Image, inner: Image.Image, box: tuple[int, int, int, int], feather: int) -> Image.Image:
    """Klein's picture with the photo (`inner`, as scaled into `box`) laid back over the middle with a soft edge."""
    w, h = painted.size
    painted = painted.convert("RGB")
    photo = Image.new("RGB", (w, h))
    photo.paste(inner.convert("RGB"), box[:2])
    return Image.composite(photo, painted, feather_mask(w, h, box, feather))


def name_of(src: Path, w: int, h: int) -> str:
    """start_ext_<hash>.png: the photo's bytes, the frame and the recipe - the same photo for the same frame is reused."""
    d = hashlib.sha1(src.read_bytes())
    d.update(f"{w}x{h}:{VERSION}:{FILL}".encode())
    return f"{PREFIX}{d.hexdigest()[:12]}.png"


def candidate(proj: dict, s: dict) -> bool:
    """The scene starts from «Оживить фото»'s photo (the project's photo, the user's start: frames.users_start), and
    was not extended or given back its photo («Вернуть исходное фото»: `start_ext` False)."""
    from . import frames
    photo = (proj.get("settings") or {}).get("photo")
    return (bool(photo) and s.get("start_photo") == photo and s.get("start_ext") is not False
            and frames.users_start(proj.get("plan") or {}, s))


async def extend(job: jobs.Job, pid: str, index: int = 0) -> Optional[str]:
    """Scene `index`'s start photo extended to the frame of the model that shoots it, when the shapes differ by more
    than TOLERANCE and FLUX.2 Klein is there. -> the new file's name (put on the scene), or None (nothing done)."""
    from . import picture, render
    proj = projects.load(pid)
    plan = proj.get("plan") or {}
    scenes = plan.get("scenes") or []
    if not 0 <= index < len(scenes) or not candidate(proj, scenes[index]) or picture.edit_problem():
        return None
    s = scenes[index]
    folder = projects.folder(pid)
    src = folder / s["start_photo"]
    if not src.exists():
        return None
    w, h = render.picture_size(proj["settings"], render.scene_card(plan, proj["settings"], s))
    with Image.open(src) as im:
        im.load()
        photo = im.convert("RGB")
    if not needs(photo.width, photo.height, w, h):
        return None
    name = name_of(src, w, h)
    dest = folder / name
    if not dest.exists():
        canvas, inner, box = pad(photo, w, h)
        padded = folder / f"_pad_{name}"
        painted = folder / f"_klein_{name}"
        canvas.save(padded)
        try:
            job.progress["stage"] = "extend"
            seed = int(plan.get("seed") or 1) * 100 + 77
            await picture.edit(job, PROMPT, [padded], seed, w, h, painted)
            with Image.open(painted) as out:
                out.load()
                got = out.convert("RGB")
            if got.size != (w, h):
                got = got.resize((w, h), Image.LANCZOS)
            paste_back(got, inner, box, round(FEATHER * w)).save(dest)
        finally:
            padded.unlink(missing_ok=True)
            painted.unlink(missing_ok=True)
    cur = projects.load(pid)   # the project as it is by now
    s2 = (cur.get("plan") or {}).get("scenes") or []
    if not 0 <= index < len(s2) or not candidate(cur, s2[index]):
        dest.unlink(missing_ok=True)
        return None
    s2[index].update(start_photo=name, start_photo_src=s["start_photo"], start_ext=True)
    projects.save(cur)
    return name


def restore(s: dict) -> Optional[str]:
    """«Вернуть исходное фото»: the scene starts from the user's photo again (cropped when shot), not extended again.
    -> the extended file's name (for the caller to drop), or None when the scene has no extended photo."""
    src = s.get("start_photo_src")
    if not src or not (s.get("start_photo") or "").startswith(PREFIX):
        return None
    old = s["start_photo"]
    s.update(start_photo=src, start_ext=False)
    s.pop("start_photo_src")
    return old
