"""«Оживить фото»: the user's photo of another shape than the video extended to it (app/photo_extend.py) instead of
cropped to a close-up (2026-12-10). No GPU: FLUX.2 Klein is a stand-in. The canvas has the video's shape, the photo
sits whole in its middle, the middle of the result is the photo's own pixels, the painted borders are Klein's; the
scene starts from the new file, which still counts as the user's start (frames.users_start), is made once, and
«Вернуть исходное фото» gives the photo back for good. No Klein, a photo of the video's shape, another kind of video:
nothing is done.

    .venv\\Scripts\\python.exe tools\\test_photo_extend.py
"""
from __future__ import annotations

import asyncio
import random
import shutil
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402
from app import autopilot as ap, frames, jobs, photo_extend as pe, picture, projects, render  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


class Patch:
    def __init__(self):
        self.saved = []

    def __call__(self, obj, name, value):
        self.saved.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    def undo(self):
        for obj, name, value in reversed(self.saved):
            setattr(obj, name, value)
        self.saved.clear()


def noise(w: int, h: int, seed: int = 1) -> Image.Image:
    rnd = random.Random(seed)
    return Image.frombytes("RGB", (w, h), bytes(rnd.randrange(256) for _ in range(w * h * 3)))


def same(a: Image.Image, b: Image.Image) -> bool:
    return a.size == b.size and a.convert("RGB").tobytes() == b.convert("RGB").tobytes()


def shapes() -> None:
    print("when a photo is extended, and where it sits")
    ok(pe.needs(1000, 1000, 1280, 720) and pe.needs(768, 1024, 1280, 720) and pe.needs(2520, 1080, 1280, 720),
       "square, 3:4 and 21:9 photos in a 16:9 video: extended")
    ok(not pe.needs(1920, 1080, 1280, 720) and not pe.needs(1700, 1000, 1280, 720),
       "16:9 and a photo 4% off it: cropped as before")
    ok(pe.needs(1000, 1000, 720, 1280) and not pe.needs(1080, 1920, 720, 1280), "a portrait video: a square photo extended, 9:16 not")
    ok(pe.fit_box(1000, 1000, 1280, 720) == (280, 0, 720, 720), "a square photo in 16:9: whole, centred, full height")
    ok(pe.fit_box(2520, 1080, 1280, 720) == (0, 85, 1280, 549), "a wide photo: whole, centred, full width")


def pad_paste() -> None:
    print("the canvas, the painted borders and the photo laid back")
    for (iw, ih), (w, h), fill in (((900, 900), (1280, 720), "grey"), ((600, 800), (1280, 720), "blur"),
                                   ((2100, 900), (1280, 720), "grey"), ((1000, 1000), (720, 1280), "grey")):
        photo = noise(iw, ih, iw + ih)
        canvas, inner, box = pe.pad(photo, w, h, fill)
        x, y, pw, ph = box
        ok(canvas.size == (w, h) and abs(canvas.width / canvas.height - w / h) < 1e-9, f"{iw}x{ih} -> {w}x{h} ({fill}): the canvas is the frame")
        ok(same(canvas.crop((x, y, x + pw, y + ph)), inner) and abs(pw / ph - iw / ih) < 0.01, "... the whole photo in its middle, its shape kept")
        if fill == "grey":
            ok(canvas.getpixel((0, 0)) == pe.GREY and canvas.getpixel((w - 1, h - 1)) == pe.GREY, "... the borders plain grey")
        painted = noise(w, h, 7)   # Klein's stand-in: something else everywhere
        f = round(pe.FEATHER * w)
        out = pe.paste_back(painted, inner, box, f)
        ok(out.size == (w, h), "... the result is the frame")
        left, top = (f if x > 0 else 0), (f if y > 0 else 0)
        right, bottom = (f if x + pw < w else 0), (f if y + ph < h else 0)
        core = (x + left, y + top, x + pw - right, y + ph - bottom)
        ok(same(out.crop(core), inner.crop((left, top, pw - right, ph - bottom))),
           f"... the middle (box less a {f}px soft edge) is the photo's own pixels")
        if x > 0:
            ok(same(out.crop((0, 0, x, h)), painted.crop((0, 0, x, h))) and same(out.crop((x + pw, 0, w, h)), painted.crop((x + pw, 0, w, h))),
               "... the side borders are Klein's")
            row = h // 2
            mid = out.getpixel((x + f // 2, row))
            a, b = inner.getpixel((f // 2, row - y)), painted.getpixel((x + f // 2, row))
            ok(mid not in (a, b) or a == b, "... the soft edge blends the two")
        if y > 0:
            ok(same(out.crop((0, 0, w, y)), painted.crop((0, 0, w, y))) and same(out.crop((0, y + ph, w, h)), painted.crop((0, y + ph, w, h))),
               "... the top and bottom borders are Klein's")
    m = pe.feather_mask(1280, 720, (280, 0, 720, 720), 40)
    ok(m.getpixel((280, 360)) < 20 and m.getpixel((280 + 39, 360)) > 230 and m.getpixel((640, 0)) == 255 and m.getpixel((640, 719)) == 255
       and m.getpixel((100, 360)) == 0, "the mask ramps only on the edges facing a border (top and bottom stay hard)")


def flow() -> None:
    print("the project: the scene starts from the extended photo, once; «Вернуть исходное фото»")
    pt = Patch()
    calls = []

    async def fake_edit(job, prompt, refs, seed, w, h, dest, loras=(), pick=None):
        calls.append({"prompt": prompt, "refs": [Path(r) for r in refs], "size": (w, h)})
        with Image.open(refs[0]) as ref:
            ok(ref.size == (w, h), f"Klein gets the padded photo at the frame's size ({w}x{h})")
        noise(w, h, 3).save(dest)

    pt(picture, "edit", fake_edit)
    pt(picture, "edit_problem", lambda: None)
    proj = projects.create({"idea": "x", "seconds": 10, "mode": "one", "aspect": "16:9", "video_model": "h3", "quality": "draft"})
    pid = proj["id"]
    folder = projects.folder(pid)
    try:
        photo = noise(600, 600, 11)
        photo.save(folder / "hero.png")
        proj["settings"]["photo"] = "hero.png"
        proj["plan"] = {"mode": "one", "seed": 5, "cast": [{"kind": "person", "en": "a woman", "from_photo": True}],
                        "scenes": [{"index": 0, "id": "s1", "kind": "new", "start_photo": "hero.png", "start_en": "A woman by a window."},
                                   {"index": 1, "id": "s2", "kind": "continue"}]}
        projects.save(proj)
        w, h = render.picture_size(proj["settings"], render.scene_card(proj["plan"], proj["settings"], proj["plan"]["scenes"][0]))
        job = jobs.Job(id="tpe", params={"project": pid}, kind="autopilot", status="running", steps=0)
        name = asyncio.run(pe.extend(job, pid, 0))
        cur = projects.load(pid)
        s = cur["plan"]["scenes"][0]
        ok(name and name.startswith(pe.PREFIX) and s["start_photo"] == name and s["start_photo_src"] == "hero.png" and s["start_ext"] is True,
           f"scene 1 starts from {name}, the photo's name kept")
        ok(s.get("start_en") == "A woman by a window.", "... what the writer saw stays (the scene prompt is not touched)")
        with Image.open(folder / name) as out:
            out.load()
            ok(out.size == (w, h), f"... the file is the video's frame {w}x{h}")
            _, inner, box = pe.pad(photo, w, h)
            x, y, pw, ph = box
            f = round(pe.FEATHER * w)
            ok(same(out.crop((x + f, y, x + pw - f, y + ph)), inner.crop((f, 0, pw - f, ph))), "... its middle is the user's photo")
        ok(calls and "Extend this photo" in calls[0]["prompt"] and len(calls[0]["refs"]) == 1, "one Klein call, the padded photo its only reference")
        ok(not list(folder.glob("_pad_*")) and not list(folder.glob("_klein_*")), "... the scratch files are gone")
        ok(frames.users_start(cur["plan"], s) and not frames.auto_draw(cur["plan"], s), "the extended photo is still the user's: «Кадры» don't draw over it")
        ok("hero.png" in projects.used_files(cur) and name in projects.used_files(cur), "both files are the project's")
        n = len(calls)
        ok(asyncio.run(pe.extend(job, pid, 0)) is None and len(calls) == n, "a second run (the trial, then the shooting): nothing again")

        main.scene_start_original(pid, 0)
        cur = projects.load(pid)
        s = cur["plan"]["scenes"][0]
        ok(s["start_photo"] == "hero.png" and "start_photo_src" not in s and s["start_ext"] is False and not (folder / name).exists(),
           "«Вернуть исходное фото»: the photo back, the extended file gone")
        ok(asyncio.run(pe.extend(job, pid, 0)) is None and len(calls) == n, "... and not extended again")
        try:
            main.scene_start_original(pid, 0)
            ok(False, "nothing to give back: refused")
        except main.HTTPException:
            ok(True, "nothing to give back: refused")

        # another photo for the scene by hand: the «not again» goes with the old one
        cur = projects.load(pid)
        cur["plan"]["scenes"][0]["start_ext"] = False
        main._set_start(cur, cur["plan"]["scenes"][0], "hero.png")
        s = projects.load(pid)["plan"]["scenes"][0]
        ok("start_ext" not in s and "start_photo_src" not in s, "a photo set by hand clears the extension's marks")

        # no Klein: cropped as before
        pt(picture, "edit_problem", lambda: "FLUX.2 Klein: missing files")
        ok(asyncio.run(pe.extend(job, pid, 0)) is None and len(calls) == n, "no FLUX.2 Klein: nothing done (cropped as before)")
        pt(picture, "edit_problem", lambda: None)

        # a photo of the video's shape: nothing to paint
        noise(w, h, 2).resize((w * 2, h * 2)).save(folder / "hero.png")
        ok(asyncio.run(pe.extend(job, pid, 0)) is None and len(calls) == n, "a photo of the video's shape: nothing to paint")

        # the autopilot: only «Оживить фото», a failure noted and never a blocker
        photo.save(folder / "hero.png")
        asyncio.run(ap._extend_photo(job, ap.Autopilot(idea="x", what="story", video_model="h3"), pid))
        ok(len(calls) == n and projects.load(pid)["plan"]["scenes"][0]["start_photo"] == "hero.png", "another kind of video: not extended")

        async def broken(*a, **k):
            raise picture.EngineError("worker down")
        pt(picture, "edit", broken)
        asyncio.run(ap._extend_photo(job, ap.Autopilot(idea="x", what="story_start", photo="p.jpg", video_model="h3"), pid))
        cur = projects.load(pid)
        ok(cur["plan"]["scenes"][0]["start_photo"] == "hero.png" and "worker down" in (cur.get("autopilot") or {}).get("notes", {}).get("extend_error", ""),
           "Klein fails: noted, the photo cropped as before, the shooting goes on")
        pt(picture, "edit", fake_edit)
        asyncio.run(ap._extend_photo(job, ap.Autopilot(idea="x", what="story_start", photo="p.jpg", video_model="h3"), pid))
        ok(projects.load(pid)["plan"]["scenes"][0]["start_photo"].startswith(pe.PREFIX), "«Оживить фото»: extended before scene 1 is shot")
    finally:
        pt.undo()
        projects.remove(pid)
        if folder.exists():
            shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    shapes()
    pad_paste()
    flow()
    print(f"\n{'FAILED: ' + str(failed) if failed else 'all ok'}")
    sys.exit(1 if failed else 0)
