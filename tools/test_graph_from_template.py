r"""«Без графа» for the «Человек, одежда, место» template (POST /api/graphs/from-template): a canvas with the three photos
already in, the picture's refs in the order person / outfit / place, the scenes' faces from the person; shooting at once
through the «Снять всё» route (stood in for here: no GPU, no ComfyUI).

    .venv\Scripts\python.exe tools\test_graph_from_template.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):   # a Windows console in cp1251 has no «→»: printed as UTF-8, never a crash
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from app import config, graph, graph_api, jobs, projects  # noqa: E402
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


tmp = Path(tempfile.mkdtemp(prefix="test_graph_from_template_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()
config.COMFY_INPUT = tmp / "input"
config.COMFY_INPUT.mkdir()
for i, name in enumerate(("a.png", "b.png", "c.png", "d.png", "e.png", "f.png")):
    Image.new("RGB", (64, 64), (40 * i, 90, 120)).save(config.COMFY_INPUT / name)
cl = AsgiClient(main.app)

ran = []
graph_api.nodes_run = lambda pid, req: (ran.append(pid), {"id": "job1", "status": "queued"})[1]

print("the three photos by role")
r = cl.post("/api/graphs/from-template", {"template": "outfit-place", "aspect": "9:16",
                                           "photos": {"person": "a.png", "outfit": "b.png", "place": "c.png"}})
ok(r.status_code == 200, "answers 200")
pid = r.json()["project"]
g = graph.load(pid)
ph = sorted((n for n in g["nodes"] if n["type"] == "photo"), key=lambda n: n["position"]["y"])
ok(len(ph) == 3 and all(n["data"].get("file") for n in ph), "three photo nodes filled")
ok([n["data"]["title"] for n in ph] == ["Человек", "Одежда", "Место"], "titles in order")
ok(all((projects.folder(pid) / n["data"]["file"]).is_file() for n in ph), "the files are in the project")
pic = next(n for n in g["nodes"] if n["type"] == "picture")
refs = [e["source"] for e in g["edges"] if e["target"] == pic["id"] and e["targetHandle"] == "ref"]
ok(refs == [n["id"] for n in ph], "the picture's refs: person, outfit, place")
faces = [e["source"] for e in g["edges"] if e["targetHandle"] == "faces"]
ok(faces and all(f == ph[0]["id"] for f in faces), "the scenes' faces come from the person")
ok(sum(1 for n in g["nodes"] if n["type"] == "scene") == 2 and any(n["type"] == "output" for n in g["nodes"]), "scenes and the output are there")
ok(graph.clean(g)["edges"].__len__() == len(g["edges"]), "no edge is dropped by clean")
ok(r.json()["job"] is None and not ran, "no shooting unless asked")

print("by title, and shooting at once")
r = cl.post("/api/graphs/from-template", {"template": "outfit-place", "shoot": True,
                                           "photos": {"Человек": "a.png", "одежда": "b.png", "Место": "c.png"}})
ok(r.status_code == 200 and r.json()["job"] == {"id": "job1", "status": "queued"} and ran == [r.json()["project"]], "the run route is called once")

print("two people, each in their own outfit (outfit-two)")
r = cl.post("/api/graphs/from-template", {"template": "outfit-two", "aspect": "16:9", "photos": {
    "Человек 1": "a.png", "Одежда 1": "b.png", "Человек 2": "c.png", "Одежда 2": "d.png", "Место": "e.png"}})
ok(r.status_code == 200, "answers 200")
pid2 = r.json()["project"]
g = graph.load(pid2)
ph = sorted((n for n in g["nodes"] if n["type"] == "photo"), key=lambda n: n["position"]["y"])
ok([n["data"]["title"] for n in ph] == ["Человек 1", "Одежда 1", "Человек 2", "Одежда 2", "Место"] and all(n["data"].get("file") for n in ph),
   "five photo nodes, filled, in order")
pics = [n for n in g["nodes"] if n["type"] == "picture"]
by = {n["data"].get("title"): n["id"] for n in pics}   # the template's ids are made new: by title
d1, d2, k1, k2 = by["Одет 1"], by["Одет 2"], by["Кадр 1"], by["Кадр 2"]
refs_of = lambda k: [e["source"] for e in g["edges"] if e["target"] == k and e["targetHandle"] == "ref"]
ok(refs_of(d1) == [ph[0]["id"], ph[1]["id"]] and refs_of(d2) == [ph[2]["id"], ph[3]["id"]], "each person is dressed on their own: person, their outfit")
ok(refs_of(k1) == refs_of(k2) == [d1, d2, ph[4]["id"]], "the shots: dressed 1, dressed 2, the place")
for sc in (n for n in g["nodes"] if n["type"] == "scene"):
    ok([e["source"] for e in g["edges"] if e["target"] == sc["id"] and e["targetHandle"] == "faces"] == [d1, d2],
       f"«{sc['data']['title']}»: faces = the two dressed people")
ok(graph.clean(g)["edges"].__len__() == len(g["edges"]), "no edge is dropped by clean")
c = graph.Ctx(projects.load(pid2), g)
arts = graph.evaluate(c)
ok([arts[k].state for k in (d1, d2)] == ["todo", "todo"] and len(arts[d1].images) == 2, "the dressing pictures are to draw, two references each")

print("five references: all taken, no warning")
k5 = {"id": "k5", "type": "picture", "position": {"x": 0, "y": 2000}, "data": {"model": "flux2", "seed": 1, "prompt": "x"}}
g["nodes"].append(k5)
g["edges"] += [{"id": f"r5{i}", "source": n["id"], "sourceHandle": "image", "target": "k5", "targetHandle": "ref"} for i, n in enumerate(ph)]
pics = [k5]
arts = graph.evaluate(graph.Ctx(projects.load(pid2), g))
ok(len(arts["k5"].images) == 5 and not arts["k5"].warn, "FLUX.2 Klein gets all five references, no warning")

print("more references than Klein takes")
extra = {"id": "ph6", "type": "photo", "position": {"x": 0, "y": 1600}, "data": {"title": "Ещё", "file": ph[0]["data"]["file"]}}
g["nodes"].append(extra)
g["edges"].append({"id": "ex", "source": "ph6", "sourceHandle": "image", "target": pics[0]["id"], "targetHandle": "ref"})
arts = graph.evaluate(graph.Ctx(projects.load(pid2), g))
a = arts[pics[0]["id"]]
ok(len(a.images) == config.FLUX2_MAX_REFS and a.warn and "лишние (1)" in a.warn, f"the first {config.FLUX2_MAX_REFS} are taken, the node warns: {a.warn}")

print("a picture with three references: the same three (its key as before)")
r = cl.post("/api/graphs/from-template", {"template": "outfit-place", "photos": {"person": "a.png", "outfit": "b.png", "place": "c.png"}})
g3 = graph.load(r.json()["project"])
k3 = next(n for n in g3["nodes"] if n["type"] == "picture")
a3 = graph.evaluate(graph.Ctx(projects.load(r.json()["project"]), g3))[k3["id"]]
ok(len(a3.images) == 3, "three references: all three")

print("outfit builder: a person and separate pieces, empty slots left out")
ran.clear()
r = cl.post("/api/graphs/from-template", {"template": "outfit-builder", "aspect": "9:16", "shoot": True,
                                           "photos": {"Человек": "a.png", "Верх": "b.png", "Обувь": "c.png", "Место": "d.png"}})
ok(r.status_code == 200 and ran == [r.json()["project"]], "the empty «Низ» and «Аксессуар» don't stop shooting")
pid4 = r.json()["project"]
g = graph.load(pid4)
look = next(n for n in g["nodes"] if n["type"] == "picture" and n["data"].get("outfit"))
arts = graph.evaluate(graph.Ctx(projects.load(pid4), g))
a = arts[look["id"]]
ok(a.state == "todo" and len(a.images) == 3, f"«Образ» takes the person, the top and the shoes: {a.state}, {len(a.images)}")
ok("the top from the second image" in a.text and "the shoes from the third image" in a.text and "trousers" not in a.text
   and "studio background" in a.text, "its prompt counts only what is there, a studio background without a place")
empty = [n for n in g["nodes"] if n["type"] == "photo" and not n["data"].get("file")]
ok(len(empty) == 2 and all(arts[n["id"]].state == "empty" for n in empty), "the empty slots are «empty», not errors")
shots = [n for n in g["nodes"] if n["type"] == "picture" and not n["data"].get("outfit")]
ok(all([e["source"] for e in g["edges"] if e["target"] == k["id"] and e["targetHandle"] == "ref"][0] == look["id"] for k in shots),
   "the shots start from the look")
r = cl.post("/api/graphs/from-template", {"template": "outfit-builder", "shoot": True, "photos": {"Верх": "b.png", "Место": "d.png"}})
ok(r.status_code == 400 and "Человек" in str(r.json()), "no person: refused, the person is named")
ok("these 2 pieces: 1) the top from the second image; 2) the shoes from the third image, on the feet" in a.text
   and "not turned into a human" in a.text and "replace their own clothes completely" in a.text,
   "the pieces are counted and placed, a creature stays itself, the old clothes go")

print("the look's own text and a place in it")
look["data"]["prompt"] = "Shirt tucked in"
place = next(n for n in g["nodes"] if n["type"] == "photo" and n["data"].get("title") == "Место")
g["edges"].append({"id": "lp", "source": place["id"], "sourceHandle": "image", "target": look["id"], "targetHandle": "ref"})
a = graph.evaluate(graph.Ctx(projects.load(pid4), g))[look["id"]]
ok("in the place from the fourth image" in a.text and "Shirt tucked in. " in a.text and "studio" not in a.text, "place and own text in the prompt")
look["data"]["prompt"] = ""
first = next(e for e in g["edges"] if e["target"] == look["id"] and e["targetHandle"] == "ref")
g["edges"] = [e for e in g["edges"] if not (e["target"] == look["id"] and e["targetHandle"] == "ref") or e is first]   # only the person
a = graph.evaluate(graph.Ctx(projects.load(pid4), g))[look["id"]]
ok(a.state == "error" and "нет вещей" in (a.error or ""), f"only the person: «no clothes»: {a.error}")

print("what a piece is, by its title")
for title, role in (("Верх", "top"), ("Джинсы", "bottom"), ("Кроссовки", "shoes"), ("Куртка", "jacket"), ("Сумка", "bag"),
                    ("Шляпа", "hat"), ("Платье", "dress"), ("Одежда 2", "dress"), ("Bottom", "bottom"), ("Accessory", "accessory"),
                    ("Место", "place"), ("Что-то", "piece"), ("Аксессуар — круглые тёмные очки", "glasses"),
                    ("Куртка — чёрная кожаная косуха", "jacket"), ("Верх — голубой вязаный кардиган", "top"),
                    ("Костюм — белый комбинезон пилота", "dress"), ("Аксессуар — полосатый шарф", "accessory")):
    ok(graph.outfit_role({"data": {"title": title}})[0] == role, f"«{title}» → {role}")

print("refusals")
n_before = len(list(projects.ROOT.iterdir()))
r = cl.post("/api/graphs/from-template", {"template": "outfit-place", "shoot": True, "photos": {"person": "a.png"}})
ok(r.status_code == 400 and len(list(projects.ROOT.iterdir())) == n_before, "shooting with photos missing: 400, no project left")
r = cl.post("/api/graphs/from-template", {"template": "outfit-place", "photos": {"person": "../x.png"}})
ok(r.status_code == 400, "an unknown file is refused")
r = cl.post("/api/graphs/from-template", {"template": "outfit-place", "photos": {"hat": "a.png"}})
ok(r.status_code == 400, "a key that names no photo node is refused")
r = cl.post("/api/graphs/from-template", {"template": "nope"})
ok(r.status_code == 404, "no such template")
r = cl.post("/api/graphs/from-template", {})
ok(r.status_code == 400, "no template")

print("«Человек, одежда, место»: the clothes replace the person's own (GPU test 2026-12-11: the old black dress showed under the new one)")
for f in (ROOT / "app" / "graph_templates" / "outfit-place.json", ROOT / "app" / "graph_templates" / "en" / "outfit-place.json"):
    t = json.loads(f.read_text(encoding="utf-8"))
    pics = [n for n in t["nodes"] if n["type"] == "picture"]
    ok(len(pics) == 2 and all("replace their own clothes completely" in n["data"]["prompt"] for n in pics), f"{f.parent.name}/{f.name}: both frames say so")

print("FAILED" if failed else "all ok", failed or "")
sys.exit(1 if failed else 0)
