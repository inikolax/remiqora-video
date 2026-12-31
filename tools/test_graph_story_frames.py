r"""A story writer's «Развернуть в сцены» as the autopilot's story (2026-12-12, night trial: a hero in words drifted, every
scene shot from text): the hero's Krea 2 portrait, the places' pictures, every new scene's start frame drawn by FLUX.2
Klein from the portrait and the place, a continuation from the scene before, an insert without people from the empty
place; switched off - as before; a second expand keeps the user's edits; the scene's face check judges a story scene
against the portrait. No GPU, no LLM.

    .venv\Scripts\python.exe tools\test_graph_story_frames.py
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401
from app import config, graph, graph_io, projects  # noqa: E402
from app.llm import writer  # noqa: E402
from PIL import Image  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


tmp = Path(tempfile.mkdtemp(prefix="test_graph_story_frames_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()
proj = projects.create({"name": "sf", "aspect": "16:9"})
pid = proj["id"]
folder = projects.folder(pid)
folder.mkdir(parents=True, exist_ok=True)


def node(nid, typ, data, y=0):
    return {"id": nid, "type": typ, "position": {"x": 0, "y": y}, "data": data}


def edge(i, s, t, h, sh="look"):
    return {"id": f"e{i}", "source": s, "sourceHandle": sh, "target": t, "targetHandle": h}


def story_plan() -> dict:
    """4 scenes: a new one (rooftop), its continuation, an insert with nobody (a place of its own), a new one (rooftop)."""
    p = writer.new_plan("a kite on a roof", 20, "one")
    p.update(title_ru="t", cast=[{"gender": "male", "age": 25, "en": "a young man with short brown hair", "outfit_en": "a yellow jacket",
                                  "ru": "", "outfit_ru": ""}])
    kinds = ["new", "continue", "new", "new"]
    for s, k in zip(p["scenes"], kinds):
        s.update(kind=k, ru="r", framing="medium", camera="static", place_en="A concrete rooftop at sunset.", who=[1],
                 beats_en=["The young man lifts a red kite into the wind and smiles."])
    ins = p["scenes"][2]
    ins.update(who=[], framing="close", place_en="A cluttered workshop table.", beats_en=["A spool of string unwinds on the table."])
    p["places"] = [{"id": "roof", "name_ru": "Крыша", "en": "A vast concrete rooftop over a city at golden hour."},
                   {"id": "shop", "name_ru": "Мастерская", "en": "A small workshop with a wooden table and tools on the wall."}]
    p["scenes"][0]["place"], p["scenes"][2]["place"], p["scenes"][3]["place"] = "roof", "shop", "roof"
    return p


def base(wdata: dict) -> dict:
    return {"rev": 0, "nodes": [node("idea", "idea", {"text": "воздушный змей"}),
                                node("h", "hero", {"title": "Артём", "en": "a young man with short brown hair", "outfit_en": "a yellow jacket"}, 1),
                                node("w", "writer", {"plan": story_plan(), "mode": "one", **wdata}, 2)],
            "edges": [edge(0, "idea", "w", "idea", "text"), edge(1, "h", "w", "cast")]}


def of(g, t, **kw):
    return [n for n in g["nodes"] if n["type"] == t and all(n["data"].get(k) == v for k, v in kw.items())]


def into(g, target, port):
    return [(e["source"], e["sourceHandle"]) for e in g["edges"] if e["target"] == target and e["targetHandle"] == port]


try:
    print("a hero in words: portrait, places, frames (frames on by default)")
    graph._write(pid, base({}))
    g = graph.expand(pid, "w")
    pt = [n for n in of(g, "picture", **{"from": "w"}) if n["data"].get("hero") == "h"]
    ok(len(pt) == 1 and pt[0]["data"]["model"] == "krea2", f"the hero's portrait: one Krea 2 picture ({len(pt)})")
    pl = {n["data"]["place"]: n for n in of(g, "picture", **{"from": "w"}) if n["data"].get("place")}
    ok(set(pl) == {"roof", "shop"} and all(n["data"]["model"] == "krea2" for n in pl.values()), f"the places: a picture each ({sorted(pl)})")
    sc = {n["data"]["scene"]: n for n in of(g, "scene", **{"from": "w"})}
    fr = {n["data"]["scene"]: n for n in of(g, "picture", **{"from": "w"}) if isinstance(n["data"].get("scene"), int)}
    ok(sorted(fr) == [0, 2, 3], f"a frame for every new scene, none for the continuation ({sorted(fr)})")
    ok(into(g, fr[0]["id"], "ref") == [(pt[0]["id"], "image"), (pl["roof"]["id"], "image")] and fr[0]["data"]["model"] == "flux2",
       "scene 1's frame: FLUX.2 Klein from the portrait, then the place")
    ok(into(g, fr[3]["id"], "ref") == [(pt[0]["id"], "image"), (pl["roof"]["id"], "image")], "scene 4 (the same place): the same references")
    ok(into(g, fr[2]["id"], "ref") == [(pl["shop"]["id"], "image")] and "no people" in fr[2]["data"]["prompt"].lower(),
       "the insert's frame: only the empty place, nobody in it")
    ok(into(g, sc[0]["id"], "start") == [(fr[0]["id"], "image")], "scene 1 starts from its frame")
    ok(into(g, sc[1]["id"], "start") == [(sc[0]["id"], "frame")], "the continuation starts from the scene before")
    ok(into(g, sc[2]["id"], "start") == [(fr[2]["id"], "image")] and into(g, sc[3]["id"], "start") == [(fr[3]["id"], "image")],
       "scenes 3 and 4 start from their frames")
    p1 = next(n for n in of(g, "prompt", **{"from": "w"}) if n["data"]["scene"] == 0)
    ok("concrete rooftop at sunset" not in p1["data"]["text"].lower(), "a scene from a picture: its prompt does not describe the place")
    ok(not any(e["targetHandle"] == "faces" for e in g["edges"]), "no Ref2VA «лица» (ref_photo off)")
    print("  nodes:", ", ".join(f"{n['type']}:{n['data'].get('title') or ''}" for n in g["nodes"]))

    print("again: the same nodes, a user's edit kept, a user's start wire kept")
    ids = {n["id"] for n in g["nodes"]}
    fr[3]["data"]["prompt"] = "my own frame prompt"
    g["edges"] = [e for e in g["edges"] if not (e["target"] == sc[3]["id"] and e["targetHandle"] == "start")]
    g["nodes"].append(node("mine", "photo", {"file": "x.png"}, 9))
    g["edges"].append(edge(99, "mine", sc[3]["id"], "start", "image"))
    graph._write(pid, g)
    try:
        graph.expand(pid, "w")
        ok(False, "an edited frame: the page is asked")
    except graph.Edited as e:
        ok(any("Кадр 4" in x or "Frame 4" in x for x in e.names), f"an edited frame: the page is asked ({e.names})")
    g = graph.expand(pid, "w", "keep")
    ok({n["id"] for n in g["nodes"]} == ids | {"mine"}, "no node added or lost")
    ok(graph.node(g, fr[3]["id"])["data"]["prompt"] == "my own frame prompt", "the edited frame kept")
    ok(into(g, sc[3]["id"], "start") == [("mine", "image")], "the user's own start of scene 4 stays")

    print("switched off: as before (no portrait, no frames)")
    graph._write(pid, base({"frames": False}))
    g = graph.expand(pid, "w")
    ok(not of(g, "picture"), "frames off: no pictures")
    sc = {n["data"]["scene"]: n for n in of(g, "scene", **{"from": "w"})}
    ok(not into(g, sc[0]["id"], "start") and into(g, sc[1]["id"], "start") == [(sc[0]["id"], "frame")], "scene 1 from text, the continuation chained")
    graph._write(pid, base({"ref_photo": True}))
    g = graph.expand(pid, "w")
    ok(not [n for n in of(g, "picture") if isinstance(n["data"].get("scene"), int)] and any(e["targetHandle"] == "faces" for e in g["edges"]),
       "a Ref2VA writer without the switch (the «Кино» template, an older graph): no frames, its «лица» as before")
    graph._write(pid, base({"ref_photo": True, "frames": True}))
    g = graph.expand(pid, "w")
    ok(len([n for n in of(g, "picture") if isinstance(n["data"].get("scene"), int)]) == 3, "... switched on (the form's actors): frames drawn")
    graph._write(pid, base({"places": False}))
    g = graph.expand(pid, "w")
    ok(not [n for n in of(g, "picture") if n["data"].get("place")] and len([n for n in of(g, "picture") if isinstance(n["data"].get("scene"), int)]) == 2,
       "places off: no place pictures, the hero's frames still drawn (the insert has nothing to be drawn in)")
    graph._write(pid, base({"frames": True}))
    g = graph.expand(pid, "w")
    graph._write(pid, base({"frames": False}))
    gg = graph.load(pid)
    gg["nodes"] = [n for n in gg["nodes"] if n["type"] != "picture"] + [n for n in g["nodes"] if n["type"] == "picture"]
    graph._write(pid, gg)
    g = graph.expand(pid, "w")
    ok(not of(g, "picture"), "frames switched off after: the writer's pictures go")

    print("the face check: a story scene judged against the portrait")
    graph._write(pid, base({}))
    g = graph.expand(pid, "w")
    pt = next(n for n in of(g, "picture") if n["data"].get("hero"))
    sc = {n["data"]["scene"]: n for n in of(g, "scene", **{"from": "w"})}
    c = graph.Ctx(projects.load(pid), g)
    ok(graph.writer_face(c, sc[0]["id"]) is None, "the portrait not drawn yet: no face")
    a = graph.evaluate_node(c, pt["id"])
    a.path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), (90, 60, 50)).save(a.path)
    c = graph.Ctx(projects.load(pid), graph.load(pid))
    ok(graph.writer_face(c, sc[0]["id"]) == a.path, "drawn: scene 1 is judged against the portrait")
    ok(graph.writer_face(c, sc[2]["id"]) is None, "the insert (nobody): no face")
    judge, _, _ = graph.scene_judge(c, sc[0]["id"], {})
    ok(judge.hero == a.path and judge.framing == "medium", f"scene_judge: hero = the portrait, the writer's framing ({judge.framing})")
    ok(graph.story_face(c, sc[0]["id"]) == a.path, "the join's face audit takes it too (a medium shot)")

    print("the form's switches reach the writer")
    from app import graph_build
    r = graph_build.Build(idea="воздушный змей на крыше", kind="story", hero_text="молодой парень")
    ok(graph_io.writer_switches(r) == {"frames": True, "places": True, "hero": True}, "story: frames, places, hero on")
    r2 = graph_build.Build(idea="x", kind="story", frames=False)
    ok(graph_io.writer_switches(r2)["frames"] is False and graph_io.writer_switches(r2)["places"] is False, "frames off: places off too")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\nall ok" if not failed else f"\n{failed} FAILED")
sys.exit(1 if failed else 0)
