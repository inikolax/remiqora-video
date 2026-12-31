r"""Fixes after two GPU trials of 2026-12-11 (a 24 s clip on a song, the autopilot and the canvas), without a GPU or
an LLM:
1. an insert lasts at most clip.INSERT_MAX - a long scene picked as one is cut on a bar (clip.short_inserts), the
   writer's own insert is not taken on a long scene (writer.long_insert);
2. an insert whose English the fixing round made clean keeps no stale Russian body part (prompts.insert_ru_problem,
   writer._settle_inserts);
3. a place's picture on the canvas is never judged as a portrait (graph.place_picture, feeds_face, picture_judge);
4. one wardrobe (rules_v 11: WARDROBE_RULE, prompts.outfit_problem / wardrobe_problem, writer._settle_wardrobe, the
   outfit in a held scene's prompt - prompts.outfit_hold);
5. a jump just after a scene's warm-up is cut off in the montage (edit.past_head_cut); a singer close up does not walk
   fast (prompts.walk_problem, writer._settle_walk).

    .venv\Scripts\python.exe tools\test_trial_fixes.py
"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, edit, graph, graph_io, projects  # noqa: E402
from app.llm import writer  # noqa: E402
from app.planner import clip, prompts  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


HERO = {"kind": "person", "gender": "female", "age": 24, "en": "a woman of about 24 with red hair in a bob, freckles, brown eyes",
        "outfit_en": "A light blue sleeveless cotton dress falling just below the knee, black stiletto heels."}


def plan(scenes: list[dict], rules_v: int = 11, idea: str = "Рыжая девушка идёт по ночному городу и поёт") -> dict:
    for i, s in enumerate(scenes):
        s["index"] = i
    return {"mode": "one", "cast": [copy.deepcopy(HERO)], "scenes": scenes, "rules_v": rules_v, "idea": idea, "lang": "ru",
            "clip": {"song": "x", "from": 0.0}, "style_en": "live-action cinematic, neon night.", "prompt_v": prompts.PROMPT_V}


def scene(beats: list[str], shot: str = "sing", framing: str = "medium", seconds: float = 2.07, **kw) -> dict:
    return {"index": 0, "kind": "new", "shot": shot, "framing": framing, "camera": "static", "beats_en": beats, "seconds": seconds,
            "place_en": "A narrow wet alley at night under neon signs.", "to_en": "", "sound_en": "", "voice": 1.0,
            "sung": [{"start": 0, "end": 2, "text": "walk it walk it run"}], "who": [1],
            "ru": "Она поёт в переулке под неоном, дождь блестит на мостовой.", "source": "llm", **kw}


# ---------------------------------------------------------------------------------------------------------------
print("1. inserts at most clip.INSERT_MAX")
BAR = 2.069
song_a = SimpleNamespace(bars=[round(k * BAR, 4) for k in range(14)], beats=[round(k * BAR / 4, 4) for k in range(56)],
                         bar_energy=[0.5] * 14, bar_s=BAR)
# the trial's cut: 2.07 | 6.21 | 2.07 | 6.21 | 2.07 | 6.21 (song time from 0); the voice only in the bar 2.07-4.14
LINES = [{"start": 2.1, "end": 4.1, "text": "away every beat a brand new look"}]
slots = []
t = 0.0
for sec in (BAR, 3 * BAR, BAR, 3 * BAR, BAR, 3 * BAR):
    slots.append({"start": round(t, 4), "seconds": round(sec, 4), "part": "intro", "loud": False, "energy": 0.4, "chorus": False,
                  "sung": [], "voice": 0.0, "singing": "", "shot": "perform"})
    t += sec
out = clip.short_inserts(slots, {1, 3}, song_a, LINES, 0.0)
ins = [x for x in out if x.get("insert")]
ok(len(ins) == 2 and all(x["seconds"] <= clip.INSERT_MAX + 1e-6 for x in ins), f"two inserts, each <= {clip.INSERT_MAX} s: {[x['seconds'] for x in ins]}")
ok(len(out) == 8, "each long insert gave its rest to a scene of its own (6 scenes -> 8)")
ok(abs(sum(x["seconds"] for x in out) - sum(x["seconds"] for x in slots)) < 1e-3, "the clip's length is the same")
ok(all(abs(out[k + 1]["start"] - (out[k]["start"] + out[k]["seconds"])) < 1e-3 for k in range(len(out) - 1)), "every scene starts where the one before ends")
cuts_before = {round(x["start"], 3) for x in slots}
ok(cuts_before <= {round(x["start"], 3) for x in out}, "every cut of the song stays where it was")
ok(not out[1].get("insert") and abs(out[1]["seconds"] - 2 * BAR) < 1e-3 and out[1]["voice"] > 0
   and out[2].get("insert") and abs(out[2]["start"] - 3 * BAR) < 1e-3 and out[2]["voice"] == 0,
   "the insert takes the piece with less voice: the voice is in the first bar, the insert is the last one")
ok(out[3]["start"] == slots[2]["start"] and out[4].get("insert") and abs(out[4]["seconds"] - BAR) < 1e-3 and not out[5].get("insert"),
   "a scene with no voice: the insert is its first bar")
ok(not out[0].get("insert") and not out[3].get("insert") and out[3]["seconds"] == slots[2]["seconds"], "the scenes not picked stay whole")
ok(all(x.get("insert") or x["shot"] in ("sing", "perform") for x in out), "the rest is the singer's, by its voice")
short = clip.short_inserts(slots, {0}, song_a, LINES, 0.0)
ok(len(short) == 6 and short[0].get("insert") and short[0]["seconds"] == slots[0]["seconds"], "a short scene picked stays whole, an insert")

p = plan([scene(["A puddle."], shot="perform", seconds=6.2), scene(["A puddle."], shot="perform", seconds=2.0)])
writer._take_scene(p, 0, {"shot": "insert", "beats_en": ["A neon sign reflects in a puddle on the wet asphalt."]})
writer._take_scene(p, 1, {"shot": "insert", "beats_en": ["A neon sign reflects in a puddle on the wet asphalt."]})
ok(p["scenes"][0]["shot"] != "insert" and p["scenes"][1]["shot"] == "insert", "the writer's own insert: on a 2 s scene, never on a 6.2 s one")
p10 = plan([scene(["x"], shot="perform", seconds=6.2)], rules_v=10)
writer._take_scene(p10, 0, {"shot": "insert", "beats_en": ["A neon sign reflects in a puddle."]})
ok(p10["scenes"][0]["shot"] == "insert", "rules_v 10: as before")
ok("at most 3 s" in writer._clip_rules(plan([scene(["x"])])) and "at most 3 s" not in writer._clip_rules(plan([scene(["x"])], 10)),
   "the writer is told from rules_v 11")

# ---------------------------------------------------------------------------------------------------------------
print("2. an insert's Russian follows its English")
stale = scene(["A large puddle on the wet asphalt reflects the neon signs.", "Car headlights blur across the rippling water."],
              shot="insert", framing="detail", seconds=2.0, who=[],
              ru="Снимок снизу на ноги в туфлях на каблуках, шагающих через лужу.", place_en="The middle of a wet intersection, night.")
p = plan([scene(["She sings to the camera."]), stale], rules_v=10)
ok(prompts.insert_ru_problem(p, p["scenes"][1]) is not None, "the stale body part in ru is found")
ok(any(x.startswith("ru still names a body part") for x in prompts.scene_problems(p, p["scenes"][1])), "and sent back to the writer")
ok(prompts.insert_ru_problem(p, p["scenes"][0]) is None, "a singing scene is not an insert")
ok(prompts.insert_ru_problem(plan([copy.deepcopy(stale)], rules_v=9), stale) is None, "rules_v 9: not asked")
writer._settle_inserts(p)
s1 = p["scenes"][1]
ru, en = prompts.insert_object(s1)
ok(s1["ru"] == ru and s1["beats_en"] == [en] and not prompts.BODY_PARTS_RU.search(s1["ru"]), f"settled: ru and en are the same object ({s1['ru']})")
clean = scene(["Rain runs down a window pane."], shot="insert", framing="detail", who=[], ru="Дождь стекает по стеклу окна, огни города размыты.")
p = plan([clean], rules_v=10)
ok(prompts.insert_ru_problem(p, p["scenes"][0]) is None and not writer._settle_inserts(p), "a clean insert stays as it is")
ok("Русский текст вставки" in prompts.problem_ru("ru still names a body part ('ноги') that the insert does not show: x")
   or "insert's text" in prompts.problem_ru("ru still names a body part ('ноги') that the insert does not show: x"), "the problem in the user's words")

# ---------------------------------------------------------------------------------------------------------------
print("4. one wardrobe")
ok(writer.RULES_V >= 11, "rules_v 11+")
ok(writer.WARDROBE_RULE in writer._system(plan([scene(["x"])])) and writer.WARDROBE_RULE not in writer._system(plan([scene(["x"])], 10)),
   "the wardrobe rule from rules_v 11, an older plan's text word for word")
BAD = ["She walks on, her jacket draped over her shoulders.", "Her black jacket slung over one shoulder, she sings.",
       "A long scarf flutters behind her as she sings.", "Her coat billowing in the wind, she faces the camera.",
       "She sings barefoot on the wet stones.", "She sings in her brown dress under the neon.",
       "She sings, her white boots splashing in a puddle."]
GOOD = ["She sings to the camera, a slight sway of the shoulders.", "Her red hair moves over her shoulders in the wind.",
        "She sings in her light blue dress under the neon.", "Her black heels click on the wet pavement as she sings.",
        "Neon light falls on her shoulders."]
for b in BAD:
    p = plan([scene([b])])
    ok(prompts.wardrobe_problem(p, p["scenes"][0]) is not None, f"flagged: {b}")
for b in GOOD:
    p = plan([scene([b])])
    ok(prompts.wardrobe_problem(p, p["scenes"][0]) is None, f"left alone: {b}")
p = plan([scene(["She sings barefoot on the warm sand."])], idea="Девушка босиком на пляже поёт")
ok(prompts.wardrobe_problem(p, p["scenes"][0]) is None, "barefoot the idea asked for")
p = plan([scene([BAD[0]])], rules_v=10)
ok(prompts.wardrobe_problem(p, p["scenes"][0]) is None, "rules_v 10: not asked")
p = plan([scene(["A long scarf flutters on the railing."], shot="insert", framing="detail", who=[])])
ok(prompts.wardrobe_problem(p, p["scenes"][0]) is None, "an insert has no hero to dress")
p = plan([scene(["She sings."])])
p["cast"][0]["outfit_en"] = "A white blouse, a denim jacket draped over her shoulders, black ankle boots."
ok(any("loose or flying" in x for x in prompts.cast_problems(p)), "the outfit itself: a jacket over the shoulders is sent back")
p["cast"][0]["from_actor"] = True
p["cast"][0]["en"] = HERO["en"]
ok(not any("loose or flying" in x for x in prompts.cast_problems(p)), "a library actor's outfit is the user's")
# the code's last word
p = plan([scene(["She sings to the camera, her jacket draped over her shoulders.", "Her lips move with the words, eyes open."],
                ru="Она поёт в камеру. Куртка наброшена на плечи и развевается на ветру.")])
p["scenes"][0]["problems"] = prompts.scene_problems(p, p["scenes"][0])
ok(writer._settle_wardrobe(p), "settled")
s0 = p["scenes"][0]
ok(s0["beats_en"] == ["Her lips move with the words, eyes open."] and prompts.wardrobe_problem(p, s0) is None, f"the loose garment's beat is cut: {s0['beats_en']}")
ok(s0["ru"] == "Она поёт в камеру.", f"the Russian too: {s0['ru']}")
p = plan([scene(["She sings in her brown dress under the neon."])])
ok(not writer._settle_wardrobe(p) and prompts.wardrobe_problem(p, p["scenes"][0]), "another colour: left marked for the user")
# the outfit in a held scene's prompt
held = scene(["She sings to the camera."], start_photo="frame.png", framing="full")
p = plan([held])
txt = prompts.outfit_hold(p, p["scenes"][0])
ok("black stiletto heels" in txt and txt.startswith("The heroine wears the same outfit"), f"outfit_hold: {txt}")
ok(prompts.outfit_hold(plan([copy.deepcopy(held)], 10), held) == "", "rules_v 10: nothing")
p["scenes"][0]["frame"] = {"empty": False}
comp = prompts.compose(p, p["scenes"][0])
if prompts.held(p, p["scenes"][0]):
    ok("black stiletto heels" in comp and comp.count("stiletto") == 1, "a scene held on its picture carries the outfit once")
else:
    ok("stiletto" in comp, "a scene from words carries the outfit (lock_text)")
p10 = plan([copy.deepcopy(held)], 10)
ok("wears the same outfit" not in prompts.compose(p10, p10["scenes"][0]), "an older plan's prompt word for word")
ins = scene(["A neon sign reflects in a puddle."], shot="insert", framing="detail", who=[], start_photo="frame.png", frame={"empty": True})
p = plan([ins])
ok("wears the same outfit" not in prompts.compose(p, p["scenes"][0]), "an empty insert: no outfit")

# ---------------------------------------------------------------------------------------------------------------
print("5. a singer close up does not walk fast; a jump after the warm-up is cut off")
p = plan([scene(["The red-haired woman walks briskly toward the camera down a narrow wet alley.", "She sings."])])
ok(prompts.walk_problem(p, p["scenes"][0]) is not None, "«walks briskly toward the camera» in a medium singing shot: sent back")
p = plan([scene(["She walks slowly toward the camera, singing."], seconds=2.07)])
ok(prompts.walk_problem(p, p["scenes"][0]) is not None, "any walk in a 2 s singing medium shot")
p = plan([scene(["She walks slowly toward the camera, singing."], seconds=6.2)])
ok(prompts.walk_problem(p, p["scenes"][0]) is None, "a slow walk in a 6 s scene is fine")
p = plan([scene(["She strides toward the camera."], shot="perform", framing="wide", seconds=2.0)])
ok(prompts.walk_problem(p, p["scenes"][0]) is None, "a wide shot without singing may walk")
p = plan([scene(["The red-haired woman walks briskly toward the camera down a narrow wet alley.", "Neon reflects at her feet as she sings."])])
ok(writer._settle_walk(p) and prompts.walk_problem(p, p["scenes"][0]) is None
   and p["scenes"][0]["beats_en"][0] == "The red-haired woman takes a slow step toward the camera down a narrow wet alley.",
   f"settled: {p['scenes'][0]['beats_en'][0]}")
ok(prompts.walk_problem(plan([scene(["She runs."])], 10), scene(["She runs."])) is None, "rules_v 10: not asked")
ok("walks briskly" not in writer._clip_rules(plan([scene(["x"])], 10)) and writer.CLIP_SING_WALK_V11 in writer._clip_rules(plan([scene(["x"])])),
   "the writer is told from rules_v 11")

tmp = Path(tempfile.mkdtemp(prefix="test_trial_fixes_"))
mp4 = tmp / "take.mp4"
FR = edit.FRAME


def head(problems: list[dict], first_in: float = 8 * FR, length: float = 65 * FR, want: float = 2.069) -> float:
    mp4.with_suffix(".checks.json").write_text(json.dumps({"version": 2, "problems": problems}), encoding="utf-8")
    return edit.past_head_cut(mp4, first_in, length, want)


ok(abs(head([{"code": "cut", "at": 0.417, "length": 0, "value": 49.5}]) - edit._frame(0.417)) < 1e-6, "the trial's jump 2 frames after the warm-up: cut off")
ok(head([{"code": "cut", "at": 1.2, "length": 0, "value": 49.5}]) == 8 * FR, "a jump in the middle: the montage cannot hide it")
ok(head([{"code": "cut", "at": 0.5, "length": 0, "value": 49.5}], want=2.4) == 8 * FR, "no slack left for the bar: as it was")
ok(head([{"code": "blur", "at": 0.4, "length": 0.2, "value": 0.2}]) == 8 * FR, "only a cut")
ok(edit.past_head_cut(tmp / "none.mp4", 0.333, 2.7, 2.0) == 0.333, "no checks: as it was")
key = "k1"
(tmp / "scenes").mkdir()
(tmp / "scenes" / f"{key}.checks.json").write_text(json.dumps({"problems": [{"code": "cut", "at": 0.417}]}), encoding="utf-8")
item = {"id": "s", "index": 0, "name": "S", "chain": 0, "kind": "new", "from": None, "chosen": 1, "want": 2.069, "pre": round(8 * FR, 4),
        "unshot": 65, "shot": {"key": key, "file": f"scenes/{key}.mp4", "png": "", "src": str(tmp / "scenes" / f"{key}.mp4")}, "takes": []}
real_len = edit.shot_seconds
edit.shot_seconds = lambda path, unshot=None: 65 * FR
try:
    lay = edit.lay([item], {}, tmp)
    ok(abs(lay["clips"][0]["in"] - edit._frame(0.417)) < 1e-6 and abs(lay["clips"][0]["out"] - lay["clips"][0]["in"] - 2.069) < FR,
       f"the montage begins the clip after the jump and still plays its bar ({lay['clips'][0]['in']} - {lay['clips'][0]['out']})")
    lay = edit.lay([item], {"clips": [{"id": "s", "scene": "s", "in": 0.5}]}, tmp)
    ok(lay["clips"][0]["in"] == 0.5, "the user's own trim wins")
finally:
    edit.shot_seconds = real_len

# ---------------------------------------------------------------------------------------------------------------
print("3. a place's picture is not a portrait")
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()
g = {"rev": 0, "nodes": [
    {"id": "hp", "type": "picture", "position": {"x": 0, "y": 0}, "data": {"model": "krea2", "title": "Герой: портрет",
                                                                          "prompt": "A portrait of a red-haired woman."}},
    {"id": "pl", "type": "picture", "position": {"x": 0, "y": 300}, "data": {"model": "krea2", "place": "16854d4a", "title": "Место: Узкий переулок",
                                                                            "prompt": "Photorealistic cinematic establishing shot of an empty location with nobody in it: a neon alley."}},
    {"id": "pw", "type": "picture", "position": {"x": 0, "y": 600}, "data": {"model": "krea2",
                                                                            "prompt": "A wide neon street at night, wet asphalt, no people."}},
    {"id": "f1", "type": "picture", "position": {"x": 300, "y": 0}, "data": {"model": "flux2", "prompt": "Frame 1"}},
    {"id": "f2", "type": "picture", "position": {"x": 300, "y": 300}, "data": {"model": "flux2", "prompt": "Frame 2 - an insert"}},
    {"id": "f3", "type": "picture", "position": {"x": 300, "y": 600}, "data": {"model": "flux2", "prompt": "Frame 3"}}],
    "edges": [{"id": "e1", "source": "hp", "sourceHandle": "image", "target": "f1", "targetHandle": "ref"},
              {"id": "e2", "source": "pl", "sourceHandle": "image", "target": "f1", "targetHandle": "ref"},
              {"id": "e3", "source": "pl", "sourceHandle": "image", "target": "f2", "targetHandle": "ref"},
              {"id": "e4", "source": "pw", "sourceHandle": "image", "target": "f3", "targetHandle": "ref"}]}
pr = graph_io.new_project("places", "9:16", g=g)
c = graph.Ctx(projects.load(pr["id"]), graph.load(pr["id"]))
ok(graph.picture_judge(c, "hp", None) == {"mode": "portrait"}, "the hero's portrait wired first into a frame: one face wanted")
ok(graph.picture_judge(c, "pl", None) is None and not graph.feeds_face(c, "pl"), "the clip writer's «Место» first into an insert's frame: drawn once, no face")
ok(graph.picture_judge(c, "pw", None) is None, "a user's picture of an empty street: drawn once")
ok(graph.place_picture({"prompt": "A portrait of a woman in a red coat."}) is False, "a portrait's words are not a place")

print("\n7. canvas / LTX scenes held on a picture carry the outfit, footwear included; inserts do not")
from app.planner import model_prompts  # noqa: E402
from app import frames  # noqa: E402
hero_sc = scene(["She sings to the camera."], start_photo="frame.png", framing="full")
waist_sc = scene(["She sings to the camera."], start_photo="frame.png", framing="medium")
ins_sc = scene(["Raindrops ripple in a puddle."], shot="insert", framing="detail", who=[], start_photo="frame.png", frame={"empty": True})
pp = plan([hero_sc, ins_sc, waist_sc])
for card in ("ltx23", "ltx25"):
    t0 = model_prompts.for_model(card, pp, pp["scenes"][0])
    t1 = model_prompts.for_model(card, pp, pp["scenes"][1])
    ok("black stiletto heels" in t0 and "light blue" in t0, f"{card}: the hero scene has outfit and footwear: {t0[:260]}")
    ok("stiletto" not in t1 and "light blue" not in t1, f"{card}: the insert has none: {t1[:200]}")
    t2 = model_prompts.for_model(card, pp, pp["scenes"][2])
    # GPU trial 2026-12-12: shoes named in a waist-up scene tilted the camera down to the feet
    ok("light blue" in t2 and "stiletto" not in t2 and "heel" not in t2, f"{card}: a waist-up scene: the dress, no footwear: {t2[:260]}")
old = plan([copy.deepcopy(hero_sc)], 10)
ok("stiletto" not in model_prompts.for_model("ltx23", old, old["scenes"][0]), "rules_v 10: as it was")
# the frame: wide shots carry the footwear, a waist-up frame leaves the shoes out on purpose (a shoe word drew the whole figure)
wide_sc = scene(["She walks along the street."], shot="perform", framing="wide", sung=[], voice=0.0)
pw = plan([wide_sc])
ok("stiletto" in frames.prompt_of(pw, pw["scenes"][0], ["The heroine"], False, False, [HERO["outfit_en"]], "wide"), "a wide frame has the footwear")
ok("stiletto" not in frames.prompt_of(pp, pp["scenes"][0], ["The heroine"], False, False, [HERO["outfit_en"]], "medium"), "a waist-up frame has none")


print("\n8. an insert names nobody: no outfit, no lips (canvas frames carry no `empty` flag)")
ins8 = scene(["Raindrops fall into a large puddle, creating ripples."], shot="insert", framing="detail", start_photo="frame.png")
p8 = plan([ins8])
for card in ("ltx23", "ltx25"):
    t8 = model_prompts.for_model(card, p8, p8["scenes"][0])
    ok("light blue" not in t8 and "lips" not in t8 and "heroine" not in t8.lower(), f"{card}: insert without anyone: {t8[:300]}")
ok(prompts.nobody(p8, p8["scenes"][0]), "an insert is nobody's from rules_v 10")
p9 = plan([copy.deepcopy(ins8)], 9)
ok(not prompts.nobody(p9, p9["scenes"][0]) or prompts.no_cast(p9, p9["scenes"][0]), "rules_v 9: as it was")

print("\n9. night 2026-12-12: a close scene's outfit has no bottom and no dangling «and scuffed»; a place's sign is a light")
o9 = "A faded, heavy denim work shirt, dark khaki trousers, and scuffed, sturdy leather work boots."
mc = prompts._outfit_in_frame(o9, "medium_close")
ok("trousers" not in mc and "scuffed" not in mc and "boots" not in mc and "shirt" in mc, f"medium close-up: {mc}")
md = prompts._outfit_in_frame(o9, "medium")
ok("trousers" in md and "scuffed" not in md and not md.rstrip().endswith("and"), f"medium: {md}")
ok(prompts._outfit_in_frame(o9, "full") == o9, "full: as written")
from app import places as places9
x9 = {"en": "A roadside motel with the harsh glow of a flickering red neon sign."}
ok("sign" not in places9.prompt_of({"rules_v": 12}, x9) and "light" in places9.prompt_of({"rules_v": 12}, x9), "rules_v 12: the sign is a light")
ok("neon sign" in places9.prompt_of({"rules_v": 11}, x9), "rules_v 11: as it was")
from app import checks as checks9
ok("lost" in checks9.SEVERE and checks9.CHECKS_VERSION >= 3, "the face that leaves the frame is severe")

print("\n10. beat clip captions: a function word leads into the next word, never glued to the one before")
from app import beatedit as be10
class G10: t0 = 0.0; dur = 30.0; beat = 0.46
def W10(ws):
    return [{"start": k * 0.32, "end": k * 0.32 + 0.3, "word": w} for k, w in enumerate(ws)]
caps = [g[2] for g in be10.caption_groups(W10(["never", "say", "goodbye", "be", "on", "my", "way"]), G10())]
ok("GOODBYE BE" not in caps and "GOODBYE" in caps, f"«goodbye» alone: {caps}")
caps = [g[2] for g in be10.caption_groups(W10(["watch", "the", "city", "die"]), G10())]
ok("WATCH THE" not in caps and "THE CITY" in caps, f"«the city»: {caps}")

print("\n11. an empty insert's hold line names no people (rules_v 12)")
ins11 = scene(["The warm light stretches across the sun-drenched pavement."], shot="insert", framing="detail", start_photo="frame.png")
p11 = plan([ins11], 12)
for card in ("ltx23", "ltx25"):
    t11 = model_prompts.for_model(card, p11, p11["scenes"][0])
    ok("same people" not in t11 and "same place" in t11, f"{card}: {t11[:120]}")
p11b = plan([copy.deepcopy(ins11)], 11)
ok("same people" in model_prompts.for_model("ltx23", p11b, p11b["scenes"][0]), "rules_v 11: as it was")

print("\n12. an outfit names its bottom or a one-piece (rules_v 12)")
mk12 = lambda o, v=12: {"rules_v": v, "mode": "one", "cast": [{"outfit_en": o, "gender": "female"}]}
ok(prompts.outfit_problem(mk12("A crisp, fitted white button-down shirt and dark brown leather ankle boots.")), "a shirt and boots: sent back")
ok(not prompts.outfit_problem(mk12("A white shirt, black jeans and white sneakers.")), "jeans: fine")
ok(not prompts.outfit_problem(mk12("A light blue sleeveless cotton dress, black heels.")), "a dress: fine")
ok(not prompts.outfit_problem(mk12("A white shirt and boots.", 11)), "rules_v 11: as it was")

print("\n13. an insert never shows the hero's hair or face (GPU trial Ciao Riviera)")
ok(prompts.body_part_in("A lock of her short, dark hair catches the intense sidelight."), "a lock of her hair: a body part")
ok(prompts.body_part_in("Her face glows in the last light."), "her face: a body part")
ok(not prompts.body_part_in("A silver hair clip lies on the café table."), "a hair clip on a table: an object")
ok(prompts.BODY_PARTS_RU.search("Она смотрит на свои тёмные волосы"), "волосы: a body part in Russian")
ok(not prompts.BODY_PARTS_RU.search("Яркие жёлтые лимоны стоят на столике кафе"), "lemons: fine")

print("\n" + ("all passed" if not failed else f"{failed} FAILED"))
sys.exit(1 if failed else 0)
