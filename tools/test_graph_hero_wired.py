r"""A «Герой» with a picture on its «фото» input (app/graph.py Ctx._wire_heroes): the dressed «Картинка» is the hero's
picture, an actor keeps their look and takes the outfit's pieces, the writers see the picture (and re-plan when it
changes), the hero waits until the picture is drawn, a loop is refused. No GPU: nothing is drawn.

    .venv\Scripts\python.exe tools\test_graph_hero_wired.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401
from app import actors, config, graph, items, projects  # noqa: E402
from PIL import Image  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


tmp = Path(tempfile.mkdtemp(prefix="test_graph_hero_wired_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()
proj = projects.create({"name": "hw", "aspect": "9:16"})
pid = proj["id"]
folder = projects.folder(pid)
folder.mkdir(parents=True, exist_ok=True)


def png(path: Path, color) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), color).save(path)
    return path


png(folder / "person.png", (200, 100, 50))
png(folder / "own.png", (1, 2, 3))
png(folder / "dressed.png", (9, 9, 9))
act = actors.save({"name": "Нина", "look_en": "a young woman, long dark hair", "look_ru": "девушка", "outfit_en": "an old grey coat"})
actors.put_image(act["id"], "face", png(tmp / "face.png", (10, 20, 30)))
hat = items.save({"name": "Вязаная шапка", "kind": "hat", "desc_en": "a red knitted beanie with a pom-pom", "desc_ru": "шапка"})
items.put_image(hat["id"], png(tmp / "hat.png", (200, 0, 0)))
gl = items.save({"name": "Авиаторы", "kind": "glasses", "desc_en": "aviator sunglasses", "desc_ru": "очки"})
items.put_image(gl["id"], png(tmp / "gl.png", (0, 0, 200)))


def node(nid, typ, data, y=0):
    return {"id": nid, "type": typ, "position": {"x": 0, "y": y}, "data": data}


def edge(i, s, t, h, sh="image"):
    return {"id": f"e{i}", "source": s, "sourceHandle": sh, "target": t, "targetHandle": h}


def ctx(g):
    return graph.Ctx(projects.load(pid), g)


def base(hero_data, own_extra=None):
    """person photo + items -> outfit picture P -> hero H's «фото»; H2 (the dresser) is the actor / person on the picture."""
    nodes = [node("who", "photo", {"file": "person.png"}), node("hat", "item", {"item": hat["id"]}, 1), node("gl", "item", {"item": gl["id"]}, 2),
             node("pic", "picture", {"model": "flux2", "seed": 1}, 3), node("h", "hero", hero_data, 4)]
    edges = [edge(0, "who", "pic", "ref"), edge(1, "hat", "pic", "ref"), edge(2, "gl", "pic", "ref"), edge(3, "pic", "h", "photo")]
    return {"rev": 0, "nodes": nodes, "edges": edges}


print("the port")
ok(graph.TYPES["hero"]["in"] == {"photo": ("image", False)}, "a hero has an optional «photo» input of type image")
ok(graph.public_types()["hero"]["in"]["photo"] == {"type": "image", "multi": False}, "the page gets it from the types")

print("an actor hero dressed by an outfit picture")
g = base({"actor": act["id"]})
c = ctx(g)
d = c.by["h"]["data"]
key = graph.evaluate_node(c, "pic").key
pic_path = folder / "pictures" / f"{key}.png"
ok(d.get("wired") == "pic" and d["photo"] == str(pic_path), "the hero's picture is the dressed picture's file")
ok(d["en"] == "a young woman, long dark hair", "the actor's look stays")
ok(d["outfit_en"] == "a red knitted beanie with a pom-pom, aviator sunglasses", "the outfit is the wired items' words")
a = graph.evaluate_node(c, "h")
ok(a.state == "wait", "the picture is not drawn: the hero waits")
ok(graph._out(c, "h", "image").state == "wait", "its image port waits too")
png(pic_path, (5, 5, 5))
c = ctx(g)
ok(graph.evaluate_node(c, "h").state == "ready" and graph._out(c, "h", "image").path == pic_path, "drawn: ready, the image port gives it")
s = graph.state(projects.load(pid), g)
ok(s["nodes"]["h"]["file"] == f"pictures/{key}.png", "the card's file is the dressed picture")

print("the writers see it")
g2 = base({"actor": act["id"]})
g2["nodes"] += [node("idea", "idea", {"text": "a walk"}, 5), node("w", "writer", {}, 6)]
g2["edges"] += [edge(10, "idea", "w", "idea", "text"), edge(11, "h", "w", "cast", "look")]
c = ctx(g2)
ok(graph.hero_cast(c.by["h"])["photo"] == str(pic_path), "the writer's cast photo is the dressed picture")
sig1 = graph.writer_sig(c, c.by["w"])
g3 = {**g2, "nodes": [{**n, "data": {**n["data"], "seed": 2}} if n["id"] == "pic" else n for n in g2["nodes"]]}   # another seed: another picture
c3 = ctx(g3)
ok(graph.writer_sig(c3, c3.by["w"]) != sig1, "a new picture changes the writer's sig (it plans again)")
g4 = base({"actor": act["id"]})
g4["nodes"] += [node("idea", "idea", {"text": "a clip"}, 5), node("cw", "clip_writer", {}, 6)]
g4["edges"] += [edge(10, "idea", "cw", "idea", "text"), edge(11, "h", "cw", "cast", "look")]
c4 = ctx(g4)
s1 = graph.clip_writer_sig(c4, c4.by["cw"])
g5 = {**g4, "nodes": [{**n, "data": {**n["data"], "seed": 2}} if n["id"] == "pic" else n for n in g4["nodes"]]}
c5 = ctx(g5)
ok(s1 != graph.clip_writer_sig(c5, c5.by["cw"]), "the clip writer's sig changes with the picture")
ok(graph.undrawn_hero(c3, c3.by["w"]) != "" and graph.undrawn_hero(c, c.by["w"]) == "", "an undrawn picture stops the writer, a drawn one does not")

print("a hero without an actor keeps its words")
g6 = base({"en": "a tall man", "outfit_en": "a blue suit", "photo": "own.png"})
c = ctx(g6)
d = c.by["h"]["data"]
ok(d["en"] == "a tall man" and d["outfit_en"] == "a blue suit", "its own look and outfit")
ok(d["photo"].endswith(".png") and "pictures" in d["photo"].replace("\\", "/"), "but the wired picture over its own upload")
g7 = {**g6, "edges": g6["edges"][:3]}
ok(ctx(g7).by["h"]["data"]["photo"] == "own.png", "unwired: its own upload as before")
g8 = base({"actor": act["id"]})
g8["edges"] = g8["edges"][:3]
ok(ctx(g8).by["h"]["data"]["outfit_en"] == "an old grey coat", "unwired actor: the actor's own outfit")
# no items on the picture: the actor's outfit stays
g9 = {"rev": 0, "nodes": [node("who", "photo", {"file": "person.png"}), node("pic", "picture", {"model": "flux2", "prompt": "x"}, 1),
                          node("h", "hero", {"actor": act["id"]}, 2)],
      "edges": [edge(0, "who", "pic", "ref"), edge(1, "pic", "h", "photo")]}
ok(ctx(g9).by["h"]["data"]["outfit_en"] == "an old grey coat", "a picture that is not an outfit: the actor's outfit stays")

print("a loop is refused")
gl_ = {"rev": 0, "nodes": [node("h", "hero", {"actor": act["id"]}), node("pic", "picture", {"model": "flux2", "prompt": "x"}, 1)],
       "edges": [edge(0, "h", "pic", "ref"), edge(1, "pic", "h", "photo")]}
cl = graph.clean(gl_)
ok(len(cl["edges"]) == 1 and cl["edges"][0]["target"] == "pic", "the link that closes a circle is dropped by clean")
ok(len(graph.clean(base({"actor": act["id"]}))["edges"]) == 4, "a plain dressed hero keeps all its links")
cc = ctx(gl_)
ok(graph.evaluate_node(cc, "h").state == "error", "evaluated anyway: an error, no hang")

print("FAILED" if failed else "all ok")
sys.exit(1 if failed else 0)
