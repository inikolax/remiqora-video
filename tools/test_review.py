"""«Просмотр» (app/review.py): the marks and notes in review.json (reading writes nothing, project.json untouched by a
mark), «убрать» through the montage's `off` list (undone with the clips' trims back, no file deleted, the last scene
kept), and what a reshoot of the marked scenes takes - render.preview's own walk on a copy: the marked, the ones going
on from them, the ones not shot anyway. A temp projects folder, stand-in shots (files with the preview's own keys);
no GPU, no LLM.

    .venv\\Scripts\\python.exe tools\\test_review.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, edit, projects, render, review, timings  # noqa: E402
from app.planner import check  # noqa: E402
from fastapi import HTTPException  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


def refused(code: int, fn, what: str) -> None:
    try:
        fn()
        ok(False, what)
    except HTTPException as e:
        ok(e.status_code == code, what)


def make() -> str:
    """Four scenes: 2 goes on from 1, 3 and 4 are their own; all shot but the 4th."""
    proj = projects.create({"idea": "x", "seconds": 20, "mode": "one", "aspect": "16:9", "video_model": "h3", "quality": "draft"})
    scenes = [{"index": i, "id": f"s{i}", "kind": "continue" if i == 1 else "new", "seed": 10 + i, "seconds": 5,
               "prompt": "", "beats_en": [f"She walks, part {i}."], "ru": "Идёт.", "framing": "medium", "camera": "static",
               "who": [1], "chain": 1 if i < 2 else i} for i in range(4)]
    proj["plan"] = check.plan({"mode": "one", "seconds": 20, "idea": "x", "scenes": scenes,
                               "cast": [{"name": "Марина", "kind": "person", "en": "a woman"}]})
    projects.save(proj)
    for _ in range(4):   # a continuation's key is known once the shot before it exists
        shoot(proj["id"], skip={3})
    return proj["id"]


SHOT: Path   # one tiny real clip every stand-in shot is a copy of (the montage counts a shot's frames)


def shoot(pid: str, skip: set = frozenset()) -> None:
    pre = render.preview(projects.load(pid))
    d = projects.folder(pid) / "scenes"
    d.mkdir(exist_ok=True)
    for i, k in enumerate(pre["keys"]):
        if k and i not in skip:
            shutil.copy(SHOT, d / f"{k}.mp4")
            (d / f"{k}.png").write_bytes(b"png")


def raw(pid: str) -> str:
    return (projects.folder(pid) / "project.json").read_text(encoding="utf-8")


def files(pid: str) -> list[str]:
    return sorted(str(p.relative_to(projects.folder(pid))) for p in projects.folder(pid).rglob("*.mp4"))


def marks(pid: str) -> None:
    print("the marks and the notes")
    before = raw(pid)
    ok(review.get_review(pid) == {"version": 1, "scenes": {}, "notes": []}, "no review yet: an empty one")
    ok(not (projects.folder(pid) / "review.json").exists(), "... and reading it wrote nothing")
    d = review.put_mark(pid, review.Mark(scene="s0", mark="keep", seed=10, key="abc"))
    ok(d["scenes"]["s0"] == {"mark": "keep", "seed": 10, "key": "abc"}, "a mark with its take and shot")
    d = review.put_mark(pid, review.Mark(scene="s0", mark=None))
    ok(d["scenes"] == {}, "a mark taken off")
    d = review.add_note(pid, review.Note(scene="s2", seed=12, t=3.14159, text="  рука\n у лица  "))
    n = d["notes"][0]
    ok(n["text"] == "рука у лица" and n["t"] == 3.14 and n["seed"] == 12, "a note at a second, its spaces tidied")
    refused(400, lambda: review.add_note(pid, review.Note(scene="s2", text="   ")), "an empty note: refused")
    refused(404, lambda: review.put_mark(pid, review.Mark(scene="nope", mark="keep")), "no such scene: refused")
    refused(404, lambda: review.get_review("20000101-000000-none"), "no such video: refused")
    refused(404, lambda: review.get_review("../../etc"), "a path for an id: refused")
    ok(review.delete_note(pid, n["id"])["notes"] == [], "a note removed")
    ok(raw(pid) == before, "project.json is as it was")
    (projects.folder(pid) / "review.json").write_text("{broken", encoding="utf-8")
    review.put_mark(pid, review.Mark(scene="s0", mark="redo", seed=10))
    ok((projects.folder(pid) / "review.json.bad").read_text(encoding="utf-8") == "{broken", "an unreadable review is kept aside, not written over")


def drops(pid: str) -> None:
    print("«убрать» and «вернуть»")
    had = files(pid)
    r = review.put_drop(pid, review.Drop(scene="s2", drop=True))
    ok(r["edit"]["off"] == ["s2"], "the scene is in the montage's off list")
    proj = projects.load(pid)
    pre = render.preview(proj)
    ed = edit.resolve(proj, pre["keys"], [x == "cached" for x in pre["scenes"]], pre["takes"])
    ok([c["scene"] for c in ed["clips"]] == ["s0", "s1", "s3"], "the montage is built without it, the rest as they stand")
    r = review.put_drop(pid, review.Drop(scene="s2", drop=False))
    ok(r["edit"] is None and "edit" not in projects.load(pid), "brought back with nothing else in the montage: no montage saved, as before")
    ok(files(pid) == had, "no file deleted")

    proj = projects.load(pid)
    proj["edit"] = edit.stored({"clips": [{"id": "c0", "scene": "s0", "in": 1.0, "out": 3.0, "tr": "cut"}], "off": []})
    projects.save(proj)
    review.put_drop(pid, review.Drop(scene="s0", drop=True))
    r = review.put_drop(pid, review.Drop(scene="s0", drop=False))
    ok(r["edit"]["clips"][0]["in"] == 1.0 and r["edit"]["clips"][0]["out"] == 3.0, "a trimmed scene comes back with its trim")
    for sid in ("s0", "s1", "s2"):
        review.put_drop(pid, review.Drop(scene=sid, drop=True))
    refused(409, lambda: review.put_drop(pid, review.Drop(scene="s3", drop=True)), "the last scene stays")
    proj = projects.load(pid)
    proj.pop("edit")
    projects.save(proj)


def costs(pid: str) -> None:
    print("what a reshoot takes")
    before, had = raw(pid), files(pid)
    none = review.cost(projects.load(pid), [])
    ok(none["marked"] == [] and none["follow"] == [] and none["other"] == [3], f"nothing marked: only the scene never shot ({none})")
    c = review.cost(projects.load(pid), ["s2"])
    ok(c["marked"] == [2] and c["follow"] == [] and c["other"] == [3], f"one marked: it, and the unshot one apart ({c})")
    ok(c["seconds"] > none["seconds"], "... and more minutes than without it")
    c = review.cost(projects.load(pid), ["s0"])
    ok(c["marked"] == [0] and c["follow"] == [1], f"a scene another goes on from: that one is shot with it ({c})")
    c = review.cost(projects.load(pid), ["s3"])
    ok(c["marked"] == [3] and c["other"] == [], f"a marked scene never shot: shot as it is ({c})")
    ok(raw(pid) == before and files(pid) == had, "asking the price changes nothing")

    # what «Переснять» really does (main.scene_retake, then «Снять ролик») matches the price's scenes
    import app.main as main
    main.scene_retake(pid, 0)
    pre = render.preview(projects.load(pid))
    ok([i for i, x in enumerate(pre["scenes"]) if x == "shoot"] == [0, 1, 3], "after the retake «Снять ролик» shoots what was priced")


def run() -> None:
    global SHOT
    with tempfile.TemporaryDirectory() as tmp:
        SHOT = Path(tmp) / "shot.mp4"
        subprocess.run([config.FFMPEG, "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=64x36:r=24:d=1", "-pix_fmt", "yuv420p", str(SHOT)],
                       check=True, timeout=60)
        projects.ROOT, timings.FILE = Path(tmp), Path(tmp) / "timings.json"
        pid = make()
        pre = render.preview(projects.load(pid))
        ok(pre["scenes"] == ["cached", "cached", "cached", "shoot"], f"the sample: three shot, one not ({pre['scenes']})")
        marks(pid)
        drops(pid)
        costs(pid)
        json.loads(raw(pid))


if __name__ == "__main__":
    run()
    print("FAILED" if failed else "all ok")
    sys.exit(1 if failed else 0)
