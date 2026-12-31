"""The item library (app/items.py, items_api.py) without a GPU: the store round-trip, the routes (list / kinds / create /
update / delete / photo / draw-photo), the drawing job with a stand-in picture.generate, role() for every kind and the
graph node's data.

    .venv\\Scripts\\python.exe tools\\test_items.py
"""
from __future__ import annotations

import asyncio
import io
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import app.main as main  # noqa: E402 - the routes, as the server has them
from app import config, items, items_api, jobs, picture  # noqa: E402
from PIL import Image  # noqa: E402
from test_looks import AsgiClient  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


def status(fn, *args, **kw):
    try:
        asyncio.run(fn(*args, **kw)) if asyncio.iscoroutinefunction(fn) else fn(*args, **kw)
        return 200
    except Exception as e:  # HTTPException
        return getattr(e, "status_code", 500)


tmp = Path(tempfile.mkdtemp(prefix="test_items_"))
config.DATA_DIR = tmp   # the library goes into a temp folder, never into the studio's data/


def png(path: Path, size=(320, 200), color=(120, 60, 60)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


print("store")
a = items.save({"name": "Красная куртка", "kind": "jacket", "desc_en": "a red leather jacket", "desc_ru": "красная кожаная куртка", "junk": 1})
ok(a["id"].startswith("item-") and a["created"] and a["kind"] == "jacket" and "junk" not in a, "create: id, created, kind, unknown field dropped")
ok(items.exists(a["id"]) and not items.exists("item-nope") and not items.exists("../x"), "exists")
b = items.save({"id": a["id"], "desc_en": "a black jacket"})
ok(b["desc_en"] == "a black jacket" and b["name"] == "Красная куртка" and b["created"] == a["created"], "update keeps the other fields")
ok(items.save({"name": "x", "kind": "zzz"})["kind"] == "prop", "an unknown kind becomes prop")
ok(items.public(b)["images"] == {} and items.public(b)["group"] == "clothes", "public: no photo yet, group")
png(items.folder(a["id"]) / "src.png")
items.put_image(a["id"], items.folder(a["id"]) / "src.png")
ok("photo" in items.public(items.get(a["id"]))["images"] and items.image_path(a["id"]).exists(), "put_image: photo.png and its age")
ok([x["name"] for x in items.list_all()] == ["x", "Красная куртка"], "list_all sorted by name")
try:
    items.folder("../evil")
    ok(False, "a bad id is refused")
except KeyError:
    ok(True, "a bad id is refused")
items.delete(items.save({"name": "tmp"})["id"])
ok(len(items.list_all()) == 2, "delete")

print("kinds, role, node_data")
ok(list(items.KINDS) == ["top", "bottom", "dress", "jacket", "shoes", "hat", "glasses", "bag", "accessory", "prop"], "the kinds' order")
ok(all(k["ru"] and k["en"] and k["group"] in items.GROUPS for k in items.kinds_list()), "every kind has ru, en and a group")
ok(all(items.role(k) == k for k in items.KINDS if k != "prop") and items.role("prop") == "" and items.role("zzz") == "", "role: the kind for clothes, empty for a prop")
from app import graph  # noqa: E402
ok(all(items.role(k) in {r[0] for r in graph.OUTFIT_ROLES} for k in items.KINDS if k != "prop"), "every clothes role is a graph.OUTFIT_ROLES role")
nd = items.node_data({"item": a["id"], "x": 1})
ok(nd["title"] == "Красная куртка" and nd["kind"] == "jacket" and nd["desc_en"] == "a black jacket" and nd["photo"] == str(items.image_path(a["id"])) and nd["x"] == 1, "node_data: title, kind, desc_en, photo path")
ok(items.node_data({"item": "item-gone", "y": 2}) == {"item": "item-gone", "y": 2} and items.node_data({"y": 3}) == {"y": 3}, "node_data: a deleted or empty item leaves the node as it is")
nophoto = items.save({"name": "Без фото", "kind": "prop"})
ok(items.node_data({"item": nophoto["id"]})["photo"] is None, "node_data: no photo -> None")
ok("the whole object visible" in items.photo_prompt({"kind": "prop", "desc_en": "a guitar."}) and "the whole piece visible" in items.photo_prompt({"kind": "top", "desc_en": "a shirt"}), "photo prompt: object / piece")

print("the API")
cl = AsgiClient(main.app)
r = cl.get("/api/items").json()
ok(len(r["items"]) == 3 and [k["id"] for k in r["kinds"]] == list(items.KINDS) and r["kinds"][0]["group"] == "clothes", "GET /api/items: items + kinds")
ok(cl.post("/api/items", json={"name": "  "}).status_code == 400, "create without a name: 400")
c = cl.post("/api/items", json={"name": "Гитара", "kind": "prop", "desc_en": "an acoustic guitar"}).json()
ok(c["id"].startswith("item-") and c["group"] == "props", "POST /api/items")
ok(cl.put(f"/api/items/{c['id']}", json={"name": "Гитара 2", "kind": "prop", "desc_en": "an old guitar"}).json()["name"] == "Гитара 2", "PUT /api/items/{id}")
ok(cl.put("/api/items/item-nope", json={"name": "x"}).status_code == 404, "PUT unknown: 404")
ok(cl.delete("/api/items/item-nope").status_code == 404, "DELETE unknown: 404")
ok(cl.get(f"/api/items/{c['id']}/image").status_code == 404 and cl.get("/api/items/item-nope/image").status_code == 404, "image: 404 without a photo / unknown")
ok(cl.get(f"/api/items/{a['id']}/image").status_code == 200, "image: 200 with a photo")


class Upload:
    def __init__(self, name: str, data: bytes):
        self.filename, self._f = name, io.BytesIO(data)

    async def read(self, n):
        return self._f.read(n)


buf = io.BytesIO()
Image.new("RGB", (64, 48), (10, 200, 30)).save(buf, "PNG")
res = asyncio.run(items_api.item_photo(c["id"], Upload("g.png", buf.getvalue())))
ok("photo" in res["images"] and Image.open(items.image_path(c["id"])).size == (64, 48), "photo upload: a small PNG becomes photo.png")
ok(status(items_api.item_photo, c["id"], Upload("g.txt", b"abc")) == 400, "photo upload: not a picture extension: 400")
ok(status(items_api.item_photo, c["id"], Upload("g.png", b"not a png")) == 400, "photo upload: unreadable picture: 400")
ok(status(items_api.item_photo, "item-nope", Upload("g.png", b"x")) == 404, "photo upload: unknown item: 404")
old_cap = items_api.MAX_UPLOAD
items_api.MAX_UPLOAD = 10
ok(status(items_api.item_photo, c["id"], Upload("g.png", buf.getvalue())) == 400, "photo upload: over the cap: 400")
items_api.MAX_UPLOAD = old_cap

print("drawing")
picture.problem = lambda: None   # Krea 2's files are not on a test machine
drawn: list = []


async def fake_generate(job, prompt, seed, w, h, dest, loras=(), pick=None):
    drawn.append((prompt, w, h))
    png(Path(dest), (w // 16, h // 16), (200, 200, 200))
    return []


picture.generate = fake_generate
nodesc = items.save({"name": "Пустой"})
ok(status(items_api.item_draw_photo, nodesc["id"]) == 400, "draw-photo without an English description: 400")
ok(status(items_api.item_draw_photo, "item-nope") == 404, "draw-photo unknown: 404")
JOB = jobs.submit_task("item_photo", {"item": nodesc["id"]}, lambda job: asyncio.sleep(0), estimate=1)
ok(status(items_api.item_photo, nodesc["id"], Upload("g.png", buf.getvalue())) == 409 and status(items_api.item_delete, nodesc["id"]) == 409, "photo and delete while a job of the item is queued: 409")
JOB.status = "done"
items.save({"id": nodesc["id"], "desc_en": "a white mug", "kind": "prop"})
job = items_api.item_draw_photo(nodesc["id"])
ok(job["kind"] == "item_photo" and job["params"]["item"] == nodesc["id"], "draw-photo submits an item_photo job")
ok(status(items_api.item_draw_photo, nodesc["id"]) == 409, "a second draw-photo while it is queued: 409")
res = asyncio.run(items.draw_photo(jobs.Job(id="fake", params={}, kind="item_photo"), nodesc["id"], seed=7))
ok(drawn and drawn[-1][0].startswith("Product photo of a white mug") and drawn[-1][1:] == (1024, 1024), "the prompt and the 1024x1024 size")
ok("photo" in res["images"] and items.image_path(nodesc["id"]).exists(), "the drawn photo is the item's photo")
items.save({"id": nodesc["id"], "desc_en": ""})
try:
    asyncio.run(items.draw_photo(jobs.Job(id="fake2", params={}, kind="item_photo"), nodesc["id"]))
    ok(False, "the job refuses an empty description")
except Exception as e:
    ok(type(e).__name__ == "EngineError", "the job refuses an empty description")

ok(cl.delete(f"/api/items/{c['id']}").status_code == 200 and not items.exists(c["id"]), "DELETE removes the item")

print("all ok" if not failed else f"{failed} FAILED")
sys.exit(1 if failed else 0)
