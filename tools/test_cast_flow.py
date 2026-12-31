"""«Состав» and «Сценарий» of the creation flow's stage 3 (app/cast_lib.py, app/flow.py, app/places.py) without a GPU or
an LLM: a hero replaced by a library actor (a COPY with the actor's stamp `actor_v`, the face held by itself), what that
costs before it is made, the frames and shots it makes old on the ribbon; «Обновить из Библиотеки» when the actor
changed since the copy (and only then); «В Библиотеку» - a hero saved as an actor and linked; the refusals. Then a
scene's tokens (who / where / how) edited and the prompt rebuilt by check.plan with no writer, the scene's own text
marked for the writer instead.

    .venv\\Scripts\\python.exe tools\\test_cast_flow.py
"""
from __future__ import annotations

import copy
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from app import actors, cast_lib, config, flow, places, projects, render  # noqa: E402
from app.planner import check  # noqa: E402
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


tmp = Path(tempfile.mkdtemp(prefix="test_cast_flow_"))
config.DATA_DIR = tmp   # the library and the projects go into a temp folder, never into the studio's
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()
cl = AsgiClient(main.app)


def png(path: Path, size=(320, 480), color=(120, 60, 60)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


def make_actor(fields: dict, pics=("photo", "face")) -> str:
    a = actors.save(fields)
    for k, w in enumerate(pics):
        actors.put_image(a["id"], w, png(tmp / "src" / f"{a['id']}_{w}.png", (512, 512), (40 * k + 10, 90, 120)))
    return a["id"]


VERA = make_actor({"name": "Вера", "look_en": "a 26-year-old woman with long straight black hair", "look_ru": "девушка с чёрными волосами",
                   "outfit_en": "a red raincoat", "outfit_ru": "красный плащ", "kind": "person"})
ARTEM = make_actor({"name": "Артём", "look_en": "a man of about 30 with short dark hair", "kind": "person"}, pics=("photo",))
NOPIC = make_actor({"name": "Без фото", "look_en": "a tall woman"}, pics=())

PLACE = "place_aa_1.png"


def make(mode="one") -> dict:
    """A shot story of three scenes: one drawn hero, scene 1 from a drawn frame with her in a drawn place, 2-3 go on."""
    proj = projects.create({"aspect": "16:9", "quality": "draft", "video_model": "h3", "output": {"size": "1080p"}})
    pid = proj["id"]
    for f in ("cast_a.png", PLACE, "frame_s0_5.png"):
        png(projects.folder(pid) / f)
    scenes = [{"index": 0, "id": "s0", "kind": "new", "beats_en": ["She walks along the shore toward the camera."], "ru": "идёт по берегу",
               "place": "aa", "place_en": "a sandy beach at sunset", "camera": "track_side", "framing": "wide", "seed": 1,
               "start_photo": "frame_s0_5.png", "frame": {"seed": 5, "face": 0.6, "ok": True, "place": PLACE}},
              {"index": 1, "id": "s1", "kind": "continue", "beats_en": ["She stops and looks at the sea."], "ru": "останавливается", "seed": 2},
              {"index": 2, "id": "s2", "kind": "continue", "beats_en": ["She smiles."], "ru": "улыбается", "seed": 3}]
    plan = {"mode": mode, "seconds": 15, "scenes": scenes, "style_en": "Cinematic.", "audio_en": "Waves.",
            "cast": [{"name": "Марина", "kind": "person", "gender": "female", "age": 28, "en": "a woman with red hair", "outfit_en": "a blue dress",
                      "ru": "женщина с рыжими волосами", "outfit_ru": "голубое платье", "photo": "cast_a.png", "drawn": True,
                      "voice": {"file": "v.wav", "name": "голос"}}],
            "places": [{"id": "aa", "name_ru": "Пляж", "en": "a sandy beach at sunset", "photo": PLACE, "drawn": True},
                       {"id": "bb", "name_ru": "Кафе", "en": "a small cafe with wooden tables", "photo": PLACE, "drawn": True}]}
    proj["plan"] = check.plan(plan)
    proj["renders"] = {"draft": {"complete": True, "video": "video_draft.mp4", "duration": 15.4, "out_tag": "1080p",
                                 "shots": [{"id": f"s{i}", "file": f"scenes/k{i}.mp4"} for i in range(3)]}}
    return projects.save(proj)


def preview(proj: dict, quality=None) -> dict:
    """The cache as a stand-in: shot while hero 1 is the drawn one as made (her picture and words)."""
    q = quality or proj["settings"].get("quality") or "draft"
    plan = proj["plan"]
    c = plan["cast"][0]
    same = c.get("photo") == "cast_a.png" and "red hair" in (c.get("en") or "") and q == "draft"
    st = ["cached" if same else "shoot" for _ in plan["scenes"]]
    return {"quality": q, "ids": [s["id"] for s in plan["scenes"]], "scenes": st,
            "takes": [[{"seed": s["seed"], "cached": x == "cached"}] for s, x in zip(plan["scenes"], st)],
            "to_shoot": st.count("shoot"), "seconds": 120 * st.count("shoot") + 30, "per_scene": 120, "remix": False, "reedit": False, "refinish": False}


render.preview = preview


def steps(pid: str) -> dict:
    return {x["id"]: x for x in cl.get(f"/api/projects/{pid}/flow").json()["steps"]}


def replace() -> str:
    print("«Заменить актёра»: a copy of the library actor")
    p = make()
    pid = p["id"]
    s = steps(pid)
    ok([s[k]["state"] for k in flow.STEPS] == ["done"] * 6 and s["cast"]["linked"] == [] and s["cast"]["newer"] == [],
       "before: every step done, nobody from the Library")
    before = projects.load(pid)
    c = cl.post(f"/api/projects/{pid}/flow/cost", {"actor": {"cast": 0, "id": VERA}}).json()
    ok(c["reshoot"] == [1, 2, 3] and c["frames"] == [1] and c["montage"] and not c["nothing"] and c["seconds"] > 0,
       f"the cost first: 3 scenes, 1 frame, the montage ({c})")
    ok(projects.load(pid)["plan"] == before["plan"] and not (projects.folder(pid) / f"{VERA}.png").exists(), "... nothing saved, no file copied")

    r = cl.post(f"/api/projects/{pid}/cast/0/actor", {"actor": VERA})
    ok(r.status_code == 200, f"replaced ({r.status_code})")
    p = projects.load(pid)
    h = p["plan"]["cast"][0]
    ok(h["actor"] == VERA and h["from_actor"] and h["name"] == "Вера" and h["en"].startswith("a 26-year-old") and h["outfit_en"] == "a red raincoat",
       "the hero is the actor: name, look, outfit, from_actor")
    ok(h["actor_v"] == actors.stamp(VERA) and len(h["actor_v"]) == 12, "... with the actor's stamp at the copy")
    ok((projects.folder(pid) / h["photo"]).exists() and (projects.folder(pid) / h["face"]).exists() and "voice" not in h,
       "... the pictures copied into the project, the old hero's voice not taken")
    ok(p["plan"]["ref_photo"] is True and p["plan"]["ref_all"] is True, "«Держать лицо» on by itself (ref_photo + ref_all)")
    ok(p["plan"]["scenes"][0]["frame"].get("hero_stale") is True, "the frame drawn with the hero before: marked old")
    s = steps(pid)
    ok(s["cast"]["state"] == "done" and s["frames"]["state"] == "stale" and s["shoot"]["state"] == "stale" and s["edit"]["state"] == "stale",
       f"the ribbon: Состав done, Кадры / Съёмка / Монтаж «устарело» ({[s[k]['state'] for k in flow.STEPS]})")
    ok(s["cast"]["linked"] == [0] and s["cast"]["newer"] == [], "linked to the Library, nothing newer there")
    ok(p["plan"]["scenes"][0]["prompt"] != before["plan"]["scenes"][0]["prompt"] and "red raincoat" in p["plan"]["scenes"][0]["prompt"],
       "the prompts carry the new hero's look (check.plan, no writer)")

    print("the refusals")
    st = lambda r: r.status_code  # noqa: E731
    ok(st(cl.post(f"/api/projects/{pid}/cast/1/actor", {"actor": ARTEM})) == 400, "a second hero in a one-hero video: refused")
    ok(st(cl.post(f"/api/projects/{pid}/cast/5/actor", {"actor": ARTEM})) == 404, "no such hero: 404")
    ok(st(cl.post(f"/api/projects/{pid}/cast/0/actor", {"actor": NOPIC})) == 400, "an actor without a picture: refused")
    ok(st(cl.post(f"/api/projects/{pid}/cast/0/actor", {"actor": "actor-nobody"})) == 400, "an unknown actor: refused")
    p2 = make("several")
    cl.post(f"/api/projects/{p2['id']}/cast/0/actor", {"actor": VERA})
    ok(st(cl.post(f"/api/projects/{p2['id']}/cast/1/actor", {"actor": VERA})) == 400, "the same actor as a second hero: refused")
    r = cl.post(f"/api/projects/{p2['id']}/cast/1/actor", {"actor": ARTEM})
    ok(r.status_code == 200 and [x["name"] for x in projects.load(p2["id"])["plan"]["cast"]] == ["Вера", "Артём"], "a several-people video: a hero added from the Library")
    ok(st(cl.post(f"/api/projects/{pid}/cast/0/library", {})) == 400, "«В Библиотеку» for a hero already there: refused")
    return pid


def refresh(pid: str) -> None:
    print("«Обновить из Библиотеки»: only when the actor changed since the copy")
    ok(cl.post(f"/api/projects/{pid}/flow/cost", {"refresh": 0}).json()["nothing"], "the actor as copied: an update costs nothing")
    a = actors.get(VERA)
    actors.save({**a, "tries": [{"file": "x.png", "look": "anime"}]})
    ok(steps(pid)["cast"]["newer"] == [], "tries in the Library change nothing a copy takes")
    actors.save({**actors.get(VERA), "outfit_en": "a yellow raincoat", "outfit_ru": "жёлтый плащ"})
    ok(steps(pid)["cast"]["newer"] == [0], "the actor's outfit edited in the Library: the hero is marked «в Библиотеке новее»")
    ok(projects.load(pid)["plan"]["cast"][0]["outfit_en"] == "a red raincoat", "... the project's copy unchanged by itself")
    p = projects.load(pid)
    p["plan"]["cast"][0]["voice"] = {"file": "v2.wav", "name": "мой голос"}
    p["plan"]["scenes"][0]["frame"].pop("hero_stale", None)
    projects.save(p)
    c = cl.post(f"/api/projects/{pid}/flow/cost", {"refresh": 0}).json()
    ok(c["frames"] == [1] and not c["nothing"], f"the cost of the update: the frame goes old ({c})")
    actors.put_image(VERA, "face", png(tmp / "src" / "vera_face2.png", (512, 512), (200, 10, 10)))
    r = cl.post(f"/api/projects/{pid}/cast/0/refresh")
    ok(r.status_code == 200, f"updated ({r.status_code})")
    h = projects.load(pid)["plan"]["cast"][0]
    ok(h["outfit_en"] == "a yellow raincoat" and h["actor_v"] == actors.stamp(VERA), "the new words and the new stamp")
    ok(h["face"] != f"{VERA}_face.png" and (projects.folder(pid) / h["face"]).exists() and (projects.folder(pid) / f"{VERA}_face.png").exists(),
       "a fresh copy of the pictures beside the older one (a job may read it)")
    ok(h["voice"]["file"] == "v2.wav", "the hero's voice sample stays")
    ok(projects.load(pid)["plan"]["scenes"][0]["frame"].get("hero_stale") is True and steps(pid)["frames"]["state"] == "stale",
       "the ribbon: the frame «устарел» after an update through the Library")
    ok(steps(pid)["cast"]["newer"] == [], "nothing newer any more")
    p = make()
    ok(cl.post(f"/api/projects/{p['id']}/cast/0/refresh").status_code == 400, "a hero not from the Library: no update")


def to_library() -> None:
    print("«В Библиотеку»: a hero saved as an actor in one click, and linked")
    p = make()
    pid = p["id"]
    n = len(actors.list_all())
    r = cl.post(f"/api/projects/{pid}/cast/0/library", {})
    ok(r.status_code == 200, f"saved ({r.status_code})")
    a = r.json()["actor"]
    ok(len(actors.list_all()) == n + 1 and a["name"] == "Марина" and a["look_en"] == p["plan"]["cast"][0]["en"] and a["outfit_en"] == "a blue dress",
       "a new actor: the name, the look, the outfit")
    ok("photo" in actors.public(actors.get(a["id"]))["images"], "... the hero's picture is the actor's photo")
    h = projects.load(pid)["plan"]["cast"][0]
    ok(h["actor"] == a["id"] and h["actor_v"] == actors.stamp(a["id"]) and not h.get("from_actor") and h["photo"] == "cast_a.png",
       "the hero linked to it (the copy as it was, no reshoot)")
    s = steps(pid)
    ok(s["cast"]["linked"] == [0] and s["cast"]["newer"] == [] and s["shoot"]["state"] == "done", "the ribbon: linked, nothing old")
    ok(cl.post(f"/api/projects/{pid}/cast/0/library", {}).status_code == 400, "a second time: refused (it is there)")
    actors.delete(a["id"])
    ok(steps(pid)["cast"]["linked"] == [], "the actor deleted from the Library: a plain hero again")


def tokens() -> None:
    print("a scene's tokens: the prompt rebuilt with no writer")
    p = make()
    plan = copy.deepcopy(p["plan"])
    s0 = plan["scenes"][0]
    was = s0["prompt"]
    s0["camera"], s0["framing"] = "push_in", "close"
    plan = check.plan(plan)
    s0 = plan["scenes"][0]
    ok("slow push-in" in s0["prompt"] and "smooth tracking shot" not in s0["prompt"] and s0["prompt"] != was, "«Как снято»: the camera in the prompt")
    ok("close-up" in s0["prompt"].lower(), "... the framing in the prompt")
    ok(not s0.get("ru_dirty"), "... the scene's own text untouched: nothing for the writer")
    places.assign(plan, s0, "bb", words=True)
    plan = check.plan(plan)
    s0 = plan["scenes"][0]
    ok(s0["place"] == "bb" and "small cafe" in s0["prompt"] and "sandy beach" not in s0["prompt"], "«Где»: the place and its words in the prompt")
    ok("small cafe" in plan["scenes"][1]["prompt"], "... the continuation goes on in the same place")
    places.assign(plan, plan["scenes"][1], "aa", words=True)
    ok("place" not in plan["scenes"][1], "a continuation takes no place of its own")
    keep = plan["scenes"][0]["place_en"]
    places.assign(plan, plan["scenes"][0], "bb", words=True)
    ok(plan["scenes"][0]["place_en"] == keep, "the same place again: the scene's own words stay")
    plan["scenes"][0]["who"] = []
    plan = check.plan(plan)
    ok("red hair" not in plan["scenes"][0]["prompt"], "«Кто»: nobody - the hero's look leaves the prompt (one-hero video)")
    plan["scenes"][0]["who"] = [1]
    plan = check.plan(plan)
    ok("red hair" in plan["scenes"][0]["prompt"], "... the hero back: her look back")
    r = cl.put(f"/api/projects/{p['id']}/scenes/0/place", {"place": "bb", "words": True})
    ok(r.status_code == 200 and "small cafe" in projects.load(p["id"])["plan"]["scenes"][0]["prompt"], "PUT /scenes/0/place with words: the prompt follows")


try:
    pid = replace()
    refresh(pid)
    to_library()
    tokens()
finally:
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

print("\nALL OK" if not failed else f"\n{failed} FAILED")
sys.exit(1 if failed else 0)
