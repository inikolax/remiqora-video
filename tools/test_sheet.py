"""The storyboard sheet (app/sheet.py) on a temp project: PNG and PDF, several pages, Cyrillic words cut cleanly,
a frame from the start photo, from a shot's first frame, none; refusals.

    .venv/Scripts/python.exe tools/test_sheet.py
"""
from __future__ import annotations

import io
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config, projects  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="rv_sheet_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()

from fastapi import HTTPException  # noqa: E402
from PIL import Image  # noqa: E402

from app import sheet  # noqa: E402

failed = 0


def check(cond, what):
    global failed
    print(f"  {'ok ' if cond else 'FAIL'} {what}")
    failed += not cond


def refused(pid, kind):
    try:
        sheet.sheet(pid, kind)
    except HTTPException as e:
        return e.status_code
    return 200


def make(n, aspect="16:9"):
    p = projects.create({"aspect": aspect, "quality": "draft"})
    f = projects.folder(p["id"])
    Image.new("RGB", (320, 180), (200, 30, 30)).save(f / "start.png")
    (f / "broken.png").write_bytes(b"not a picture")
    (f / "scenes").mkdir()
    subprocess.run([config.FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=lime:s=320x180:d=0.5", "-pix_fmt", "yuv420p",
                    str(f / "scenes" / "k.mp4")], check=True)
    scenes = [{"id": f"s{i}", "index": i, "kind": "new", "seconds": 5, "beats_ru": ["Ёж идёт по причалу. " * 40], "camera": "push_in",
               "framing": "wide"} for i in range(n)]
    scenes[0]["start_photo"] = "start.png"
    if n > 3:
        scenes[2].update(kind="continue", beats_ru=["Ъ" * 300])
        scenes[3]["start_photo"] = "broken.png"
    p["plan"] = {"scenes": scenes}
    p["renders"] = {"draft": {"finished": 1, "shots": [{"id": "s1", "file": "scenes/k.mp4"}]}}
    p["name"] = "Очень длинное название ролика " * 8
    projects.save(p)
    return p


print("cards")
p = make(14)
xs = sheet.cards(p)
check(len(xs) == 14 and xs[0].at == 0 and xs[1].at == 5 and xs[13].at == 65, "numbers and times")
px = lambda im: im.getpixel((im.width // 2, im.height // 2))  # noqa: E731
check(px(xs[0].image)[0] > 150 and px(xs[1].image)[1] > 150, "a frame from the photo, one from the shot")
check(xs[2].image is None and xs[2].note and xs[3].image is None, "a continuation and a broken picture are blanks")
check(xs[0].camera and "·" in xs[0].camera, "camera in words")

print("text")
f = sheet.font(19)
check(f.getbbox("Ёжик") != f.getbbox("\uffff\uffff\uffff\uffff"), "the face has Cyrillic")
for words in ("Ёж идёт по причалу " * 30, "Ъ" * 400, "коротко"):
    out = sheet.wrap(words, f, 300, 3)
    check(len(out) <= 3 and all(f.getlength(x) <= 300 for x in out) and out[-1].endswith("…") == (len(words) > 100), f"wrapped and cut: {words[:12]!r}")

print("pages")
for aspect in ("16:9", "9:16", "1:1"):
    p = make(14, aspect)
    lay_pages = sheet.pages(p)
    check(len(lay_pages) >= 2 and len({x.size for x in lay_pages}) == 1, f"{aspect}: {len(lay_pages)} pages of {lay_pages[0].size}")
    im = Image.open(io.BytesIO(sheet.build(p, "png")))
    check(im.format == "PNG" and im.width == lay_pages[0].width, f"{aspect}: one PNG {im.size}")
pdf = sheet.build(make(14), "pdf")
check(pdf[:5] == b"%PDF-" and pdf.count(b"/Type /Page\n") >= 2 or pdf.count(b"/Type /Page") >= 3, "a PDF of several pages")

print("endpoint")
p = make(2)
before = sorted(str(x) for x in projects.folder(p["id"]).rglob("*"))
r = sheet.sheet(p["id"], "pdf")
check(r.media_type == "application/pdf" and "filename*=UTF-8''" in r.headers["content-disposition"], "a download with its name")
check(before == sorted(str(x) for x in projects.folder(p["id"]).rglob("*")), "nothing written into the project")
empty = projects.create({})
check(refused(empty["id"], "png") == 400 and refused("nope-nope-nope", "png") == 404 and refused("../x", "png") == 404 and refused(p["id"], "gif") == 404, "refusals")

print(f"{failed} failed" if failed else "all ok")
sys.exit(1 if failed else 0)
