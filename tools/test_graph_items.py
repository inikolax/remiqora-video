r"""The «Предмет» node (app/graph.py, app/items.py) without a GPU: it evaluates ready with the item's photo and English
words, a missing item or a photo-less one is an error, «Собрать одежду» names item pieces by their kind (a prop as an
object), clean keeps the node and its edges, and the state carries the item's card info.

    .venv\Scripts\python.exe tools\test_graph_items.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from app import config, graph, items, projects  # noqa: E402
from PIL import Image  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


tmp = Path(tempfile.mkdtemp(prefix="test_graph_items_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()


def make(name, kind, desc, photo=True):
    a = items.save({"name": name, "kind": kind, "desc_en": desc, "desc_ru": desc + " (ru)"})
    if photo:
        src = tmp / f"{a['id']}.jpg"
        Image.new("RGB", (64, 64), (len(name) * 20 % 255, 80, 90)).save(src)
        items.put_image(a["id"], src)
    return a


top = make("Футболка", "top", "a white t-shirt")
glasses = make("Очки", "glasses", "round black sunglasses")
guitar = make("Гитара", "prop", "an acoustic guitar")
bare = make("Без фото", "bag", "a red bag", photo=False)

proj = projects.create({"name": "items", "aspect": "9:16"})
pid = proj["id"]
person = tmp / "person.png"
Image.new("RGB", (64, 64), (200, 100, 50)).save(person)
(projects.folder(pid)).mkdir(parents=True, exist_ok=True)
Image.new("RGB", (64, 64), (200, 100, 50)).save(projects.folder(pid) / "person.png")


def node(nid, typ, data, y=0):
    return {"id": nid, "type": typ, "position": {"x": 0, "y": y}, "data": data}


nodes = [node("p", "photo", {"title": "Человек", "file": "person.png"}),
         node("it", "item", {"item": top["id"]}, 100), node("ig", "item", {"item": glasses["id"]}, 200),
         node("ip", "item", {"item": guitar["id"]}, 300), node("gone", "item", {"item": "nope"}, 400),
         node("nophoto", "item", {"item": bare["id"]}, 500), node("empty", "item", {}, 600),
         node("pic", "picture", {"model": "flux2", "seed": 1, "outfit": True}, 700)]
edges = [{"id": f"e{i}", "source": s, "sourceHandle": "image", "target": "pic", "targetHandle": "ref"} for i, s in enumerate(("p", "it", "ig", "ip"))]
edges.append({"id": "et", "source": "it", "sourceHandle": "text", "target": "pic", "targetHandle": "text"})
g = {"rev": 0, "nodes": nodes, "edges": edges}

print("the type")
ok(graph.TYPES["item"]["out"] == {"image": "image", "text": "text"} and not graph.TYPES["item"]["in"], "ports: out image + text, no inputs")
ok(graph.type_title("item") in ("Предмет", "Item"), "has a title")

print("clean keeps it")
cg = graph.clean(g)
ok(sum(1 for n in cg["nodes"] if n["type"] == "item") == 6, "all six item nodes kept")
ok(len(cg["edges"]) == len(edges), "all edges kept (image -> ref, text -> text)")

print("evaluation")
c = graph.Ctx(projects.load(pid), g)
arts = graph.evaluate(c)
a = arts["it"]
ok(a.state == "ready" and a.path == items.image_path(top["id"]) and a.text == "a white t-shirt" and a.key, "ready with the photo, desc_en and a key")
ok(graph._out(c, "it", "image").path == items.image_path(top["id"]), "the image port gives the photo")
ok(graph._out(c, "it", "text").text == "a white t-shirt", "the text port gives desc_en")
ok(arts["gone"].state == "error" and "Библиотеке" in (arts["gone"].error or ""), "a missing item is an error")
ok(arts["empty"].state == "error", "no item chosen is an error")
ok(arts["nophoto"].state == "error" and "нет фото" in (arts["nophoto"].error or ""), "no photo is an error")
k1 = arts["it"].key
Image.new("RGB", (64, 64), (1, 2, 3)).save(tmp / "n.png")
items.put_image(top["id"], tmp / "n.png")
ok(graph.evaluate(graph.Ctx(projects.load(pid), g))["it"].key != k1, "a new photo gives a new key")

print("«Собрать одежду»")
c = graph.Ctx(projects.load(pid), g)
ok(graph.outfit_role(c.by["it"])[0] == "top" and graph.outfit_role(c.by["ig"])[0] == "glasses" and graph.outfit_role(c.by["ip"])[0] == "prop",
   "roles come from the kind")
ok(not graph.outfit_optional(c.by["it"]), "an item is never an empty slot")
refs = [graph._out(c, s, "image") for s, _ in c.inputs("pic", "ref")]
keep, text = graph.outfit_refs(c, "pic", refs, "")
ok(len(keep) == 4, "four references kept")
ok("the top from the second image (a white t-shirt)" in text, "the top from the second image, with its own words")
ok("the glasses from the third image (round black sunglasses), on the face" in text, "the glasses from the third image, with its own words")
ok("In their hands they hold the guitar from the fourth image" in text, "a prop is held, called by its English word")
ok("2 pieces" in text, "a prop is not counted among the clothes")
dress = make("Платье", "dress", "a red dress")
g2 = {**g, "nodes": nodes + [node("id", "item", {"item": dress["id"]}, 800)]}
ok(graph.outfit_role(graph.Ctx(projects.load(pid), g2).by["id"])[1].startswith("the dress from the {img} image"), "a dress uses the dress phrase")

print("the state payload")
s = graph.state(projects.load(pid), g)
info = s["nodes"]["it"].get("item")
ok(info and info["name"] == "Футболка" and info["kind"] == "top" and info["kind_ru"] == "Верх" and info["desc_ru"] and info["desc_en"] == "a white t-shirt",
   "the card info: name, kind, descriptions")
ok(info and info["image"].startswith(f"/api/items/{top['id']}/image?v="), "the card info: the photo url with its age")
ok("item" not in s["nodes"]["gone"] and "item" not in s["nodes"]["empty"], "no info for a missing or empty item")

print("FAILED" if failed else "all ok")
sys.exit(1 if failed else 0)
