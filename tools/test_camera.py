"""«Камера» of a scene, without a GPU or an LLM: seven shot sizes in
the video prompt (H3, LTX, WAN) and in the start frame's (frames.py: the lead, where the frame ends, what it hides), the
lens and the depth only when chosen and only for a scene from its words (a scene from a picture: in the frame prompt),
the emotion's face line, no film or anamorphic words, the writer's seven sizes from rules_v 9 (older plans word for word),
check.plan dropping unknown picks, «6 ракурсов» prompts and the canvas scene's camera words.

    .venv\\Scripts\\python.exe tools\\test_camera.py
"""
from __future__ import annotations

import copy
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import angles, checks, frames  # noqa: E402
from app.llm import writer  # noqa: E402
from app.planner import check as plan_check, model_prompts, prompts  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


HERO = {"name": "Нина", "kind": "person", "gender": "female", "age": 27, "photo": "nina.png",
        "en": "a woman of about 27 with long dark hair and brown eyes",
        "outfit_en": "a cream linen blouse, wide blue jeans and white sneakers, holding a small bouquet of tulips"}


def scene(i: int = 0, kind: str = "new", **kw) -> dict:
    return {"index": i, "kind": kind, "chain": 0, "start": 5.0 * i, "end": 5.0 * i + 5, "framing": "medium", "camera": "static",
            "beats_en": ["She turns her head toward the camera and smiles softly."], "place_en": "A sunny park alley in spring.",
            "sound_en": "", "to_en": "", "ru": "Она поворачивается к камере.", "id": f"s{i}", **kw}


def plan(scenes: list[dict], rules_v: int = 9) -> dict:
    return {"mode": "one", "cast": [copy.deepcopy(HERO)], "scenes": scenes, "style_en": "live-action cinematic film, natural light.",
            "audio_en": "", "prompt_v": prompts.PROMPT_V, "rules_v": rules_v, "idea": "x", "lang": "ru"}


BAD = re.compile(r"anamorphic|\b16 ?mm\b|film stock|kodak|\bgrain|\bDV\b|camcorder|shot on 35", re.I)


def sizes() -> None:
    print("seven shot sizes")
    ok(list(prompts.FRAMING) == ["extreme_wide", "wide", "full", "medium", "medium_close", "close", "detail"], "the order, wide to tight")
    ok(prompts.FRAMING["wide"] == "Wide shot" and prompts.FRAMING["medium"] == "Medium shot" and prompts.FRAMING["close"] == "Close-up",
       "the old three's words as they were (the shots' keys)")
    ok(all(k in frames.FRAMES and k in frames.FRAME_LEAD and k in frames.FRAME_CUT and k in frames.FACE_AIM for k in prompts.FRAMING),
       "frames.py knows every size")
    ok(all(k in checks.STILL_LINE for k in prompts.FRAMING) and "medium_close" in checks.HERO_MIN and "detail" not in checks.HERO_MIN,
       "checks: a still line for each, the chest-up face judged, a detail's not")
    texts = {}
    for k in prompts.FRAMING:
        p = plan([scene(framing=k)])
        texts[k] = prompts.compose(p, p["scenes"][0])
        ok(f"Camera: {prompts.FRAMING[k].lower()}, static camera." in texts[k], f"H3 says the size: {k}")
    ok(len(set(texts.values())) == 7, "seven different H3 prompts")
    p = plan([scene(framing="medium_close")])
    ok("Medium close-up, from the chest up, static camera." in model_prompts.for_model("ltx23", p, p["scenes"][0]), "LTX says the size")
    # the frame: the lead first, where it ends, what it hides
    names = ["The heroine"]
    outs = {}
    for k in prompts.FRAMING:
        p = plan([scene(framing=k, beats_en=["She looks at the tulips in her hands."] if k == "detail"
                        else ["She turns her head toward the camera and smiles softly."])])
        outs[k] = frames.prompt_of(p, p["scenes"][0], names, outfits=[HERO["outfit_en"]])
    ok(len(set(outs.values())) == 7, "seven different frame prompts")
    ok(outs["full"].count(frames.FRAME_LEAD["full"]) == 1 and "white sneakers" in outs["full"], "full: head to toe, the shoes stay")
    ok(frames.FRAME_LEAD["medium_close"] in outs["medium_close"] and "sneakers" not in outs["medium_close"]
       and "jeans" not in outs["medium_close"] and "tulips" not in outs["medium_close"], "medium close-up: no shoes, no bottom, no prop held below")
    ok(frames.FRAME_LEAD["extreme_wide"] in outs["extreme_wide"], "extreme wide: the place, the person small")
    ok("detail" in outs["detail"].lower() and "hands" in outs["detail"], "detail: the hands fill the frame")
    ok(frames.first_moment(plan([scene(framing="full", shot="sing")]), scene(framing="full", shot="sing"), names)[0] == "medium",
       "a singing frame is medium at the widest")
    ok(frames.CLOSER["full"] == "medium" and frames.CLOSER["medium_close"] == "close", "a missed face tries a step closer")
    # cuts inside a scene: the first shot at the scene's own size, the old three as before
    p = plan([scene(framing="full", cuts=True, beats_en=["She walks.", "She stops.", "She smiles."])])
    sh = prompts.shots_timeline(p, p["scenes"][0])
    ok(sh.startswith("[Shot 1] 00:00.000 - full shot, the whole figure head to toe, static camera") and "hard cut to a medium shot" in sh,
       "cuts: the first at full, then on toward close")
    p = plan([scene(framing="wide", cuts=True, beats_en=["She walks.", "She stops.", "She smiles."])])
    ok(prompts.shots_timeline(p, p["scenes"][0]).startswith("[Shot 1] 00:00.000 - wide shot, static camera"), "cuts of a wide scene as before")


def optics() -> None:
    print("lens, depth, emotion")
    base = plan([scene()])
    before = prompts.compose(base, base["scenes"][0])
    ok(before == prompts.compose(plan([scene()]), scene()) and "lens" not in before and "Mood" not in before, "nothing chosen: nothing added")
    p = plan([scene(lens="portrait_85", aperture="shallow", emotion="joy", framing="close")])
    t = prompts.compose(p, p["scenes"][0])
    ok("Camera: close-up, static camera, 85mm portrait lens" in t and "softly blurred background" in t, "H3: the lens and the depth after the camera")
    ok("Mood: a warm genuine smile" in t, "H3: the emotion's line")
    ok(not BAD.search(t), "no film, grain or anamorphic words")
    ok(all(not BAD.search(x) for x in (*prompts.LENSES.values(), *prompts.APERTURES.values(), *prompts.EMOTIONS.values())),
       "no list says film, grain or anamorphic")
    ok("shallow depth of field" not in " ".join(prompts.APERTURES.values()), "no bare «shallow depth of field»")
    ltx = model_prompts.for_model("ltx23", p, p["scenes"][0])
    ok("85mm portrait lens" in ltx and "A warm genuine smile" in ltx and "Mood:" not in ltx, "LTX: the same words in its paragraph, no label")
    wan = model_prompts.for_model("wan5b", p, p["scenes"][0])
    ok("85mm portrait lens" in wan and "A warm genuine smile" in wan, "WAN: the camera with the lens, the face")
    p2 = plan([scene(lens="wide_24", aperture="deep")])
    ok(prompts.compose(p2, p2["scenes"][0]) != prompts.compose(p, p["scenes"][0]), "24 mm deep differs from 85 mm shallow")
    # a scene from a picture: the lens is the picture's; the frame prompt has it
    held = plan([scene(lens="portrait_85", aperture="shallow", emotion="joy", start_photo="frame_s0_1.png")])
    ht = prompts.compose(held, held["scenes"][0])
    ok("85mm" not in ht and "Mood: a warm genuine smile" in ht and prompts.FRAME_HOLD in ht, "from a picture: no lens in the video, the emotion stays")
    cont = plan([scene(), scene(1, "continue", lens="portrait_85")])
    ok("85mm" not in prompts.compose(cont, cont["scenes"][1]), "a continuation: no lens")
    fr = frames.prompt_of(held, held["scenes"][0], ["The heroine"], outfits=[HERO["outfit_en"]])
    ok("Lens and focus: 85mm portrait lens" in fr and "A warm genuine smile" in fr, "the frame prompt has the lens, the depth and the face")
    # nobody in it: no emotion; a drawn look: no blur
    empty = plan([scene(emotion="rage", beats_en=["Leaves drift over the empty bench."])])
    ok("Mood" not in prompts.compose(empty, empty["scenes"][0]), "a scene without people gets no emotion")
    anime = plan([scene(aperture="bokeh", lens="lens_50")])
    anime["style_en"] = "anime, cel-shaded, flat colours"
    anime["delivery"], anime["look"], anime["looks_v"] = "cinema", "anime", 2
    ok(prompts.looks.stylised(anime) and prompts.optics(anime, anime["scenes"][0]) == prompts.LENSES["lens_50"], "a stylised look: the lens, no bokeh")
    # check.plan drops an unknown pick and a bad angle file
    s = scene(lens="anamorphic", aperture="f1.4", emotion="joy", angles=[{"key": "side", "file": "angle_s0_side_1.png"}, {"file": "../x.png"}])
    p = plan_check.plan(plan([s]))
    s = p["scenes"][0]
    ok("lens" not in s and "aperture" not in s and s.get("emotion") == "joy", "unknown lens / aperture dropped, a known emotion kept")
    ok(s.get("angles") == [{"key": "side", "file": "angle_s0_side_1.png"}], "an angle outside the project's folder dropped")


def writer_v9() -> None:
    print("the writer's sizes")
    ok(writer.RULES_V >= 11, "rules_v 11+")
    ok(writer.framings({"rules_v": 8}) == ["wide", "medium", "close"] and writer.framings(None) == ["wide", "medium", "close"],
       "an older plan's schema: three sizes, word for word")
    ok(writer.framings({"rules_v": 9}) == list(prompts.FRAMING), "rules_v 9: seven")
    old = {"mode": "one", "rules_v": 8, "prompt_v": 4, "cast": [HERO], "idea": "x"}
    new = {**old, "rules_v": 9}
    ok(writer.FRAMING_RULE in writer._system(old) and writer.FRAMING_RULE_V9 not in writer._system(old), "rules 8: the rule as it was")
    ok(writer.FRAMING_RULE_V9 in writer._system(new) and "medium_close" in writer._system(new), "rules 9: the seven sizes told")
    ok(prompts.sing_framings({"rules_v": 8}) == ("close", "medium") and "medium_close" in prompts.sing_framings({"rules_v": 9}),
       "a singer's sizes: the chest-up one from rules 9")
    p = plan([scene(framing="wide"), scene(1, "continue", framing="medium_close")])
    writer._hold_framing(p, p["scenes"][1])
    ok(p["scenes"][1]["framing"] == "wide" and p["scenes"][1]["camera"] == "push_in", "a continuation keeps the size, closer is a push-in")


def angle_prompts() -> None:
    print("«6 ракурсов»")
    ok(list(angles.ANGLES) == ["side", "behind", "high", "low", "close", "wide"], "six viewpoints")
    ok(all("first image" in angles.prompt_of(k) and angles.ANGLES[k] in angles.prompt_of(k) for k in angles.ANGLES), "each says the moment and the viewpoint")
    ok(len({angles.prompt_of(k) for k in angles.ANGLES}) == 6, "six different prompts")
    ok("one single person" in angles.prompt_of("high", 1) and "two persons" in angles.prompt_of("low", 2)
       and "In the frame" not in angles.prompt_of("low"), "the head count said when known, nothing when not")
    ok(not any(w in angles.prompt_of("high", 1).lower() for w in ("people", "doubled", " them")), "no words that multiply the hero")
    ok(set(frames.UNJUDGED) == {k for k, v in frames.FACE_AIM.items() if not v}, "an extreme wide / detail frame is not judged by its face")
    ok(angles.keys_of(["low", "side"]) == ["side", "low"] and angles.keys_of(None) == list(angles.ANGLES), "the keys in the panel's order")
    try:
        angles.keys_of(["side"])
        ok(False, "one angle is refused")
    except Exception:  # noqa: BLE001
        ok(True, "one angle is refused")
    from app import projects
    proj = {"plan": {"scenes": [{"start_photo": "a.png", "angles": [{"key": "side", "file": "angle_s0_side_1.png"}]}], "cast": []}, "settings": {}}
    ok("angle_s0_side_1.png" in projects.used_files(proj), "an offered angle stays on disk")


def canvas() -> None:
    print("the canvas scene")
    from app import graph

    class C:
        def __init__(self, d, start=False):
            self.by = {"n": {"type": "scene", "data": d}}
            self.proj = {"settings": {}}
            self._start = start

        def inputs(self, nid, port):
            return [("p", "image")] if port == "start" and self._start else []

    ok(graph.camera_words(C({}), "n") == "", "nothing chosen: no words (the key stays)")
    # «Рисовать первый кадр по камере» off: the words as before (on, the frame holds them: tools/test_cam_frame.py)
    w = graph.camera_words(C({"size": "medium_close", "lens": "portrait_85", "aperture": "shallow", "emotion": "tenderness", "cam_frame": False}), "n")
    ok(w.startswith("Medium close-up, from the chest up.") and "85mm portrait lens" in w and "A tender expression" in w, "size, lens, depth, face")
    w2 = graph.camera_words(C({"size": "wide", "lens": "portrait_85", "emotion": "joy"}, start=True), "n")
    ok(w2 == "A warm genuine smile, bright eyes, a joyful expression.", "from a picture: only the emotion")


def handheld_retake() -> None:
    print("the «с рук» retake keeps the scene's size and lens (render.run)")
    for k in prompts.FRAMING:
        s0 = scene(framing=k, lens="lens_35", aperture="deep", shot="sing")
        s2 = {**s0, "camera": "handheld"}   # as render.run builds the retake's scene
        p2 = plan([s2])
        h3 = prompts.compose(p2, s2)
        ltx = model_prompts.for_model("ltx23", p2, s2)
        ok(f"camera: {prompts.FRAMING[k].lower()}, " in h3.lower() and "35mm lens" in h3, f"H3 keeps size and lens: {k}")
        ok(prompts.FRAMING[k].lower() in ltx.lower() and "handheld camera" in ltx, f"LTX keeps the size: {k}")
        face = k in ("medium", "medium_close", "close")
        ok(("close to the face" in h3) == face, f"handheld words: {k} {'at the face' if face else 'only sways'}")
    s0 = scene(framing=None)
    s0.pop("framing")
    ok("close to the face" in prompts.compose(plan([{**s0, "camera": "handheld"}]), {**s0, "camera": "handheld"}), "no size: words as they were")
    ok(prompts.camera_words({"camera": "static"}) == "static camera" and prompts.camera_words({}) == "static camera", "other cameras as they were")
    src = (ROOT / "app" / "render.py").read_text(encoding="utf-8")
    ok('s.get("framing") in prompts.FRAMING and not stylized' in src, "render: the retake gate knows all seven sizes")
    pl = {"scenes": [{"shot": "sing", "framing": f, "camera": "static"} for f in ("close", "medium_close", "detail", "wide", "full")]}
    from app import autopilot
    autopilot.sing_cameras(pl)
    ok([x["camera"] for x in pl["scenes"]] == ["push_in", "push_in", "push_in", "orbit", "orbit"], "autopilot: tight sizes push in, the rest orbit")


sizes()
handheld_retake()
optics()
writer_v9()
angle_prompts()
canvas()
print("all ok" if not failed else f"{failed} FAILED")
sys.exit(1 if failed else 0)
