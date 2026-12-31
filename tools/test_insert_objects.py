"""An insert / detail shot shows objects only, never a body part (rules_v 10, a trial: «heels stepping on
the pavement» drew a hand holding the shoe, «hands adjust the dress» drew strangers' hands), without a GPU or an LLM: the
writer's rules (clip and story), prompts.insert_body_problem in scene_problems, the code's last word (insert_object,
writer._settle_inserts) and older plans word for word.

    .venv\\Scripts\\python.exe tools\\test_insert_objects.py
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.llm import writer  # noqa: E402
from app.planner import prompts  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


HERO = {"name": "Нина", "kind": "person", "gender": "female", "age": 27, "en": "a woman of about 27 with long dark hair",
        "outfit_en": "a long red dress and high heels"}
BAD = ["Close-up of her high heels stepping on wet pavement.", "Her hands adjust the dress strap.",
       "Bare feet on warm sand.", "Her hands rest on the cold railing.", "Fingers trace the rim of a glass.",
       "Her lips part as she exhales a cloud of breath."]
GOOD = ["A neon sign reflected in a puddle, ripples crossing the light.", "Rain runs down a window pane, the city blurred behind it.",
        "A cup of coffee steams on the table.", "The city seen from above at night, car lights streaming.",
        "A dropped earring lies on the wet ground.", "A pair of heels abandoned on the floor, a shoe on its side.",
        "The hands of an old clock move slowly.", "Headlights sweep across a wet wall."]


def scene(beat: str, shot: str = "insert", **kw) -> dict:
    return {"index": 0, "kind": "new", "shot": shot, "framing": "detail", "camera": "static", "beats_en": [beat],
            "place_en": "A rainy city street at night, neon signs.", "to_en": "", "sound_en": "", "ru": "Вставка с деталью.", **kw}


def plan(scenes: list[dict], rules_v: int = 10, clip: bool = True, mode: str = "one") -> dict:
    for i, s in enumerate(scenes):
        s["index"] = i
    return {"mode": mode, "cast": [copy.deepcopy(HERO)] if mode != "none" else [], "scenes": scenes, "rules_v": rules_v,
            "clip": {"x": 1} if clip else None, "style_en": "live-action cinematic film, natural light.", "idea": "x", "lang": "ru"}


def rules() -> None:
    print("the writer's rules")
    ok(writer.RULES_V >= 10, "rules_v 10 or later")
    new, old = writer._clip_rules(plan([scene("x")], 10)), writer._clip_rules(plan([scene("x")], 9))
    ok("never a part of a body" in new and writer.CLIP_INSERT_V10 in new, "rules_v 10: an insert is objects only, with examples")
    ok("neon sign reflected in a puddle" in new, "the good examples are named")
    ok(writer.CLIP_INSERT in old and "never a part of a body" not in old, "rules_v 9: the old line word for word")
    none = writer._clip_rules(plan([scene("x")], 10, mode="none"))
    ok("never a part of a body" in none, "a clip without people: the same rule")
    ok("never a hand" in writer._system(plan([scene("x")], 10)) and "or a hand filling the frame" in writer._system(plan([scene("x")], 9)),
       "story writer: «detail» is an object from rules_v 10, a hand filling the frame before")


def detection() -> None:
    print("body parts named")
    for t in BAD:
        ok(prompts.body_part_in(t) is not None, f"flagged: {t}")
    for t in GOOD:
        ok(prompts.body_part_in(t) is None, f"left alone: {t}")


def problems() -> None:
    print("scene_problems")
    for t in BAD[:2]:
        pr = prompts.scene_problems(plan([scene(t)]), plan([scene(t)])["scenes"][0])
        ok(any(p.startswith("an insert or detail shows only objects") for p in pr), f"sent back: {t}")
    pl = plan([scene(GOOD[0])])
    ok(not any("only objects" in p for p in prompts.scene_problems(pl, pl["scenes"][0])), "a good insert passes")
    # a story's detail shot, not an "insert" kind
    sd = scene(BAD[1], shot="")
    pl = plan([sd], clip=False)
    ok(prompts.insert_body_problem(pl, pl["scenes"][0]) is not None, "a story's detail framing is checked too")
    sm = scene(BAD[1], shot="", framing="medium")
    pl = plan([sm], clip=False)
    ok(prompts.insert_body_problem(pl, pl["scenes"][0]) is None, "a medium shot may show hands")
    sg = scene(BAD[1], shot="perform", framing="close")
    pl = plan([sg])
    ok(prompts.insert_body_problem(pl, pl["scenes"][0]) is None, "a perform scene is not an insert")
    for kw, why in (({"source": "user"}, "the user's own scene"), ({"locked": True}, "a locked scene")):
        pl = plan([scene(BAD[0], **kw)])
        ok(prompts.insert_body_problem(pl, pl["scenes"][0]) is None, f"{why} is never touched")
    pl = plan([scene(BAD[0])], 9)
    ok(prompts.insert_body_problem(pl, pl["scenes"][0]) is None, "rules_v 9: as before")
    ok(prompts.problem_ru("an insert or detail shows only objects and the surroundings, never a body part ('hands'): x") != "", "a Russian reading")


def settle() -> None:
    print("the code's last word")
    pl = plan([scene(BAD[0]), scene(GOOD[0]), scene(BAD[1], shot="perform", framing="medium"), scene(BAD[2], place_en="A quiet beach at dawn.")])
    ok(writer._settle_inserts(pl), "something changed")
    s0, s1, s2, s3 = pl["scenes"]
    ok(prompts.body_part_in(" ".join(s0["beats_en"])) is None and "puddle" in s0["beats_en"][0], "heels -> the neon sign in a puddle of the street")
    ok(s0["to_en"] == s0["beats_en"][0] and "Неонов" in s0["ru"], "to_en and the Russian text follow")
    ok(s1["beats_en"] == [GOOD[0]], "a good insert is unchanged")
    ok(s2["beats_en"] == [BAD[1]], "a perform scene is unchanged")
    ok("wave" in s3["beats_en"][0].lower() and prompts.body_part_in(s3["beats_en"][0]) is None, "bare feet on a beach -> a wave on the sand")
    ok(not writer._settle_inserts(pl), "nothing left to change")
    pl = plan([scene(BAD[0], place_en="Somewhere strange.")])
    ok(writer._settle_inserts(pl) and prompts.body_part_in(pl["scenes"][0]["beats_en"][0]) is None, "no known place: plain light on the place")
    pl = plan([scene(BAD[0]), scene(BAD[1])])
    ok(writer._settle_inserts(pl, only={1}) and pl["scenes"][0]["beats_en"] == [BAD[0]], "`only` limits the scenes")
    # check() composes a prompt for every scene after the settle with no problem left
    pl = plan([scene(BAD[0])])
    pl["scenes"][0].update({"id": "s0", "chain": 0, "start": 0.0, "end": 4.0})
    writer._settle_inserts(pl)
    ok(not any("only objects" in p for p in prompts.scene_problems(pl, pl["scenes"][0])), "no body-part problem after the settle")


if __name__ == "__main__":
    rules()
    detection()
    problems()
    settle()
    print("FAILED" if failed else "ALL OK")
    sys.exit(1 if failed else 0)
