r"""A frame's framing follows its shot (app/frames.py) without a GPU - GPU test 2026-12-11: every FLUX.2 Klein frame after
«Развернуть в сцены» came out full length although its prompt said «Medium shot» / «Close-up». Now the shot is said
first and where the frame ends after the action; a close-up or a medium shot leaves the shoes out of the outfit's words
and the shoes' picture out of its references (a close-up the bottom too); a wide shot keeps everything; a close-up of a
detail (bare feet) is a detail shot, not «head and shoulders»; a singer with a prop holds it.

    .venv\Scripts\python.exe tools\test_frame_framing.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import frames  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


OUTFIT = "a fitted black cocktail dress, gold earrings, black heels"


def plan_of(framing: str, beat: str, shot: str = "") -> tuple[dict, dict]:
    s = {"index": 0, "id": "s0", "kind": "new", "framing": framing, "beats_en": [beat], "place_en": "A seaside promenade at sunset.",
         "who": [0], **({"shot": shot} if shot else {})}
    plan = {"mode": "one", "style_en": "live-action golden hour", "rules_v": 7,
            "cast": [{"gender": "female", "age": 25, "en": "a woman of about 25, long dark wavy hair", "outfit_en": OUTFIT, "photo": "hero.png"}],
            "scenes": [s]}
    return plan, s


def helpers() -> None:
    print("what a frame shows")
    ok(frames.visible_outfit(OUTFIT, "medium") == "a fitted black cocktail dress, gold earrings", "medium: no shoes in the words")
    ok(frames.visible_outfit("a white shirt, blue jeans, white sneakers", "close") == "a white shirt", "close-up: no shoes, no bottom")
    ok(frames.visible_outfit(OUTFIT, "wide") == OUTFIT, "wide: the whole outfit")
    ok(frames.visible_outfit("a red dress, black boots, holding a bouquet of roses", "medium") == "a red dress, holding a bouquet of roses",
       "a thing carried stays")
    its = [{"id": "a", "kind": "dress"}, {"id": "b", "kind": "shoes"}, {"id": "c", "kind": "bottom"}, {"id": "d", "kind": "prop"}]
    ok([x["id"] for x in frames.visible_items(its, "medium")] == ["a", "c", "d"], "medium: the shoes' picture left out")
    ok([x["id"] for x in frames.visible_items(its, "close", {"beats_en": ["x"]})] == ["a"], "close-up: the shoes', the bottom's and the held prop's pictures left out")
    named = [{"id": "d", "kind": "prop", "group": "props", "name": "Букет", "desc_en": "a bouquet of sunflowers"}]
    ok(frames.visible_items(named, "close", {"beats_en": ["She smells the bouquet."]}) == named, "a close-up whose scene names the prop: it stays")
    ok(frames.visible_outfit("a red dress, holding a bouquet of roses", "close") == "a red dress", "close-up: nothing held below the frame in the words")
    ok([x["id"] for x in frames.visible_items(its, "wide")] == ["a", "b", "c", "d"] and frames.visible_items(its, "detail") == its,
       "wide and a detail shot: every item")
    ok(frames.detail_of("close", "The heroine's bare feet on the warm concrete.") == "feet", "a close-up of bare feet is a detail")
    ok(frames.detail_of("close", "She looks at her hands and smiles.") is None, "a close-up that names the face is not")
    ok(frames.detail_of("medium", "Her feet tap the floor.") is None, "only a close-up is a detail")


def prompts_by_shot() -> None:
    print("the frame's prompt by its shot")
    p, s = plan_of("medium", "The heroine walks along the promenade.")
    t = frames.prompt_of(p, s, ["The heroine"], True, False, [OUTFIT])
    lead = t.find(frames.FRAME_LEAD["medium"])
    ok(0 <= lead < t.find("The heroine is the person"), "medium: the shot said before the people and the outfit")
    ok(frames.FRAME_CUT["medium"] in t and t.find(frames.FRAME_CUT["medium"]) > t.find("Medium shot:"), "medium: where the frame ends, after the action")
    ok("heels" not in t and "black cocktail dress" in t, "medium: the dress said, the heels not")
    p, s = plan_of("close", "The heroine smiles at the camera.")
    t = frames.prompt_of(p, s, ["The heroine"], False, False, [OUTFIT])
    ok(t.find(frames.FRAME_LEAD["close"]) >= 0 and frames.FRAME_CUT["close"] in t and "heels" not in t, "close-up: said first, ends at the shoulders, no heels")
    p, s = plan_of("wide", "The heroine walks along the promenade.")
    t = frames.prompt_of(p, s, ["The heroine"], False, False, [OUTFIT])
    ok(frames.FRAME_LEAD["wide"] in t and "black heels" in t and "out of the picture" not in t, "wide: the whole figure, the heels said")
    p, s = plan_of("close", "The heroine's bare feet step on the warm concrete.")
    t = frames.prompt_of(p, s, ["The heroine"], False, False, [OUTFIT])
    ok("Close-up detail shot: only the feet fill the frame" in t and frames.DETAIL_CUT in t
       and "head and shoulders" not in t and frames.FRAME_LEAD["close"] not in t, "a close-up of the feet: a detail shot, not «head and shoulders»")
    p, s = plan_of("wide", "x", shot="sing")
    t = frames.prompt_of(p, s, ["The heroine"], False, False, [OUTFIT])
    ok(frames.FRAME_LEAD["medium"] in t and "heels" not in t and "hands are empty" in t, "a singer: medium at the widest, no heels, empty hands")
    things = [{"id": "b", "kind": "prop", "group": "props", "name": "Букет", "desc_en": "a bouquet of red roses"}]
    t = frames.prompt_of(p, s, ["The heroine"], False, False, [OUTFIT + ", holding a bouquet of red roses"], None, things, 1)
    ok("hands are empty" not in t and "holding only what is written here" in t and "bouquet" in t, "a singer with a prop: holds it, not «hands are empty»")


if __name__ == "__main__":
    helpers()
    prompts_by_shot()
    print("FAILED: %d" % failed if failed else "all passed")
    sys.exit(1 if failed else 0)
