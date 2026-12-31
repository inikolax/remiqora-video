"""A first frame drawn by the scene's camera settings, without a GPU: which storyboard
scenes «Снять ролик» draws it for (frames.cam_due: a shot size picked by hand or a lens, no first picture, not a
continuation, not switched off), when it is drawn again (cam_sig), the frame's marks, the video prompt that holds its
shot size in each model's words (H3, LTX, WAN; none for a pull-back) without the place's words, the «Деталь» macro
prompt, the preview's time and the canvas scene's frame (graph.cam_frame_of, its key and the words after it); a macro says
whose hand shows (hands_words: skin and sleeve from the people's looks, both paths); a canvas scene with a camera frame
is shot from the frame alone, no Ref2VA of its «лица» (as the storyboard's uses_refs).

    .venv\\Scripts\\python.exe tools\\test_cam_frame.py
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import frames  # noqa: E402
from app.planner import check as plan_check, model_prompts, prompts  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


HERO = {"name": "Игорь", "kind": "person", "gender": "male", "age": 68, "photo": "igor.png",
        "en": "a man of about 68 with a short grey beard", "outfit_en": "a worn ochre work jacket"}


def scene(i: int = 0, kind: str = "new", **kw) -> dict:
    return {"index": i, "kind": kind, "chain": 0, "start": 5.0 * i, "end": 5.0 * i + 5, "framing": "medium", "camera": "static",
            "beats_en": ["He turns the winding key of the large wall clock."], "place_en": "A tiny old watchmaker's workshop.",
            "sound_en": "", "to_en": "", "ru": "Он заводит часы.", "id": f"s{i}", **kw}


def plan(scenes: list[dict]) -> dict:
    return {"mode": "one", "cast": [copy.deepcopy(HERO)], "scenes": scenes, "style_en": "live-action cinematic film, natural light.",
            "audio_en": "", "prompt_v": prompts.PROMPT_V, "rules_v": 9, "idea": "x", "lang": "ru"}


def which() -> None:
    print("which scenes get a camera frame")
    p = plan([scene(0), scene(1, lens="portrait_85"), scene(2, framing="close", framing_set=True),
              scene(3, kind="continue", lens="macro"), scene(4, lens="lens_50", cam_frame=False),
              scene(5, lens="lens_50", start_photo="start_ab12cd34.png"), scene(6, lens="lens_50", raw="my own prompt"),
              scene(7, framing="close")])
    ok(not prompts.camera_asked(p["scenes"][0]), "no lens, the writer's size: not asked (unchanged)")
    ok(prompts.camera_asked(p["scenes"][1]) and prompts.camera_asked(p["scenes"][2]), "a lens, or a size picked by hand: asked")
    ok(not prompts.camera_asked(p["scenes"][7]), "the writer's own close-up without framing_set: not asked")
    ok(frames.cam_todo(p) == [1, 2], "drawn for 1 and 2: not a continuation, not switched off, not over a picture, not a raw prompt")


def redraw() -> None:
    print("drawn again only when its inputs change")
    s = scene(0, lens="portrait_85", framing="close", framing_set=True)
    p = plan([s])
    sig = frames.cam_sig(p, s)
    s.update(start_photo="frame_s0_1.png", frame={"seed": 1, "cam": sig, "auto": True})
    ok(not frames.cam_due(p, s), "the same settings: the frame is kept")
    s["beats_en"] = s["beats_en"] + ["He smiles."]
    ok(not frames.cam_due(p, s), "a later action changed: kept")
    s["framing"] = "medium_close"
    ok(frames.cam_due(p, s), "another size: drawn again")
    s["framing"] = "close"
    s["lens"] = "tele_135"
    ok(frames.cam_due(p, s), "another lens: drawn again")
    s["frame"] = {"seed": 1}   # a frame drawn by the button before the camera was set
    ok(not frames.cam_due(p, s), "a frame without the camera mark (the user's): never drawn over")
    s["start_photo"] = "start_ab12cd34.png"
    s["frame"] = {"seed": 1, "cam": "old"}
    ok(not frames.cam_due(p, s), "the user's own picture: never drawn over")


def checked() -> None:
    print("check.plan keeps the marks")
    s = scene(0, framing_set=True, cam_frame=False)
    bad = scene(1, framing_set="yes", cam_frame=True)
    p = plan_check.plan({**plan([s, bad]), "seconds": 10})
    ok(p["scenes"][0].get("framing_set") is True and p["scenes"][0].get("cam_frame") is False, "true / false kept")
    ok("framing_set" not in p["scenes"][1] and "cam_frame" not in p["scenes"][1], "anything else dropped (on is the default)")


def held() -> None:
    print("the video prompt holds the frame's size")
    s = scene(0, lens="portrait_85", framing="close", framing_set=True, start_photo="frame_s0_1.png", frame={"seed": 1, "cam": "x"})
    p = plan_check.plan({**plan([s]), "seconds": 5})
    s = p["scenes"][0]
    h3 = s["prompt"]
    ok("Camera: the framing of <Picture 1>, static camera; the shot size of <Picture 1> holds to the last frame" in h3, "H3: in its Camera line")
    ok("watchmaker's workshop" not in h3, "H3: no words of the place (the picture is it)")
    ltx = model_prompts.for_model("ltx25", p, s)
    ok("The shot size stays exactly as in the picture until the end" in ltx, "LTX: its own sentence")
    wan = model_prompts.for_model("wan5b", p, s)
    ok("Fixed framing, the same shot size to the end, no zoom out." in wan, "WAN: its short words")
    s2 = copy.deepcopy(s)
    s2["camera"] = "pull_back"
    ok(prompts.keep_framing(s2, "h3") == "", "a pull-back asks for the move: no line")
    s2["camera"] = "push_in"
    ok("only moves closer" in prompts.keep_framing(s2, "ltx"), "a push-in: only closer")
    s2["camera"] = "orbit"
    ok("only moves closer" in prompts.keep_framing(s2, "h3"), "a move a picture does not take is a push-in (hold_camera)")
    s3 = copy.deepcopy(s)
    s3["framing"] = "detail"
    ok("no face or body comes into view" in prompts.keep_framing(s3, "ltx"), "a detail stays a detail")
    r = plan_check.plan({**plan([scene(0, lens="macro", framing="detail", framing_set=True, start_photo="frame_s0_1.png",
                                      frame={"seed": 1, "cam": "x"})]), "seconds": 5, "ref_photo": True, "ref_all": True})
    ok(not prompts.uses_refs(r, r["scenes"][0]) and "Everything stays as in <Picture 1>" in r["scenes"][0]["prompt"],
       "Ref2VA on every scene (ref_all): a camera frame is shot from the frame alone (Ref2VA left it)")
    plain = plan_check.plan({**plan([scene(0, start_photo="frame_s0_1.png", frame={"seed": 1})]), "seconds": 5})["scenes"][0]
    ok("holds to the last frame" not in plain["prompt"], "a frame drawn without the camera: the prompt (and key) as before")
    up = plan_check.plan({**plan([scene(0, start_photo="start_ab12cd34.png", frame={"seed": 1, "cam": "x"})]), "seconds": 5})["scenes"][0]
    ok("holds to the last frame" not in up["prompt"], "the user's photo over an old camera mark: no line")


def macro() -> None:
    print("«Деталь» is a macro")
    ok(frames.detail_subject("His fingers hold fine tweezers over the open movement of a brass pocket watch.")
       == "the open movement of a brass pocket watch", "the object under the hands")
    ok(frames.detail_subject("He raises the pocket watch to his ear and listens.") == "the pocket watch", "what the hands hold")
    ok(frames.detail_subject("A large white flower slowly opens its petals.") == "A large white flower", "a thing that acts itself")
    # never the surface a thing stands on, the hands or the person (canvas GPU test 2026-12-11: «the wooden workbench»)
    for act, want in (("Igor sets the pocket watch down on the wooden workbench.", "the pocket watch"),
                      ("His dark hands lift the pocket watch from the wooden workbench.", "the pocket watch"),
                      ("He winds the old pocket watch on the wooden workbench.", "the old pocket watch"),
                      ("Close on his hands working on a pocket watch at the wooden workbench.", "a pocket watch"),
                      ("She places a red ribbon on the table.", "a red ribbon"),
                      ("Her fingers trace the rim of a teacup.", "the rim of a teacup"),
                      ("Her hand rests on the table.", "the table")):
        ok(frames.detail_subject(act) == want, f"detail of «{act}» is «{want}», got «{frames.detail_subject(act)}»")
    s = scene(0, framing="detail", lens="macro", beats_en=["His fingers hold fine tweezers over the open movement of a brass pocket watch."])
    p = plan([s])
    t = frames.detail_prompt(p, s, s["beats_en"][0])
    ok("macro lens a few centimetres away: the open movement of a brass pocket watch fills the entire frame" in t, "the object fills the frame")
    ok("No face, no head, no body and no person" in t, "no face or body")
    ok("is the person in the" not in t, "no person's pictures named")
    ok("in this place: a tiny old watchmaker's workshop." in t and "blurred far out of focus" in t,
       "the scene's place behind it, out of focus (a field at sunset without it)")
    ok(frames.macro_place(p, {**s, "place_en": ""}) == "", "no place named: no background words")
    cont = scene(1, kind="continue", framing="detail", place_en="")
    p2 = plan([scene(0), cont])
    ok("watchmaker's workshop" in frames.macro_place(p2, cont), "a continuation's place: its opener's")
    for size in ("extreme_wide", "wide", "full", "medium", "medium_close", "close"):
        sz = scene(0, framing=size, lens="lens_50", framing_set=True)
        ok("watchmaker's workshop" in frames.prompt_of(plan([sz]), sz, ["Игорь"], False, True, [], None), f"{size}: the place kept")


IGOR = {"name": "Игорь", "kind": "person", "en": "a man of about 68 of Ghanaian descent, dark skin, a short grey beard, a calm gaze",
        "outfit_en": "a worn ochre canvas work jacket over a grey shirt, dark navy trousers", "photo": "igor.png"}


def hands() -> None:
    print("whose hand a macro shows")
    h = frames.hands_words([IGOR])
    ok("belongs to a man of about 68 of Ghanaian descent, dark skin." in h and "sleeve of a worn ochre canvas work jacket." in h
       and "never the face" in h and "beard" not in h, "the look's who and skin, the outfit's first garment, no face words")
    ok(frames.hands_words([{"kind": "animal", "en": "a ginger cat"}]) == "" and frames.hands_words([]) == "", "an animal or nobody: none")
    ok(frames.hands_words([{"en": "a young woman", "outfit_en": ""}]) == "Any hand or finger in the frame belongs to a young woman. Only the hand, never the face.",
       "no skin words, no outfit: only who")
    s = scene(0, framing="detail", lens="macro", beats_en=["His fingers hold fine tweezers over the open movement of a brass pocket watch."])
    p = {**plan([s]), "cast": [dict(IGOR)]}
    t = frames.detail_prompt(p, s, s["beats_en"][0])
    ok("dark skin" in t and "ochre canvas work jacket" in t, "the storyboard's macro: the hero's hand")
    s2 = scene(0, framing="detail", lens="macro", beats_en=["A brass pocket watch ticks on the wooden bench."])
    ok("belongs to" not in frames.detail_prompt({**plan([s2]), "cast": [dict(IGOR)]}, s2, s2["beats_en"][0]), "a macro naming nobody: no hand words")
    ok("belongs to" not in frames.canvas_prompt("A watch ticks.", "detail", "macro", None, None, 0), "canvas without heroes: as before")


def canvas_refs() -> None:
    print("a canvas camera frame: no Ref2VA on top, the hero's hand in the macro")
    import app.main  # noqa: F401
    from app import graph, graph_io, projects
    from PIL import Image

    def g(size):
        d = {"title": "s", "seconds": 3, **({"size": size} if size else {})}
        return {"rev": 0, "nodes": [
            {"id": "p", "type": "prompt", "position": {"x": 0, "y": 0}, "data": {"text": "The old man's fingers wind a small brass pocket watch."}},
            {"id": "h", "type": "hero", "position": {"x": 0, "y": 0}, "data": {"en": IGOR["en"], "outfit_en": IGOR["outfit_en"], "photo": "igor.png"}},
            {"id": "s", "type": "scene", "position": {"x": 0, "y": 0}, "data": d}],
            "edges": [{"id": "e1", "source": "p", "sourceHandle": "text", "target": "s", "targetHandle": "prompt"},
                      {"id": "e2", "source": "h", "sourceHandle": "image", "target": "s", "targetHandle": "faces"}]}

    for size in (None, "detail", "extreme_wide"):
        proj = graph_io.new_project("cam-refs", "16:9", g=g(size))
        try:
            Image.new("RGB", (64, 64), (60, 40, 30)).save(projects.folder(proj["id"]) / "igor.png")
            c = graph.Ctx(projects.load(proj["id"]), graph.load(proj["id"]))
            a = graph.evaluate_node(c, "s")
            if size is None:
                ok(a.refs and not a.cam, "no camera: the «лица» go to Ref2VA as before")
            else:
                ok(a.cam and not a.refs and graph._scene_kw(c, "s", a)["refs"] == [],
                   f"{size}: a camera frame, shot from it alone (no Ref2VA; the shot's arguments match its key)")
            if size == "detail":
                ok("dark skin" in a.cam["text"] and "ochre canvas work jacket" in a.cam["text"] and a.cam["model"] == "krea2",
                   "the canvas macro: drawn from words, with the hero's hand")
                ok("never zooms out" in (a.text or ""), "the video prompt keeps the frame's size (KEEP_FRAMING)")
        finally:
            projects.remove(proj["id"])


def preview_time() -> None:
    print("the queue counts the frames")
    p = plan([scene(0, lens="lens_50"), scene(1, lens="macro", framing="detail")])
    n = len(frames.cam_todo(p))
    ok(n == 2 and frames.estimate(n) == 30, "two frames: 30 s more")


def canvas() -> None:
    print("the canvas scene")
    from app import graph

    class C:
        def __init__(self, d, start=False):
            self.by = {"n": {"id": "n", "type": "scene", "data": d}, "p": {"id": "p", "type": "prompt", "data": {"text": "He winds the clock."}}}
            self.proj = {"settings": {}}
            self._start = start
            self.card = __import__("app.videomodels", fromlist=["card"]).card("h3")
            self.folder = ROOT / "projects" / "_none"
            self.pw, self.ph = self.w, self.h = 1088, 1920

        def inputs(self, nid, port):
            if port == "start" and self._start:
                return [("x", "image")]
            if port == "prompt":
                return [("p", "text")]
            return []

    ok(not graph.cam_wanted(C({}), "n"), "nothing chosen: no frame")
    ok(graph.cam_wanted(C({"size": "close"}), "n") and graph.cam_wanted(C({"lens": "macro"}), "n"), "a size or a lens: a frame")
    ok(not graph.cam_wanted(C({"size": "close", "cam_frame": False}), "n"), "switched off: none")
    w = graph.camera_words(C({"size": "close", "lens": "portrait_85", "emotion": "joy"}), "n")
    ok("Close-up" not in w and "85mm" not in w and "joyful" in w and "shot size stays exactly as in the picture" in w,
       "with a frame: the size and lens are the picture's, its size held")
    ok("holds" not in graph.camera_words(C({"size": "close"}, start=True), "n") and graph.camera_words(C({"size": "close"}, start=True), "n") == "",
       "a «старт» picture of the user's: as before")

    class A:
        def __init__(self, text="", path=None):
            self.text, self.picture, self.path = text, None, path

    cam = graph.cam_frame_of(C({"size": "close", "lens": "portrait_85"}), "n", A("He winds the clock."), [])
    ok(cam and cam["model"] == "krea2" and cam["path"].name.startswith("cam_") and cam["text"].startswith("A tight close-up portrait"),
       "no faces wired: Krea 2 from the words, the size first")
    cam2 = graph.cam_frame_of(C({"size": "medium", "lens": "portrait_85"}), "n", A("He winds the clock."), [])
    ok(cam2["key"] != cam["key"], "another size: another frame (its key)")
    det = graph.cam_frame_of(C({"size": "detail"}), "n", A("His fingers turn the key of the wall clock."), [])
    ok("macro lens" in det["text"] and "No face, no head" in det["text"], "a canvas «Деталь»: the macro")
    t = frames.canvas_prompt("He winds the clock.", "close", None, None, "joy", 1)
    ok("The first image shows person 1: exactly the same face" in t and "A warm genuine smile" in t, "the hero's picture and the face's emotion")


which()
redraw()
checked()
held()
macro()
hands()
canvas_refs()
preview_time()
canvas()
print("all ok" if not failed else f"{failed} FAILED")
sys.exit(1 if failed else 0)
