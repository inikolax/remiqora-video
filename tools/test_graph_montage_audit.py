r"""The canvas's montage end: every built-in template loads, keeps its links, matches its English twin
and evaluates without drawing; from-template answers the renamed ids and finds a photo by its title in either
language; «Очистить» keeps a beat montage, a phone copy and a cover; a «Песня» under a montage without «по тактам»
plays its piece; a run that made one of two outputs says which; «Собрать раскадровку» says what it cannot carry
instead of dropping it or failing; clean() survives a broken JSON. No GPU, no ComfyUI.

    .venv\Scripts\python.exe tools\test_graph_montage_audit.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from app import config, graph, graph_api, graph_io, projects, render  # noqa: E402
from PIL import Image  # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))
from test_looks import AsgiClient  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


tmp = Path(tempfile.mkdtemp(prefix="test_graph_montage_audit_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()
config.COMFY_INPUT = tmp / "input"
config.COMFY_INPUT.mkdir()
for i, name in enumerate(("a.png", "b.png", "c.png")):
    Image.new("RGB", (64, 64), (60 * i, 90, 120)).save(config.COMFY_INPUT / name)
cl = AsgiClient(main.app)
graph_api.nodes_run = lambda pid, req: {"id": "job1", "status": "queued"}

TPL = ROOT / "app" / "graph_templates"
TEXT = {"title", "text", "ru", "en", "about", "name", "mood", "music", "style", "world", "characters", "recap", "prompt",
        "outfit_en", "outfit_ru", "clip_title", "hud", "publish"}


def bare(d):
    """A node's data without its texts: what an English twin must keep as it is."""
    if isinstance(d, dict):
        return {k: bare(v) for k, v in d.items() if k not in TEXT}
    if isinstance(d, list):
        return [bare(x) for x in d]
    return d


print("every built-in template")
names = sorted(f.stem for f in TPL.glob("*.json"))
ok(len(names) >= 25, f"{len(names)} templates")
orders = []
for stem in names:
    ru = json.loads((TPL / f"{stem}.json").read_text(encoding="utf-8"))
    en_f = TPL / "en" / f"{stem}.json"
    ok(en_f.exists(), f"{stem}: has an English twin")
    en = json.loads(en_f.read_text(encoding="utf-8")) if en_f.exists() else ru
    orders.append(ru.get("order"))
    ok(ru.get("order") == en.get("order") and isinstance(ru.get("order"), (int, float)), f"{stem}: the same `order` ({ru.get('order')})")
    ok([(n["id"], n["type"], n.get("position")) for n in ru["nodes"]] == [(n["id"], n["type"], n.get("position")) for n in en["nodes"]],
       f"{stem}: the twin has the same nodes in the same places")
    key = lambda e: (e["source"], e["sourceHandle"], e["target"], e["targetHandle"])  # noqa: E731
    ok([key(e) for e in ru["edges"]] == [key(e) for e in en["edges"]], f"{stem}: the twin has the same links")
    ok(all(bare(a.get("data") or {}) == bare(b.get("data") or {}) for a, b in zip(ru["nodes"], en["nodes"])),
       f"{stem}: the twin's settings are the same (only texts differ)")
    for t in (ru, en):
        g = graph.clean({"nodes": t["nodes"], "edges": t["edges"]})
        ok(len(g["edges"]) == len(t["edges"]) and len(g["nodes"]) == len(t["nodes"]), f"{stem}: clean() keeps every node and link")
    notes = [n for n in ru["nodes"] if n["type"] == "note"]
    if graph_io.gallery_meta().get(stem, {}).get("shelf") != "piece":   # a piece goes into a canvas without a note
        ok(notes and all((n["data"].get("text") or "").strip() for n in notes), f"{stem}: has a note with its help")
    r = cl.post("/api/graphs", {"template": stem, "aspect": "16:9"})
    pid = r.json()["project"]
    ids = r.json().get("ids") or {}
    ok(r.status_code == 200 and set(ids) == {n["id"] for n in ru["nodes"]}, f"{stem}: the answer maps every template id to its new id")
    g = graph.load(pid)
    have = {n["id"] for n in g["nodes"]}
    for n in g["nodes"]:
        d = n["data"]
        for k in ("from", "start_for", "items_for"):
            if isinstance(d.get(k), str):
                ok(d[k] in have, f"{stem}: «{d.get('title') or n['type']}».{k} points at a node of the new graph")
        if isinstance(d.get("order"), list):
            ok(all(x in have for x in d["order"]), f"{stem}: «{d.get('title') or n['type']}» order names the new scenes")
    c = graph.Ctx(projects.load(pid), g)
    arts = graph.evaluate(c)
    bad = [(n["data"].get("title") or n["type"], arts[n["id"]].error) for n in g["nodes"]
           if arts[n["id"]].state == "error" and n["type"] not in ("photo", "song", "track", "idea")]
    # what a fresh template may say: a writer's montage with no scenes yet, an outfit picture with its photos still empty
    ok(all(e and any(w in e for w in ("нет сцен на входе", "no scenes", "нет вещей", "no pieces", "предмета нет", "item is not in", "нет видео", "no video")) for _, e in bad),
       f"{stem}: no unexpected errors {bad}")
    st = graph.state(projects.load(pid), g)
    ok(isinstance(st["seconds"], int) and st["seconds"] >= 0, f"{stem}: «Снять всё» is estimated ({st['to_shoot']} scenes, {st['seconds']} s)")
ok(len(set(orders)) == len(orders), "every template has its own place in the list")

print("from-template: ids, a photo's title in either language, a montage's edit renamed")
r = cl.post("/api/graphs/from-template", {"template": "outfit-place", "photos": {"Person": "a.png", "Outfit": "b.png", "place": "c.png"}})
ok(r.status_code == 200, f"English titles in a Russian interface: {r.status_code} {r.json()}")
pid = r.json()["project"]
g = graph.load(pid)
ok(all(n["data"].get("file") for n in g["nodes"] if n["type"] == "photo"), "the three photos are in")
ok(set(r.json()["ids"]) >= {"ph1", "ph2", "ph3", "k1", "k2", "s1", "s2", "j", "o1"} and r.json()["ids"]["s1"] in {n["id"] for n in g["nodes"]},
   "`ids` maps the template's ids to the new ones")
m = graph_api._fresh_ids({"nodes": [
    {"id": "s1", "type": "scene", "position": {"x": 0, "y": 0}, "data": {}},
    {"id": "m", "type": "montage", "position": {"x": 0, "y": 0}, "data": {"order": ["s1"], "edit": {
        "clips": [{"id": "c1", "scene": "s1"}], "off": ["s1"], "overlays": [{"id": "o", "scene": "s1"}], "scene_colors": {"s1": {"t": 1}}}}},
    {"id": "f", "type": "photo", "position": {"x": 0, "y": 0}, "data": {"start_for": "w"}},
    {"id": "w", "type": "writer", "position": {"x": 0, "y": 0}, "data": {}}], "edges": []})
s1, ed = m["ids"]["s1"], next(n for n in m["nodes"] if n["type"] == "montage")["data"]["edit"]
ok(ed["clips"][0]["scene"] == s1 and ed["off"] == [s1] and ed["overlays"][0]["scene"] == s1 and list(ed["scene_colors"]) == [s1],
   "a montage's clips, scenes taken out, overlays and colours follow the renamed scenes")
ok(next(n for n in m["nodes"] if n["type"] == "photo")["data"]["start_for"] == m["ids"]["w"], "a first frame kept for a writer follows it")

print("clean() and a broken JSON")
g = graph.clean({"nodes": [{"id": "a", "type": "scene", "position": {"x": "nope", "y": None}, "data": {}},
                           {"id": "b", "type": "join", "position": "x", "data": {}}],
                 "edges": [{"source": ["a"], "target": "b"}, "junk", {"source": "a", "sourceHandle": ["clip"], "target": "b", "targetHandle": "clips"},
                           {"source": "a", "sourceHandle": "clip", "target": "b", "targetHandle": "clips"}]})
ok(len(g["nodes"]) == 2 and g["nodes"][0]["position"] == {"x": 0.0, "y": 0.0} and len(g["edges"]) == 1, "bad positions are 0, bad links dropped, the good one kept")


def scene_graph(extra_nodes=(), extra_edges=()):
    nodes = [{"id": "p1", "type": "prompt", "position": {"x": 0, "y": 0}, "data": {"text": "A quiet lake at dawn, mist over the water."}},
             {"id": "s1", "type": "scene", "position": {"x": 300, "y": 0}, "data": {"title": "Озеро", "takes": [7], "take": 0}},
             {"id": "j", "type": "join", "position": {"x": 600, "y": 0}, "data": {"order": ["s1"]}},
             {"id": "o", "type": "output", "position": {"x": 900, "y": 0}, "data": {"title": "Ролик", "output": {"size": "off", "hdr": False, "fps48": False},
                                                                                  "phone": True, "cover": True}}, *extra_nodes]
    edges = [{"id": "e1", "source": "p1", "sourceHandle": "text", "target": "s1", "targetHandle": "prompt"},
             {"id": "e2", "source": "s1", "sourceHandle": "clip", "target": "j", "targetHandle": "clips"},
             {"id": "e3", "source": "j", "sourceHandle": "video", "target": "o", "targetHandle": "video"}, *extra_edges]
    return {"rev": 0, "nodes": nodes, "edges": edges}


def shoot(pid: str) -> dict:
    """Make the scene «shot» and the join «assembled» by putting their files where the keys say."""
    c = graph.Ctx(projects.load(pid), graph.load(pid))
    a = graph.evaluate_node(c, "s1")
    mp4, png = render.shot_paths(projects.folder(pid) / "scenes", a.key)
    mp4.parent.mkdir(parents=True, exist_ok=True)
    mp4.write_bytes(b"x")
    png.write_bytes(b"x")
    c = graph.Ctx(projects.load(pid), graph.load(pid))
    j = graph.evaluate_node(c, "j")
    j.path.parent.mkdir(exist_ok=True)
    j.path.write_bytes(b"x")
    j.path.with_suffix(".json").write_text(json.dumps({"cuts": []}), encoding="utf-8")
    return {"scene": a.key, "join": j.key}


print("«Очистить»: a beat montage, a phone copy and a cover stay")
proj = graph_io.new_project("cleanup", "9:16", g=scene_graph())
pid = proj["id"]
keys = shoot(pid)
out = projects.folder(pid) / "out"
c = graph.Ctx(projects.load(pid), graph.load(pid))
o = graph.evaluate_node(c, "o")
ok(o.key == keys["join"] and o.extra.get("phone") and o.extra.get("cover"), "the output «как снято» is the join, with a phone copy and a cover")
keep = [o.extra["phone"], o.extra["cover"], out / f"beat_{keys['join']}.mp4", out / f"beat_{keys['join']}.json"]
stale = [out / "phone_0123456789abcdef.mp4", out / "cover_0123456789abcdef_250.png", out / "beat_0123456789abcdef.mp4", out / "join_0123456789abcdef.mp4"]
for p in keep + stale:
    p.write_bytes(b"x")
r = graph_io.cleanup(projects.load(pid))
ok(r["all_known"], "every key is known")
gone = set(r["names"])
ok(not any(p.relative_to(projects.folder(pid)).as_posix() in gone for p in keep), f"the current phone copy, cover and beat files stay: {sorted(gone)}")
ok(all(p.relative_to(projects.folder(pid)).as_posix() in gone for p in stale), "stale ones of every kind go")
ok(f"out/join_{keys['join']}.mp4" not in gone, "the current join stays")

print("«Снять всё» with two outputs, one made")
g = graph.load(pid)
g["nodes"].append({"id": "o2", "type": "output", "position": {"x": 900, "y": 300}, "data": {"title": "В бит"}})
g["nodes"].append({"id": "j2", "type": "join", "position": {"x": 600, "y": 300}, "data": {}})
g["edges"].append({"id": "e9", "source": "j2", "sourceHandle": "video", "target": "o2", "targetHandle": "video"})
graph._write(pid, graph.clean(g))
for p in (o.extra["phone"], o.extra["cover"]):
    p.write_bytes(b"x")
c = graph.Ctx(projects.load(pid), graph.load(pid))
why = graph.unfinished_why(c, ["o", "o2"], graph.ancestors(c, ["o", "o2"]))
ok(why and "«Ролик»" in why and "«В бит»" in why and ("Готово" in why or "Made" in why), f"says which output is made and which is not: {why}")
ok(graph.unfinished_why(c, ["o"], graph.ancestors(c, ["o"])) is None, "one made output asked for: nothing to say")
g = graph.load(pid)
g["nodes"].append({"id": "nt", "type": "note", "position": {"x": 0, "y": 900}, "data": {"text": "x"}})
graph._write(pid, graph.clean(g))
c = graph.Ctx(projects.load(pid), graph.load(pid))
ok(graph.unfinished_why(c, ["nt"], graph.ancestors(c, ["nt"])) is None, "«Снять до сюда» on a note: nothing missing")

print("«Собрать раскадровку» says what it cannot carry")
proj2 = graph_io.new_project("to-board", "16:9", g=scene_graph(
    [{"id": "s0", "type": "scene", "position": {"x": 300, "y": 300}, "data": {"takes": [3], "take": 0}},
     {"id": "fr", "type": "frame", "position": {"x": 300, "y": 600}, "data": {"at": "last"}}],
    [{"id": "x1", "source": "fr", "sourceHandle": "image", "target": "s1", "targetHandle": "end"},
     {"id": "x2", "source": "s0", "sourceHandle": "clip", "target": "fr", "targetHandle": "clip"}]))
try:
    graph_io.to_storyboard(projects.load(proj2["id"]))
    ok(False, "a scene with an «end» is refused")
except ValueError as e:
    ok("«конец»" in str(e) or "«end»" in str(e), f"a scene with an «end» is refused: {e}")
proj3 = graph_io.new_project("to-board-music", "16:9", g=scene_graph(
    [{"id": "snd", "type": "sound", "position": {"x": 0, "y": 600}, "data": {}},
     {"id": "mu", "type": "music", "position": {"x": 750, "y": 300}, "data": {}}],
    [{"id": "m1", "source": "s1", "sourceHandle": "clip", "target": "snd", "targetHandle": "clip"},
     {"id": "m2", "source": "snd", "sourceHandle": "audio", "target": "mu", "targetHandle": "audio"},
     {"id": "m3", "source": "j", "sourceHandle": "video", "target": "mu", "targetHandle": "video"},
     {"id": "e3", "source": "mu", "sourceHandle": "video", "target": "o", "targetHandle": "video"}]))
try:
    graph_io.to_storyboard(projects.load(proj3["id"]))
    ok(False, "«Музыка» from a «Звук сцены» is refused")
except ValueError as e:
    ok("Музыка" in str(e) or "Music" in str(e), f"«Музыка» from a «Звук сцены» is refused, not a KeyError: {e}")

print("a «Песня» under a montage without «по тактам» plays its piece")


class _Song:
    state, path, song, piece, key = "ready", None, "sid", [42.5, 102.5], "k"


real_out = graph._out
try:
    proj4 = graph_io.new_project("song-piece", "16:9", g={"rev": 0, "nodes": [
        {"id": "sg", "type": "song", "position": {"x": 0, "y": 0}, "data": {}},
        {"id": "m", "type": "montage", "position": {"x": 300, "y": 0}, "data": {}}],
        "edges": [{"id": "e", "source": "sg", "sourceHandle": "audio", "target": "m", "targetHandle": "track"}]})
    song_file = projects.folder(proj4["id"]) / "song_sid.mp3"
    song_file.write_bytes(b"x")
    _Song.path = song_file
    graph._out = lambda c, nid, port: _Song() if nid == "sg" else real_out(c, nid, port)  # noqa: E731
    c = graph.Ctx(projects.load(proj4["id"]), graph.load(proj4["id"]))
    t = graph.montage_track(c, "m", {"clips": []})
    ok(t and t["offset"] == 42.5, f"the montage's track starts at the piece: {t}")
finally:
    graph._out = real_out

print("«Снять до сюда»: the estimate counts the targets' inputs (GPU test 2026-12-11: 7 pictures, no «Выход», said 10 s)")
proj5 = graph_io.new_project("estimate", "9:16", g={"rev": 0, "nodes": [
    {"id": "t", "type": "prompt", "position": {"x": 0, "y": 0}, "data": {"text": "A red apple on a table."}},
    {"id": "p", "type": "picture", "position": {"x": 300, "y": 0}, "data": {"seed": 3}},
    {"id": "s", "type": "scene", "position": {"x": 600, "y": 0}, "data": {}},
    {"id": "j", "type": "join", "position": {"x": 900, "y": 0}, "data": {}},
    {"id": "o", "type": "output", "position": {"x": 1200, "y": 0}, "data": {}}],
    "edges": [{"id": "e1", "source": "t", "sourceHandle": "text", "target": "p", "targetHandle": "text"},
              {"id": "e2", "source": "t", "sourceHandle": "text", "target": "s", "targetHandle": "prompt"},
              {"id": "e3", "source": "p", "sourceHandle": "image", "target": "s", "targetHandle": "start"},
              {"id": "e4", "source": "s", "sourceHandle": "clip", "target": "j", "targetHandle": "clips"},
              {"id": "e5", "source": "j", "sourceHandle": "video", "target": "o", "targetHandle": "video"}]})
g5 = graph.load(proj5["id"])
whole = graph.state(projects.load(proj5["id"]), g5)
only = graph.state(projects.load(proj5["id"]), g5, None, ["p"])
ok(whole["to_shoot"] == 1 and whole["pictures"] == 1, f"«Снять всё»: the scene and its picture ({whole['to_shoot']}, {whole['pictures']})")
ok(only["to_shoot"] == 0 and only["pictures"] == 1 and 0 < only["seconds"] < whole["seconds"],
   f"«Снять до сюда» on the picture: the picture alone ({only['to_shoot']}, {only['pictures']}, {only['seconds']} s)")
g5["nodes"] = [n for n in g5["nodes"] if n["id"] not in ("j", "o")]
g5["edges"] = [e for e in g5["edges"] if e["target"] not in ("j", "o")]
ok(graph.state(projects.load(proj5["id"]), g5, None, ["p"])["pictures"] == 1, "no «Выход»: the target picture is still counted")
ok(graph.state(projects.load(proj5["id"]), g5, None, ["gone"])["pictures"] == 0, "an unknown target: as «Снять всё»")

if __name__ == "__main__":
    print("FAILED: %d" % failed if failed else "all passed")
    sys.exit(1 if failed else 0)
