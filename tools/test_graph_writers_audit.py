r"""The writers' audit (2026-12-10): what a writer, a pool writer, a prompt or an idea leaves out of what is wired is said
on the node (Art.warn), never dropped silently; the canvas writer plans on the graph model's grid (LTX 10 s) and its
scenes take those lengths; a screenplay with an undrawn hero picture is not expanded faceless. No GPU, no LLM.

    .venv\Scripts\python.exe tools\test_graph_writers_audit.py
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401
from app import config, graph, graph_beat, items, projects  # noqa: E402
from PIL import Image  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


tmp = Path(tempfile.mkdtemp(prefix="test_graph_writers_audit_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()
proj = projects.create({"name": "wa", "aspect": "16:9"})
pid = proj["id"]
folder = projects.folder(pid)
folder.mkdir(parents=True, exist_ok=True)


def png(path: Path, color) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), color).save(path)
    return path


def node(nid, typ, data, y=0):
    return {"id": nid, "type": typ, "position": {"x": 0, "y": y}, "data": data}


def edge(i, s, t, h, sh="look"):
    return {"id": f"e{i}", "source": s, "sourceHandle": sh, "target": t, "targetHandle": h}


def ctx(g, p=None):
    return graph.Ctx(p or projects.load(pid), g)


def warn(g, nid):
    return graph.evaluate_node(ctx(g), nid).warn or ""


jacket = items.save({"name": "Куртка", "kind": "jacket", "desc_en": "a red leather jacket", "desc_ru": "куртка"})
items.put_image(jacket["id"], png(tmp / "jacket.png", (200, 0, 0)))

try:
    print("«Сценарист»: heroes the mode leaves out")
    heroes = [node("h1", "hero", {"title": "Аня", "en": "a woman"}, 1), node("h2", "hero", {"title": "Боря", "en": "a man"}, 2)]
    base = [node("idea", "idea", {"text": "прогулка"}), *heroes]
    wires = [edge(0, "idea", "w", "idea", "text"), edge(1, "h1", "w", "cast"), edge(2, "h2", "w", "cast")]
    g = {"rev": 0, "nodes": base + [node("w", "writer", {"mode": "none"}, 3)], "edges": wires}
    ok("без людей" in warn(g, "w") and "(2)" in warn(g, "w"), f"no people + 2 heroes: said ({warn(g, 'w')!r})")
    g = {"rev": 0, "nodes": base + [node("w", "writer", {"mode": "one"}, 3)], "edges": wires}
    ok("Аня" in warn(g, "w") and "(1)" in warn(g, "w"), f"one hero + 2 heroes: only the top one, said ({warn(g, 'w')!r})")
    g = {"rev": 0, "nodes": base + [node("w", "writer", {"mode": "auto"}, 3)], "edges": wires}
    ok(warn(g, "w") == "", "auto: every hero goes in, nothing to say")
    g = {"rev": 0, "nodes": base + [node("w", "writer", {"mode": "one"}, 3)], "edges": wires[:2]}
    ok(warn(g, "w") == "", "one hero + 1 hero: nothing to say")
    g = {"rev": 0, "nodes": [node("idea", "idea", {"text": "город"}), node("w", "writer", {"mode": "none"}, 3),
                             node("it", "item", {"item": jacket["id"], "items_for": "w"}, 4)], "edges": wires[:1]}
    ok("одежда" in warn(g, "w"), f"no people + Library clothes: said ({warn(g, 'w')!r})")

    print("«Сценарист пула»: a hero that is not faceless")
    g = {"rev": 0, "nodes": [node("idea", "idea", {"text": "техно"}), node("h", "hero", {"title": "Лена", "en": "a woman"}, 1),
                             node("pw", "pool_writer", {}, 2)],
         "edges": [edge(0, "idea", "pw", "idea", "text"), edge(1, "h", "pw", "cast")]}
    ok("Лена" in warn(g, "pw") and "без лица" in warn(g, "pw"), f"a person hero: the default faceless hero is said ({warn(g, 'pw')!r})")
    g["nodes"][1]["data"] = graph_beat.hero_preset(next(iter(__import__("app.hero", fromlist=["x"]).FACELESS_PRESETS)))
    ok(warn(g, "pw") == "", "a faceless hero: nothing to say")

    print("«Промт» / «Идея»: Russian that would reach a model")
    g = {"rev": 0, "nodes": [node("p", "prompt", {"text": "A woman walks. Она говорит \"привет\"."}), node("s", "scene", {}, 1)],
         "edges": [edge(0, "p", "s", "prompt", "text")]}
    ok("Она" in warn(g, "p"), f"Russian outside quotes: said ({warn(g, 'p')!r})")
    g["nodes"][0]["data"]["text"] = 'A woman says "привет" and «пока».'
    ok(warn(g, "p") == "", "Russian only inside quotes (a spoken line): nothing to say")
    g["nodes"][0]["data"]["text_picture"] = "Девушка у окна"
    ok("Девушка" in warn(g, "p"), "the picture's own text in Russian: said")
    g["nodes"][0]["data"] = {"text": "", "ru": "девушка идёт"}
    a = graph.evaluate_node(ctx(g), "p")
    ok(a.state == "error" and "по-русски" in (a.error or ""), f"only the Russian written: the error says to translate ({a.error!r})")
    g = {"rev": 0, "nodes": [node("i", "idea", {"text": "кот на крыше"}), node("pic", "picture", {"model": "krea2"}, 1)],
         "edges": [edge(0, "i", "pic", "text", "text")]}
    ok("кот" in warn(g, "i"), f"an idea wired straight into a picture: said ({warn(g, 'i')!r})")
    g = {"rev": 0, "nodes": [node("i", "idea", {"text": "кот на крыше"}), node("w", "writer", {}, 1)],
         "edges": [edge(0, "i", "w", "idea", "text")]}
    ok(warn(g, "i") == "", "an idea for a writer: in the user's language, nothing to say")

    print("the canvas writer's grid: the graph model's scene length reaches the scenes")
    from app.llm import writer
    p10 = writer.new_plan("x", 30, "one", scene_seconds=10)
    p10.update(title_ru="t", cast=[{"gender": "female", "age": 30, "en": "a woman", "outfit_en": "a coat", "ru": "", "outfit_ru": ""}])
    for s in p10["scenes"]:
        s.update(ru="r", beats_en=["The woman looks at the sea and smiles softly."], place_en="A beach.", who=[1])
    g = {"rev": 0, "nodes": [node("w", "writer", {"plan": p10, "mode": "one"})], "edges": []}
    graph._write(pid, g)
    g = graph.expand(pid, "w")
    secs = sorted({n["data"].get("seconds") for n in g["nodes"] if n["type"] == "scene"})
    ok(secs == [10], f"a 10 s plan: its scenes are 10 s ({secs})")
    p5 = writer.new_plan("x", 15, "one")
    p5.update(title_ru="t", cast=p10["cast"])
    for s in p5["scenes"]:
        s.update(ru="r", beats_en=["The woman looks at the sea and smiles softly."], place_en="A beach.", who=[1])
    graph._write(pid, {"rev": 0, "nodes": [node("w", "writer", {"plan": p5, "mode": "one"})], "edges": []})
    g = graph.expand(pid, "w")
    ok(all("seconds" not in n["data"] for n in g["nodes"] if n["type"] == "scene"), "a 5 s plan: the scenes as before (no seconds)")

    print("«Развернуть в сцены»: a library actor's face reaches the scenes (GPU test 2026-12-11)")
    from app import actors
    act = actors.save({"name": "Нина", "look_en": "a woman of about 25, long dark hair", "look_ru": "девушка"})
    actors.put_image(act["id"], "face", png(tmp / "face.png", (9, 9, 9)))
    pa = writer.new_plan("x", 10, "one")
    pa.update(title_ru="t", cast=[{"gender": "female", "age": 25, "en": "a woman of about 25, long dark hair", "outfit_en": "", "ru": "", "outfit_ru": "",
                                   "from_actor": True}])
    for s in pa["scenes"]:
        s.update(ru="r", beats_en=["She looks at the sea and smiles softly."], place_en="A beach at sunset.", who=[1])
    graph._write(pid, {"rev": 0, "nodes": [node("h", "hero", {"actor": act["id"], "pic": "face"}),
                                           node("w", "writer", {"plan": pa, "mode": "one", "ref_photo": True}, 1)],
                       "edges": [edge(0, "h", "w", "cast")]})
    g = graph.expand(pid, "w")
    sc = [n["id"] for n in g["nodes"] if n["type"] == "scene"]
    faces = [e for e in g["edges"] if e["targetHandle"] == "faces" and e["source"] == "h"]
    ok(sc and faces and faces[0]["target"] == sc[0], f"the first scene's «лица» take the actor hero ({len(faces)} link)")
    first = next(n for n in g["nodes"] if n["type"] == "prompt" and any(e["source"] == n["id"] and e["target"] == sc[0] for e in g["edges"]))
    ok("<Picture 1>" in first["data"]["text"], "the first scene's prompt names the face as <Picture 1>")

    print("«Сценарий»: an undrawn hero picture stops «Развернуть в шоты»")
    png(folder / "who.png", (1, 2, 3))
    g = {"rev": 0, "nodes": [node("who", "photo", {"file": "who.png"}), node("pic", "picture", {"model": "flux2", "prompt": "x", "seed": 7}, 1),
                             node("h", "hero", {"title": "Аня", "en": "a woman"}, 2),
                             node("sp", "screenplay", {"text": "АНЯ: Привет."}, 3)],
         "edges": [edge(0, "who", "pic", "ref", "image"), edge(1, "pic", "h", "photo", "image"), edge(2, "h", "sp", "cast")]}
    graph._write(pid, g)
    try:
        graph.expand(pid, "sp")
        ok(False, "an undrawn hero picture: refused")
    except ValueError as e:
        ok("не нарисована" in str(e), f"an undrawn hero picture: refused ({e})")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("FAILED: %d" % failed if failed else "all ok")
sys.exit(1 if failed else 0)
