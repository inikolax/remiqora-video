"""The video's own screen as the six steps (stage 2 of the creation flow, app/flow.py): every step's state - done, not
yet, out of date («устарело»), waiting for you, not needed - and its facts; the frames made old by a new portrait
(hero._set_photo) or a redrawn place, the shots old by their key or their first frame, the montage after them; the
step the autopilot waits at; «Останавливаться» stored for the next «Продолжить»; and what an edit costs before it is
made (the scenes shot again, the frames left old, the montage, the minutes). The shot cache is a stand-in (render.preview
by the project's own settings): no GPU, no LLM, no files.

    .venv\\Scripts\\python.exe tools\\test_project_flow.py
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from app import autopilot as ap, flow, hero, projects, render  # noqa: E402
from fastapi import HTTPException  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


PLACE = "place_aa_1.png"


def make() -> dict:
    """A finished story of three scenes: one hero with a portrait, one place drawn, scene 1 from a drawn frame in that
    place, scenes 2-3 continuing it, all shot at the draft and assembled."""
    scenes = [{"index": 0, "id": "s0", "kind": "new", "beats_en": ["She walks."], "faces": [1], "place": "aa", "seed": 1,
               "start_photo": "frame_s0_5.png", "frame": {"seed": 5, "face": 0.6, "ok": True, "place": PLACE}},
              {"index": 1, "id": "s1", "kind": "continue", "beats_en": ["She stops."], "faces": [1], "seed": 2},
              {"index": 2, "id": "s2", "kind": "continue", "beats_en": ["She smiles."], "faces": [1], "seed": 3}]
    plan = {"mode": "one", "seconds": 15, "scenes": scenes,
            "cast": [{"name": "Марина", "kind": "person", "en": "a woman", "photo": "cast_a.png", "drawn": True,
                      "tries": [{"file": "cast_a.png", "seed": 7, "faces": 1}, {"file": "cast_b.png", "seed": 8, "faces": 1}]}],
            "places": [{"id": "aa", "name_ru": "Пляж", "en": "a beach", "photo": PLACE, "drawn": True}]}
    return {"id": "tpflow", "name": "t", "settings": {"aspect": "16:9", "quality": "draft", "video_model": "h3", "output": {"size": "1080p"}},
            "plan": plan, "renders": {"draft": {"complete": True, "video": "video_draft.mp4", "video_up": "video_draft_1080p.mp4", "duration": 15.4,
                                                 "out_tag": "1080p", "shots": [{"id": f"s{i}", "file": f"scenes/k{i}.mp4"} for i in range(3)]}}}


def preview(proj: dict, quality=None) -> dict:
    """The cache as a stand-in: a scene is shot when the project is as it was made (16:9, H3, the first portrait) and its
    own `shoot` mark is not set; the montage, the music and the output as they were."""
    q = quality or proj["settings"].get("quality") or "draft"
    plan = proj["plan"]
    same = (proj["settings"].get("aspect") == "16:9" and proj["settings"].get("video_model") == "h3"
            and plan["cast"][0].get("photo") == "cast_a.png" and q == "draft")
    st = ["cached" if same and not s.get("shoot") else "shoot" for s in plan["scenes"]]
    return {"quality": q, "ids": [s["id"] for s in plan["scenes"]], "scenes": st, "takes": [[{"seed": s["seed"], "cached": x == "cached"}] for s, x in zip(plan["scenes"], st)],
            "to_shoot": st.count("shoot"), "seconds": 120 * st.count("shoot") + 30, "per_scene": 120, "remix": False, "reedit": False, "refinish": False}


def steps(proj: dict) -> dict:
    return {x["id"]: x for x in flow.state(proj)["steps"]}


def states() -> None:
    print("the six steps' states")
    p = make()
    s = steps(p)
    ok([s[k]["state"] for k in flow.STEPS] == ["done"] * 6, f"a finished video: every step done ({[s[k]['state'] for k in flow.STEPS]})")
    ok(s["script"]["scenes"] == 3 and s["cast"]["names"] == ["Марина"] and s["frames"]["n"] == 1 and s["shoot"]["shot"] == 3 and s["edit"]["out"] == "1080p",
       "... the facts: 3 scenes, the hero's name, one frame to draw, 3 shot, 1080p")
    ok(list(flow.STEPS) == [st for st, _ in ap.FLOW], "the steps are the autopilot's six, in order")

    p = make()
    p["plan"]["scenes"][2]["beats_en"] = []
    p["renders"] = {}
    s = steps(p)
    ok(s["script"]["state"] == "todo" and s["script"]["written"] == 2, "a scene not written: «Сценарий» not yet (2 of 3)")
    ok(s["edit"]["state"] == "todo", "nothing assembled: «Монтаж» not yet")

    p = make()
    p["plan"]["mode"] = "none"
    p["plan"]["places"] = []
    for x in p["plan"]["scenes"]:
        x.pop("start_photo", None), x.pop("frame", None)
    s = steps(p)
    ok(s["cast"]["state"] == "off" and s["places"]["state"] == "off", "nobody in the frame, no places: «Состав» and «Места» not needed")

    p = make()
    for x in p["plan"]["scenes"]:
        x.pop("start_photo", None), x.pop("frame", None)
    ok(steps(p)["frames"]["state"] == "off", "shot from the text, no frame drawn: «Кадры» not needed")
    p["renders"] = {}
    p["plan"]["scenes"] = [{**x, "shoot": True} for x in p["plan"]["scenes"]]
    ok(steps(p)["frames"]["state"] == "todo", "... nothing shot yet: the frame still to draw")


def stale() -> None:
    print("«устарело»")
    p = make()
    p["plan"]["places"][0]["photo"] = "place_aa_2.png"   # the place drawn again
    s = steps(p)
    ok(s["frames"]["state"] == "stale" and s["frames"]["stale_at"] == [0], "the place redrawn: its frame is old")
    ok(s["shoot"]["state"] == "stale" and s["shoot"]["stale"] == 3, "... the scene from it and the two continuing it are old shots")
    ok(s["edit"]["state"] == "stale", "... and the assembled video")

    p = make()
    hero._set_photo(p["plan"], 0, "cast_b.png")   # another portrait approved
    ok(p["plan"]["scenes"][0]["frame"].get("hero_stale") is True, "a new portrait marks the frames drawn with the one before")
    s = steps(p)
    ok(s["frames"]["state"] == "stale" and s["shoot"]["state"] == "stale" and s["shoot"]["stale"] == 3, "... «Кадры» and «Съёмка» old")
    p["plan"]["scenes"][0]["frame"] = {"seed": 9, "face": 0.7, "ok": True, "place": PLACE}   # drawn again (draw_many replaces `frame`)
    ok(steps(p)["frames"]["state"] == "done", "... drawn again: the frame is as it should be")

    p = make()
    p["plan"]["scenes"][1]["shoot"] = True   # its key is not in the cache any more (its text changed)
    s = steps(p)
    ok(s["shoot"]["state"] == "stale" and s["shoot"]["stale_at"] == [1] and s["shoot"]["shot"] == 2, "a shot scene edited: one old shot, two as they are")
    ok(s["edit"]["state"] == "stale", "... the video is assembled again")

    p = make()
    p["renders"] = {}
    p["plan"]["scenes"][1]["shoot"] = True
    s = steps(p)
    ok(s["shoot"]["state"] == "todo" and s["shoot"]["stale"] == 0, "a scene never shot is not old - just not yet")

    p = make()
    p["plan"]["places"][0]["stale"] = True
    p["plan"]["cast"][0]["photo_stale"] = True
    s = steps(p)
    ok(s["places"]["state"] == "stale" and s["cast"]["state"] == "stale", "a place's or a hero's words changed after their picture: old")

    p = make()
    p["plan"]["scenes"][0]["frame"]["ok"] = False
    ok(steps(p)["frames"]["state"] == "done", "a frame not like the hero is not old (its own note, not the ribbon's)")


def waits() -> None:
    print("the step the autopilot waits at, «Останавливаться»")
    p = make()
    p["autopilot"] = {"req": {"stops": "every"}, "stage": "places", "paused": True, "stopped": True, "done": ["write", "hero"]}
    st = flow.state(p)
    ok(st["wait"] == "places" and steps(p)["places"]["state"] == "wait" and st["paused"] and st["stops"] == "every",
       "«на каждом шаге», paused before the places: «Места» waits for you")
    p["autopilot"] = {"req": {"stops": "key"}, "stage": "trial", "ask": {"kind": "trial"}}
    ok(flow.state(p)["wait"] == "shoot" and flow.state(p)["stage"] == "storyboard", "an older project asked about its trial scene: the storyboard waits")
    p["autopilot"] = {"req": {"stops": "key"}, "stage": "hero", "ask": {"kind": "hero"}}
    ok(flow.state(p)["wait"] == "cast", "the hero's pick asked: «Состав» waits")
    p["autopilot"] = {"req": {"stops": "every"}, "stage": "frames", "paused": True, "error": "boom"}
    ok(flow.state(p)["wait"] is None and flow.state(p)["error"] == "boom", "an error is not a wait: «Продолжить» with its reason")
    p["autopilot"] = {"req": {"ask": False}, "finished": True}
    ok(flow.state(p)["stops"] == "never" and not flow.state(p)["wait"], "an older request (ask false): never; finished - nothing waits")
    p["autopilot"] = {"req": {"what": "story"}}
    ok(flow.state(p)["stops"] == "never", "saved before ask and stops: never, as «Продолжить» reads it")
    ok(flow.state(make())["auto"] is False and flow.state(make())["stops"] is None, "not made by «Сделать ролик»: no level to keep")

    proj = projects.create({"idea": "x", "seconds": 10, "mode": "one", "aspect": "16:9", "video_model": "h3", "quality": "draft"})
    try:
        try:
            flow.set_stops(proj["id"], flow.Stops(stops="every"))
            ok(False, "a project not made by the autopilot: refused")
        except HTTPException as e:
            ok(e.status_code == 400, "a project not made by the autopilot: refused")
        req = ap.Autopilot(idea="Лето, море", stops="key").model_dump()
        proj["autopilot"] = {"req": req, "done": ["write"], "stage": "hero", "stopped": True, "paused": True}
        projects.save(proj)
        out = flow.set_stops(proj["id"], flow.Stops(stops="every"))
        saved = projects.load(proj["id"])["autopilot"]["req"]
        ok(out["stops"] == "every" and saved["stops"] == "every" and saved["ask"] is True and ap.Autopilot(**saved).stops == "every",
           "«на каждом шаге» chosen on the screen: the next «Продолжить» goes with it")
        flow.set_stops(proj["id"], flow.Stops(stops="never"))
        ok(projects.load(proj["id"])["autopilot"]["req"]["ask"] is False, "... never: ask false too, for the stages that read it")
        try:
            flow.set_stops(proj["id"], flow.Stops(stops="often"))
            ok(False, "an unknown level: refused")
        except HTTPException as e:
            ok(e.status_code == 400, "an unknown level: refused")
    finally:
        projects.remove(proj["id"])


def costs() -> None:
    print("what an edit costs, before it is made")
    p = make()
    c = flow.cost(p, flow.Edit(settings={"aspect": "9:16"}))
    ok(c["reshoot"] == [1, 2, 3] and c["montage"] and c["seconds"] > 0 and not c["nothing"], f"another format: every scene shot again, the montage too ({c})")
    ok(p["settings"]["aspect"] == "16:9", "... the project itself is not touched")
    c = flow.cost(p, flow.Edit(settings={"video_model": "ltx25"}))
    ok(c["reshoot"] == [1, 2, 3], "another model: every scene shot again")
    c = flow.cost(p, flow.Edit(settings={"quality": "final"}))
    ok(c["nothing"] and c["reshoot"] == [], "another quality: its own shots, nothing becomes old")
    c = flow.cost(p, flow.Edit(pick={"cast": 0, "file": "cast_b.png"}))
    ok(c["frames"] == [1] and c["reshoot"] == [1, 2, 3] and c["montage"], f"another portrait: the frame with the hero old, the scenes shot again ({c})")
    ok(p["plan"]["cast"][0]["photo"] == "cast_a.png" and not p["plan"]["scenes"][0]["frame"].get("hero_stale"), "... the project itself is not touched")
    try:
        flow.cost(p, flow.Edit(pick={"cast": 0, "file": "nope.png"}))
        ok(False, "a try that is not there: refused")
    except HTTPException as e:
        ok(e.status_code == 404, "a try that is not there: refused")
    try:
        flow.cost(p, flow.Edit(settings={"aspect": "2:1"}))
        ok(False, "an unknown format: refused")
    except HTTPException as e:
        ok(e.status_code == 400, "an unknown format: refused")
    q = make()
    q["plan"]["scenes"] = []
    ok(flow.cost(q, flow.Edit(settings={"aspect": "9:16"}))["nothing"], "no storyboard: nothing to cost")
    q = copy.deepcopy(p)
    q["renders"] = {}
    c = flow.cost(q, flow.Edit(settings={"aspect": "9:16"}))
    ok(not c["montage"], "nothing assembled yet: no montage to build again")


if __name__ == "__main__":
    real = render.preview
    render.preview = preview
    try:
        states()
        stale()
        waits()
        costs()
    finally:
        render.preview = real
    print(f"\n{'FAILED: ' + str(failed) if failed else 'all ok'}")
    sys.exit(1 if failed else 0)
