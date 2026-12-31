"""The library's shelf (app/shelf.py, shelf_api.py): favourites, categories, tags, playlists, the trash, without a GPU.
Everything lies in a temp folder: the studio's data/ and projects/ are never touched, and «for good» removes with
shutil instead of the Windows Recycle Bin.

    .venv\\Scripts\\python.exe tools\\test_shelf.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from app import config, jobs, library, models_page, projects, shelf  # noqa: E402
from test_looks import AsgiClient  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


tmp = Path(tempfile.mkdtemp(prefix="test_shelf_"))
config.DATA_DIR = tmp / "data"
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()
refuse: set[str] = set()


def fake_recycle(p: Path) -> None:
    assert tmp in p.parents, p
    if p.name in refuse:
        raise OSError("a file is held open")
    shutil.rmtree(p)


models_page.to_recycle_bin = fake_recycle
if os.name != "nt":   # projects.remove calls shutil.rmtree there
    raise SystemExit("run on Windows")


def put_project(pid: str, name: str, updated: float, extra: dict | None = None) -> Path:
    d = projects.ROOT / pid
    d.mkdir()
    (d / "project.json").write_text(json.dumps({"id": pid, "name": name, "updated": updated, "settings": {}, "plan": None,
                                                 **(extra or {})}), encoding="utf-8")
    return d


def raw() -> dict:
    return json.loads(shelf.path().read_text(encoding="utf-8"))


c = AsgiClient(main.app)


def call(method: str, url: str, body=None):
    r = c.request(method, url, json_body=body) if body is not None else c.request(method, url)
    return r.status_code, r.json()


A, B, C, G = "video-aaaaaa", "video-bbbbbb", "video-cccccc", "graph-gggggg"
put_project(A, "Первый", 300, {"renders": {"draft": {"finished": 10, "video": "video_old.mp4"},
                                           "final": {"finished": 20, "video": "video_new.mp4", "video_up": "video_new_4k.mp4"}}})
for n in ("video_old.mp4", "video_new.mp4", "video_new_4k.mp4"):
    (projects.ROOT / A / n).write_bytes(b"x")
put_project(B, "Второй", 200, {"renders": {"draft": {"finished": 5, "video": "gone.mp4"}}})
put_project(C, "Третий", 100)
g = put_project(G, "Холст", 50, {"type": "graph"})
(g / "out").mkdir()
for i, n in enumerate(("join_1.mp4", "abcdef.mp4", "facefix_2.mp4", "phone_abcdef.mp4", "x.part-1.mp4")):
    (g / "out" / n).write_bytes(b"x")
    os.utime(g / "out" / n, (1000 + i, 1000 + i))
before = (projects.ROOT / A / "project.json").read_bytes()

print("the list")
s, r = call("GET", "/api/projects")
by = {p["id"]: p for p in r["projects"]}
ok(s == 200 and len(by) == 4 and by[A]["fav"] is False and by[A]["tags"] == [] and by[A]["cat"] == "", "cards carry fav, tags, cat")
ok(by[A]["video_url"] == f"/api/projects/{A}/files/video_new_4k.mp4", "a storyboard: the newest render's best file")
ok(by[B]["video_url"] is None and by[C]["video_url"] is None, "no file, no render: null")
ok(by[G]["video_url"] == f"/api/projects/{G}/files/out/abcdef.mp4", "a graph: the newest output, not a step's file")

print("categories and playlists")
s, clips = call("POST", "/api/shelf/categories", {"name": "  Клипы  "})
ok(s == 200 and clips["name"] == "Клипы" and clips["id"].startswith("c-"), "create a category")
ok(call("POST", "/api/shelf/categories", {"name": "клипы"})[0] == 409, "the same name in another case: 409")
ok(call("POST", "/api/shelf/categories", {"name": "  "})[0] == 400 and call("POST", "/api/shelf/categories", {"name": "я" * 61})[0] == 400,
   "empty and too long names: 400")
other = call("POST", "/api/shelf/categories", {"name": "Прочее"})[1]
ok(call("PUT", "/api/shelf/categories", {"order": [other["id"], "c-nope", clips["id"]]})[0] == 200
   and [x["id"] for x in shelf.load()["categories"]] == [other["id"], clips["id"]], "reorder, an unknown id skipped")
ok(call("PUT", f"/api/shelf/categories/{other['id']}", {"name": "Разное"})[0] == 200, "rename")
ok(call("PUT", "/api/shelf/categories/c-nope", {"name": "x"})[0] == 404 and call("DELETE", "/api/shelf/categories/c-nope")[0] == 404, "unknown: 404")
ok(call("POST", "/api/shelf/nonsense", {"name": "x"})[0] in (404, 405, 422), "an unknown kind is refused")
show = call("POST", "/api/shelf/playlists", {"name": "Для показа"})[1]

print("several at once")
s, r = call("POST", "/api/shelf/videos", {"ids": [A, B, "video-nope11"], "fav": True, "cat": clips["id"], "add_tags": ["#Клип", "ночь"],
                                          "add_playlist": show["id"]})
ok(s == 200 and r["changed"] == [A, B] and r["skipped"] == ["video-nope11"], "unknown ids are skipped")
call("POST", "/api/shelf/videos", {"ids": [C], "add_tags": ["клип"]})
ok(raw()["videos"][C]["tags"] == ["Клип"], "the tag's first spelling wins")
st = call("GET", "/api/shelf")[1]
ok(st["favorites"] == 2 and {t["name"]: t["count"] for t in st["tags"]} == {"Клип": 3, "ночь": 2}, "counts")
ok([x["count"] for x in st["categories"] if x["id"] == clips["id"]] == [2] and st["playlists"][0]["items"] == [A, B], "category and playlist counts")
ok(call("POST", "/api/shelf/videos", {"ids": ["video-nope11"], "fav": True})[0] == 404, "only unknown ids: 404")
ok(call("POST", "/api/shelf/videos", {"ids": [A], "cat": "c-nope"})[0] == 404, "unknown category: 404")
ok(call("POST", "/api/shelf/videos", {"ids": [A], "add_playlist": "p-nope"})[0] == 404, "unknown playlist: 404")
ok(call("POST", "/api/shelf/videos", {"ids": [A], "add_tags": ["т" * 41]})[0] == 400, "a tag over 40: 400")
s, _ = call("POST", "/api/shelf/videos", {"ids": [C, A], "add_tags": [f"t{i}" for i in range(11)]})
ok(s == 400 and raw()["videos"][C]["tags"] == ["Клип"], "over 12 tags: 400 and nothing changed")
call("POST", "/api/shelf/videos", {"ids": [C], "remove_tags": ["КЛИП"]})
ok(C not in raw()["videos"], "an empty entry goes")
ok((projects.ROOT / A / "project.json").read_bytes() == before, "project.json is not written")

print("playlist order")
call("POST", "/api/shelf/videos", {"ids": [C], "add_playlist": show["id"]})
call("POST", "/api/shelf/trash", {"ids": [B]})
ok(call("PUT", f"/api/shelf/playlists/{show['id']}/items", {"items": [C, A, "video-nope11"]})[0] == 200
   and shelf.load()["playlists"][0]["items"] == [C, B, A], "the hidden one keeps its place, the unknown is skipped")
ok(call("PUT", "/api/shelf/playlists/p-nope/items", {"items": []})[0] == 404, "unknown playlist: 404")
call("POST", "/api/shelf/videos", {"ids": [C], "remove_playlist": show["id"]})
ok(shelf.load()["playlists"][0]["items"] == [B, A], "out of the playlist")

print("trash")
s, r = call("GET", "/api/projects")
ok(B not in {p["id"] for p in r["projects"]}, "a trashed video is not listed")
st = call("GET", "/api/shelf")[1]
ok(st["trash"] == 1 and st["trashed"] == [B] and st["favorites"] == 1 and st["playlists"][0]["items"] == [A], "counts leave it out")
tl = call("GET", "/api/shelf/trash")[1]["projects"]
ok([p["id"] for p in tl] == [B] and tl[0]["trashed"] and tl[0]["name"] == "Второй", "the trash list")
ok((projects.ROOT / B / "project.json").exists() and call("GET", f"/api/projects/{B}")[0] == 200, "its files stay, the project opens")
(projects.ROOT / B / "hero.png").write_bytes(b"x")
(projects.ROOT / B / "project.json").write_text(json.dumps({"id": B, "name": "Второй", "updated": 200, "settings": {},
                                                            "plan": {"cast": [{"photo": "hero.png", "en": "a man"}]}}), encoding="utf-8")
ok(not any(x["project"] == B for x in library.candidates(tmp / "nobody")), "library candidates skip it")
ok(call("POST", "/api/shelf/restore", {"ids": [B]})[0] == 200 and call("GET", "/api/shelf")[1]["trash"] == 0
   and shelf.load()["playlists"][0]["items"] == [B, A], "restore: back in its place")
ok(any(x["project"] == B for x in library.candidates(tmp / "nobody")), "and a candidate again")

jobs.JOBS["j1"] = SimpleNamespace(status="running", params={"project": C}, kind="render")
s, r = call("POST", "/api/shelf/trash", {"ids": [B, C]})
ok(s == 409 and call("GET", "/api/shelf")[1]["trash"] == 0, "a video in work: 409, nothing trashed")
ok(call("DELETE", f"/api/projects/{C}")[0] == 409 and r["detail"] == call("DELETE", f"/api/projects/{C}")[1]["detail"], "the same words as DELETE")
del jobs.JOBS["j1"]
ok(call("POST", "/api/shelf/trash", {"ids": ["video-nope11"]})[0] == 404, "unknown: 404")

print("purge")
ok(call("POST", "/api/shelf/purge", {"ids": [A]})[1]["removed"] == [] and (projects.ROOT / A).exists(), "only what is in the trash goes")
# B shoots from A's cache: A goes, B gets its shots
(projects.ROOT / A / "scenes").mkdir()
(projects.ROOT / A / "scenes" / "k.mp4").write_bytes(b"x")
(projects.ROOT / B / "project.json").write_text(json.dumps({"id": B, "name": "Второй", "updated": 200, "settings": {"cache_from": [A]},
                                                            "plan": None}), encoding="utf-8")
call("POST", "/api/shelf/trash", {"ids": [A, C, G]})
ok(call("GET", "/api/shelf")[1]["trash"] == 3, "three in the trash")
refuse.add(C)
jobs.JOBS["j2"] = SimpleNamespace(status="queued", params={"project": G}, kind="graph")
s, r = call("POST", "/api/shelf/empty")
ok(s == 200 and r["removed"] == [A] and {x["id"] for x in r["kept"]} == {C, G} and all(x["reason"] and x["name"] for x in r["kept"]),
   "partly refused: the others go, the answer says which stayed")
ok(r["shots_to"] == [{"id": B, "name": "Второй"}] and (projects.ROOT / B / "scenes" / "k.mp4").exists(), "the canvas got the shots")
ok(A not in raw()["videos"] and A not in raw()["playlists"][0]["items"] and raw()["videos"][C]["trashed"], "entries of the removed go, the kept stays")
refuse.clear()
jobs.JOBS.clear()
s, r = call("POST", "/api/shelf/purge", {"ids": [C]})
ok(r["removed"] == [C] and not (projects.ROOT / C).exists(), "purge by id")

print("DELETE as before")
call("POST", "/api/shelf/videos", {"ids": [B], "fav": True})
s, r = call("DELETE", f"/api/projects/{B}")
ok(s == 200 and r["ok"] and "shots_to" in r and B not in raw()["videos"] and B not in raw()["playlists"][0]["items"], "removes and forgets")

print("a folder gone by hand")
call("POST", "/api/shelf/videos", {"ids": [G], "fav": True, "add_tags": ["x"]})
(g / "project.json").rename(g / "away.json")
st = call("GET", "/api/shelf")[1]
ok(st["favorites"] == 0 and st["tags"] == [] and st["trash"] == 0 and G in raw()["videos"], "left out of the answers, the entry kept")
(g / "away.json").rename(g / "project.json")

print("delete a category, a playlist")
call("POST", "/api/shelf/videos", {"ids": [G], "cat": clips["id"]})
ok(call("DELETE", f"/api/shelf/categories/{clips['id']}")[0] == 200 and raw()["videos"][G]["cat"] == "", "its videos stay without a category")
ok(call("DELETE", f"/api/shelf/playlists/{show['id']}")[0] == 200 and call("GET", "/api/shelf")[1]["playlists"] == [], "a playlist")

print("at once")
pids = [f"video-many{i:02d}" for i in range(12)]
for p in pids:
    put_project(p, p, 1)
errors: list = []


def work(i: int) -> None:
    try:
        shelf.bulk([pids[i]], fav=True, add_tags=["all"])
        shelf.create("categories", f"c{i}")
    except Exception as e:  # noqa: BLE001
        errors.append(e)


threads = [threading.Thread(target=work, args=(i,)) for i in range(12)]
for t in threads:
    t.start()
for t in threads:
    t.join()
d = shelf.load()
ok(not errors and all(d["videos"][p]["fav"] for p in pids) and len([x for x in d["categories"] if x["name"].startswith("c")]) == 12,
   "12 threads lose no change")

print("a broken file")
for text in ('{"videos": [', '[1, 2]', '{"videos": [], "categories": []}'):
    shelf.path().write_text(text, encoding="utf-8")
    st = call("GET", "/api/shelf")[1]
    aside = shelf.path().with_name(st["broken"] or "none")
    ok(st["categories"] == [] and aside.exists() and aside.read_text(encoding="utf-8") == text, f"put aside whole: {text}")
    time.sleep(0.01)
shelf.path().write_bytes(b"\xff\xfe\x00garbage")
ok(call("POST", "/api/shelf/videos", {"ids": [pids[0]], "fav": True})[0] == 200 and raw()["videos"][pids[0]]["fav"]
   and len(list(shelf.path().parent.glob("library.broken-*.json"))) == 4, "a write after it starts anew, the old kept")
shelf.path().write_text(json.dumps({"videos": {pids[1]: {"tags": "x", "fav": "y"}, pids[2]: 5}, "categories": [1, {"id": "c-1"}]}), encoding="utf-8")
ok(call("GET", "/api/projects")[0] == 200 and call("GET", "/api/shelf")[1]["favorites"] == 0, "odd entries are dropped, no crash")

shutil.rmtree(tmp, ignore_errors=True)
print(f"\n{failed} failed" if failed else "\nall passed")
sys.exit(1 if failed else 0)
