r"""A «Герой» node's picture (face / full body / auto) and the automatic «Собрать одежду» (app/graph.py, app/actors.py)
without a GPU: nothing is drawn, only the prompt and the references the picture node would send.

    .venv\Scripts\python.exe tools\test_graph_hero_body.py
"""
from __future__ import annotations

import copy
import json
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


tmp = Path(tempfile.mkdtemp(prefix="test_graph_hero_body_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()


def png(name, color):
    p = tmp / name
    Image.new("RGB", (64, 64), color).save(p)
    return p


def actor(name, kinds):
    a = actors.save({"name": name, "look_en": "a young woman", "look_ru": "девушка"})
    for i, k in enumerate(kinds):
        actors.put_image(a["id"], k, png(f"{a['id']}-{k}.png", (30 * (i + 1), 90, 40)))
    return a


def item(name, kind, desc):
    a = items.save({"name": name, "kind": kind, "desc_en": desc, "desc_ru": desc})
    items.put_image(a["id"], png(f"{a['id']}.png", (len(name) * 9 % 255, 10, 200)))
    return a


def node(nid, typ, data, y=0):
    return {"id": nid, "type": typ, "position": {"x": 0, "y": y}, "data": data}


def edge(i, s, t, h="ref", sh="image"):
    return {"id": f"e{i}", "source": s, "sourceHandle": sh, "target": t, "targetHandle": h}


proj = projects.create({"name": "hb", "aspect": "9:16"})


def ctx(g):
    return graph.Ctx(projects.load(proj["id"]), g)


def prompt_refs(c, nid):
    """What the picture node sends: (text, the reference files) - the node's own logic up to the drawing."""
    d = c.by[nid]["data"]
    refs = [graph._out(c, s, sp) for s, sp in c.inputs(nid, "ref")]
    text = (d.get("prompt") or "").strip()
    if c.inputs(nid, "text"):   # a wired text is the node's text, the own field is hidden
        text = (graph._out(c, *c.inputs(nid, "text")[0]).text or "").strip()
    if graph.outfit_on(c, nid):
        refs, text = graph.outfit_refs(c, nid, refs, text)
    return text, [a.path for a in refs if a.path]


full = actor("Полная", ["photo", "face", "ref"])
nophoto_ref = actor("Без ref", ["photo", "face"])
onlyface = actor("Лицо", ["face"])
hat = item("Вязаная шапка", "hat", "a red knitted beanie with a pom-pom")
cap = item("Кепка", "hat", "a black baseball cap")
glasses = item("Авиаторы", "glasses", "gold aviator sunglasses")
dress = item("Платье в горошек", "dress", "a polka dot dress")


def graph_of(aid, pic_data, hero_data=None, with_items=(hat, glasses), text=None, outfit=None):
    pd = {"model": "flux2", "seed": 1}
    if text:
        pd["prompt"] = text
    if outfit is not None:
        pd["outfit"] = outfit
    nodes = [node("h", "hero", {"actor": aid, **(hero_data or {})}), node("pic", "picture", pd, 100)]
    edges = [edge(0, "h", "pic")]
    for i, it in enumerate(with_items):
        nodes.append(node(f"i{i}", "item", {"item": it["id"]}, 200 + i))
        edges.append(edge(i + 1, f"i{i}", "pic"))
    return {"rev": 0, "nodes": nodes, "edges": edges}


def hero_photo(c):
    return Path(c.by["h"]["data"]["photo"]).name


print("hero_data: pic")
face_n = lambda a, k: f"{a['id']}-{k}.png"  # noqa: E731
ok(Path(actors.hero_data({"actor": full["id"]})["photo"]).name == "face.png", "no pic: the face (as before)")
ok(Path(actors.hero_data({"actor": full["id"], "pic": "face"}, auto_body=True)["photo"]).name == "face.png", "pic face wins over auto")
ok(Path(actors.hero_data({"actor": full["id"], "pic": "body"})["photo"]).name == "ref.png", "pic body: the look reference")
ok(Path(actors.hero_data({"actor": full["id"]}, auto_body=True)["photo"]).name == "ref.png", "auto + auto_body: the look reference")
ok(Path(actors.hero_data({"actor": nophoto_ref["id"], "pic": "body"})["photo"]).name == "photo.png", "body without a reference: the photo")
ok(Path(actors.hero_data({"actor": onlyface["id"], "pic": "body"})["photo"]).name == "face.png", "body with only the face: the face")
ok(actors.hero_data({"actor": full["id"], "pic": "body"})["pic_used"] == "body", "pic_used says what was chosen")
nd = {"en": "x", "photo": "own.png", "pic": "body"}
ok(actors.hero_data(nd) == nd, "a hero without an actor is untouched")

print("the graph")
c = ctx(graph_of(full["id"], {}))
ok("pic" in c.by["pic"]["data"] or True, "ctx builds")
ok("pic" in c.auto_outfit and graph.outfit_on(c, "pic"), "items without a text: outfit is on by itself")
ok(hero_photo(c) == "ref.png", "auto: the hero as the first ref of an outfit picture is full body")
c = ctx(graph_of(full["id"], {}, {"pic": "face"}))
ok(hero_photo(c) == "face.png", "pic face: the face even there")
g = graph_of(full["id"], {}, with_items=())
ok(hero_photo(ctx(g)) == "face.png", "auto elsewhere (no outfit): the face")
g = graph_of(full["id"], {}, with_items=(), outfit=True)
g["nodes"].append(node("i0", "photo", {"title": "Верх"}, 300))
ok(hero_photo(ctx(g)) == "ref.png", "auto: the person of a switched-on «Собрать одежду» is full body")
k_body = graph._out(ctx(graph_of(full["id"], {})), "h", "image").key
k_face = graph._out(ctx(graph_of(full["id"], {}, {"pic": "face"})), "h", "image").key
ok(k_body != k_face, "the hero's image key changes with the choice")
# the hero is not the first ref: it stays on the face
g = graph_of(full["id"], {})
g["edges"] = [edge(0, "i0", "pic"), edge(1, "h", "pic"), edge(2, "i1", "pic")]
ok(hero_photo(ctx(g)) == "face.png", "a hero that is not the first ref: the face")
s = graph.state(projects.load(proj["id"]), graph_of(full["id"], {}))
ok(s["nodes"]["h"]["actor"]["image"] == "ref" and s["nodes"]["h"]["actor"]["pic"] == "body" and s["nodes"]["h"]["actor"]["pic_auto"], "the card shows the picture used")
ok(s["nodes"]["pic"].get("outfit_auto") is True, "the picture node says the outfit is on by itself")
s = graph.state(projects.load(proj["id"]), graph_of(full["id"], {}, {"pic": "face"}))
ok(s["nodes"]["h"]["actor"]["image"] == "face" and not s["nodes"]["h"]["actor"]["pic_auto"], "the card: the chosen face")

print("auto «Собрать одежду»")
c = ctx(graph_of(full["id"], {}))
text, files = prompt_refs(c, "pic")
ok(text.startswith("The character from the first image") and "2 pieces" in text, "the outfit prompt, two pieces")
ok("1) the knitted hat from the second image" in text and "2) the glasses from the third image" in text, "hat and glasses numbered and named")
ok("pulled down snugly over the head" in text and "not perched on top" in text and "pom-pom stays" in text, "the beanie is worn, not perched")
ok("not the flat shape it has in its product photo" in text, "pieces take the worn shape, not the flat one")
ok(len(files) == 3 and files[0].name == "ref.png", "the person's full-body picture first, then the two items")
ok(graph.outfit_role(ctx(graph_of(full["id"], {}, with_items=(cap,))).by["i0"])[1].startswith("the headwear"), "a cap: the general headwear wording")
ok("a cap or a brimmed hat sits on the head" in prompt_refs(ctx(graph_of(full["id"], {}, with_items=(cap,))), "pic")[0], "a cap sits on the head")
t2 = prompt_refs(ctx(graph_of(full["id"], {}, text="Пропорции шапки оставить")), "pic")[0]
ok(graph.outfit_on(ctx(graph_of(full["id"], {}, text="x")), "pic") and t2.startswith("The character from the first image")
   and t2.rstrip().endswith("Пропорции шапки оставить. Natural detail, sharp focus. No text, no logos."),
   "with a text of its own: still the outfit, the text is the «how to wear» line")
ok(not graph.outfit_on(ctx(graph_of(full["id"], {}, outfit=False)), "pic"), "a switch turned off by hand stays off")
ok(not graph.outfit_on(ctx(graph_of(full["id"], {}, with_items=())), "pic"), "no items: no automatic outfit")
g = graph_of(full["id"], {})
g["nodes"][1]["data"]["model"] = "krea2"
ok(not graph.outfit_on(ctx(g), "pic"), "Krea: no automatic outfit")

print("bare legs under a skirt or a dress")
skirt = item("Плиссированная юбка", "bottom", "a pleated midi skirt")
boots = item("Резиновые сапоги", "shoes", "yellow rubber boots")
jeans = item("Джинсы", "bottom", "blue jeans")
sundress = item("Сарафан", "dress", "a linen sundress")
shirt = item("Фланелевая рубашка", "top", "a plaid flannel shirt")
t = prompt_refs(ctx(graph_of(full["id"], {}, with_items=(shirt, skirt, boots))), "pic")[0]
ok("Below the hem of the skirt the legs are bare, down to the boots from the fourth image." in t, "skirt + boots: bare legs down to the boots")
ok("trousers" not in t.split("Below the hem")[1], "the sentence does not name trousers")
t = prompt_refs(ctx(graph_of(full["id"], {}, with_items=(sundress,))), "pic")[0]
ok("Below the hem of the dress the legs are bare, down to the same footwear as in the first image. " in t, "dress without shoes: bare legs, the person's own footwear kept")
t = prompt_refs(ctx(graph_of(full["id"], {}, with_items=(skirt, jeans))), "pic")[0]
ok("Below the hem" not in t, "skirt + jeans: no sentence")
t = prompt_refs(ctx(graph_of(full["id"], {}, with_items=(shirt, jeans, boots))), "pic")[0]
ok("Below the hem" not in t, "no skirt: no sentence")

print("a hand-built graph")
# a real canvas: a hero + hat, aviators and a dress on a FLUX.2 picture
sample = {"rev": 1, "nodes": [
    {"id": "227a86bc", "type": "hero", "position": {"x": 149, "y": -200}, "data": {"actor": "actor-3b03f75c", "title": "Нина"}},
    {"id": "aabf6df8", "type": "picture", "position": {"x": 757, "y": -77}, "data": {"seed": 1203216586, "model": "flux2"}},
    {"id": "d46f81e0", "type": "item", "position": {"x": 0, "y": 200}, "data": {"item": "item-bd6c57c2", "title": "Вязаная шапка"}},
    {"id": "aeb3519c", "type": "item", "position": {"x": 0, "y": 400}, "data": {"item": "item-8fbb11e1", "title": "Авиаторы"}},
    {"id": "678a2ec2", "type": "item", "position": {"x": 0, "y": 600}, "data": {"item": "item-b0b9d6be", "title": "Платье в горошек"}}],
  "edges": [{"id": f"e{i}", "source": s, "sourceHandle": "image", "target": "aabf6df8", "targetHandle": "ref"}
            for i, s in enumerate(("227a86bc", "d46f81e0", "aeb3519c", "678a2ec2"))]}
og = copy.deepcopy(sample)
ids = {"item-bd6c57c2": hat["id"], "item-8fbb11e1": glasses["id"], "item-b0b9d6be": dress["id"]}
for n in og["nodes"]:
    if n["type"] == "item":
        n["data"]["item"] = ids[n["data"]["item"]]
    elif n["type"] == "hero":
        n["data"]["actor"] = full["id"]
    elif n["type"] == "picture":   # as it was before the switch: no switch, no text
        n["data"].pop("outfit", None)
        n["data"].pop("prompt", None)
pic_id = next(n["id"] for n in og["nodes"] if n["type"] == "picture")
c = ctx(og)
text, files = prompt_refs(c, pic_id)
print("   ", text)
ok(graph.outfit_on(c, pic_id) and text.startswith("The character from the first image"), "the outfit prompt without touching the switch")
ok("knitted hat" in text and "glasses from the" in text and "dress from the" in text, "hat, glasses and dress named")
ok("the glasses from the third image (gold aviator sunglasses), on the face" in text, "an item's own words follow its image (aviators were drawn as clear glasses)")
ok(len(files) == 4 and files[0].name == "ref.png", "four pictures, the person full body first")

print("a wired text and the node's own prompt")
def wired(own, outfit=None):
    g = graph_of(full["id"], {}, text=own, outfit=outfit)
    g["nodes"].append(node("tx", "prompt", {"text": "sleeves rolled up"}, 400))
    g["edges"].append(edge(90, "tx", "pic", "text", "text"))
    return g
c1, c2 = ctx(wired("own text one", True)), ctx(wired("a different own text", True))
t1, t2 = prompt_refs(c1, "pic")[0], prompt_refs(c2, "pic")[0]
ok(t1 == t2 and "sleeves rolled up" in t1 and "own text" not in t1, "outfit mode: the wired text is the «how to wear» line, the own one is not used")
k1 = graph.evaluate(c1)["pic"].key
k2 = graph.evaluate(c2)["pic"].key
k3 = graph.evaluate(ctx(wired("", True)))["pic"].key
ok(k1 and k1 == k2 == k3, "the key does not include the hidden own text")
ok(graph.outfit_on(ctx(wired("")), "pic"), "a wired text: the outfit stays automatic when items are wired")
ka = graph.evaluate(ctx(wired("a")))["pic"].key
kb = graph.evaluate(ctx(wired("b")))["pic"].key
ok(ka and ka == kb, "no outfit: the wired text alone decides the key")

print("an actor hero in the writer's cast")
from app.planner import prompts  # noqa: E402
hc = graph.hero_cast(ctx(graph_of(full["id"], {})).by["h"])
ok(hc["gender"] == "female" and hc.get("from_actor") is True, f"gender from the actor's look, the words kept ({hc['gender']!r}, {hc.get('from_actor')})")
plan = {"mode": "one", "cast": [dict(hc)]}
prompts.fix_cast(plan)
ok(plan["cast"][0]["en"] == "a young woman", f"fix_cast leaves the actor's look as it is ({plan['cast'][0]['en']!r})")
ok(prompts._other_gender(plan, "She turns to the camera. The woman smiles.") is None, "«She» in a heroine's scene is not someone else")
ok(graph.hero_cast({"id": "x", "data": {"en": "a man", "gender": ""}}).get("from_actor") is None, "a hero of its own: as before")

print("the literal translator")
from app.llm import translate  # noqa: E402
ok(translate.form(None, "literal") == "literal" and translate._system(None, "5", False, "literal") == translate.LITERAL_SYSTEM, "target literal: its own short system prompt")
ok("Do NOT add a scene" in translate.LITERAL_SYSTEM and "Krea" not in translate.LITERAL_SYSTEM and "FLUX" not in translate.LITERAL_SYSTEM, "it adds no scene and names no model")
ok(translate._system(None, "5", False, "frame") == translate.FLUX_SYSTEM and translate._system(None, "5", False, "picture") == translate.KREA_SYSTEM, "the other targets as before")

print("FAILED" if failed else "all ok")
sys.exit(1 if failed else 0)
