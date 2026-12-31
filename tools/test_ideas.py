"""The home page's idea catalogue (app/ideas.py) without a GPU: the catalogue's rules, the media lookup order
(the studio's own over the shipped one, in a temporary folder), and the endpoints' functions.

    .venv\\Scripts\\python.exe tools\\test_ideas.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi import HTTPException  # noqa: E402
from PIL import Image  # noqa: E402

from app import ideas, looks  # noqa: E402
import app.main as main  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


def catalogue() -> None:
    print("catalogue")
    ids = [x["id"] for x in ideas.IDEAS]
    ok(len(ids) == 19 and len(set(ids)) == 19, "19 unique ids")
    for x in ideas.IDEAS:
        i = x["id"]
        ok(ideas.SLUG.match(i) is not None, f"{i}: slug-safe")
        ok(x["kind"] in ideas.KINDS and x["needs"] in ideas.NEEDS and x["aspect"] in ideas.ASPECTS, f"{i}: kind, needs, aspect valid")
        ok(x["look"] is None or (x["look"] in looks.LOOKS and x["look"] not in looks.HIDDEN), f"{i}: look exists and is offered")
        ok(isinstance(x["seconds"], int) and x["seconds"] > 0, f"{i}: seconds")
        ok(all(str(x[k]).strip() for k in ("name_ru", "name_en", "text_ru", "text_en")), f"{i}: RU and EN texts")
    ok(all((x["look"] is None) == (x["aspect"] is None) == (x["needs"] == "photo") for x in ideas.IDEAS if x["kind"] == "photo"),
       "photo ideas: no look, no aspect, need a photo")


def lookup() -> None:
    print("media lookup")
    own, ship = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
    ideas.OWN, ideas.TILES = own, ship
    ideas._ratio_cache.clear()
    iid = "roof-evening"
    ok(ideas.poster_path(iid) is None and ideas.video_path(iid) is None, "nothing anywhere: None")
    ideas.TILES = ship / "missing_folder"
    ok(ideas.poster_path(iid) is None, "no shipped folder at all: None")
    ideas.TILES = ship
    (ship / f"{iid}.jpg").write_bytes(b"x")
    (ship / f"{iid}.mp4").write_bytes(b"x")
    ok(ideas.poster_path(iid) == ship / f"{iid}.jpg" and ideas.video_path(iid) == ship / f"{iid}.mp4", "shipped is found")
    (ship / f"{iid}.webp").write_bytes(b"x")
    ok(ideas.poster_path(iid).suffix == ".webp", "webp before jpg in a folder")
    (own / f"{iid}.jpg").write_bytes(b"x")
    (own / f"{iid}.mp4").write_bytes(b"x")
    ok(ideas.poster_path(iid) == own / f"{iid}.jpg" and ideas.video_path(iid) == own / f"{iid}.mp4", "the data folder wins over the shipped")
    ok(ideas.poster_path("../x") is None and ideas.video_path("nope") is None, "an unknown id builds no path")


def api() -> None:
    print("endpoints")
    own, ship = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
    ideas.OWN, ideas.TILES = own, ship
    ideas._ratio_cache.clear()
    r = main.get_ideas()["ideas"]
    ok(len(r) == 19, "list returns 19")
    ok(all(x["poster"] is None and x["video"] is None for x in r), "no media: poster and video are null")
    by = {x["id"]: x for x in r}
    ok(by["roof-evening"]["ratio"] == 1.7778 and by["forest-breath"]["ratio"] == 0.5625 and by["first-pancake"]["ratio"] == 1.0
       and by["over-shoulder"]["ratio"] == 0.8, "ratio from aspect (16:9, 9:16, 1:1, as-photo)")
    for fn, iid in ((main.idea_poster, "roof-evening"), (main.idea_video, "roof-evening"), (main.idea_poster, "nope"), (main.idea_video, "../x")):
        try:
            fn(iid)
            ok(False, f"{fn.__name__}({iid}): 404")
        except HTTPException as e:
            ok(e.status_code == 404, f"{fn.__name__}({iid}): 404")
    Image.new("RGB", (200, 100), "red").save(own / "roof-evening.webp")
    (own / "roof-evening.mp4").write_bytes(b"\0\0\0")
    r = {x["id"]: x for x in main.get_ideas()["ideas"]}["roof-evening"]
    ok(r["ratio"] == 2.0, "ratio from the poster's real size")
    ok(r["poster"].startswith("/api/ideas/roof-evening/poster?v=") and r["video"].startswith("/api/ideas/roof-evening/video?v="),
       "poster and video URLs with a cache-buster")
    p, v = main.idea_poster("roof-evening"), main.idea_video("roof-evening")
    ok(Path(p.path) == own / "roof-evening.webp" and p.media_type == "image/webp", "poster served as webp")
    ok(Path(v.path) == own / "roof-evening.mp4" and v.media_type == "video/mp4", "video served as mp4")
    Image.new("RGB", (100, 200), "red").save(own / "roof-evening.webp")   # replaced: the cache is by path + mtime
    import os, time
    os.utime(own / "roof-evening.webp", (time.time() + 5, time.time() + 5))
    ok({x["id"]: x for x in main.get_ideas()["ideas"]}["roof-evening"]["ratio"] == 0.5, "the ratio cache follows the file's mtime")


if __name__ == "__main__":
    catalogue()
    lookup()
    api()
    print("FAILED: %d" % failed if failed else "all passed")
    sys.exit(1 if failed else 0)
