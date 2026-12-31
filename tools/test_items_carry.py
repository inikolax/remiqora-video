r"""Library props reach the frames without the writer naming them (app/items.py unplaced / in_frame / carry /
writer_lines) without a GPU or an LLM - GPU test 2026-12-11: a bouquet wired to the clip writer reached no scene because
the writer named it only in a few shots. A prop is the first hero's: in their hands in every frame and scene of theirs,
unless the writer put it down somewhere (then only where it is named); a video without people carries nothing; the writer is told to show them.
The canvas's «Развернуть» with it: tools/test_home_items.py (canvas_carry, story_carry).

    .venv\Scripts\python.exe tools\test_items_carry.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import items  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


BOUQUET = {"id": "i-b", "name": "Букет", "kind": "prop", "group": "props", "desc_en": "a bouquet of red roses wrapped in kraft paper"}
CUP = {"id": "i-c", "name": "Чашка", "kind": "prop", "group": "props", "desc_en": "a white ceramic cup"}
DRESS = {"id": "i-d", "name": "Платье", "kind": "dress", "group": "clothes", "desc_en": "a red dress with white polka dots"}


def plan_of(*beats: str) -> dict:
    return {"mode": "one", "cast": [{"gender": "female", "outfit_en": "a black cocktail dress", "outfit_ru": "чёрное платье"}],
            "items": [json.loads(json.dumps(x)) for x in (DRESS, BOUQUET, CUP)],
            "scenes": [{"index": i, "kind": "new", "ru": "Сцена.", "beats_en": [b]} for i, b in enumerate(beats)]}


def run() -> None:
    print("unplaced and in_frame")
    p = plan_of("She walks along the promenade.", "A white cup stands on the table.")
    ok([x["id"] for x in items.unplaced(p)] == ["i-b"], "the bouquet is hers to hold, the cup the writer put on the table is not")
    s0, s1 = p["scenes"]
    ok([x["id"] for x in items.in_frame(p, s0, True)] == ["i-d", "i-b"], "the hero's frame: the dress and the bouquet, not the cup named elsewhere")
    ok([x["id"] for x in items.in_frame(p, s1, True)] == ["i-d", "i-b", "i-c"], "the frame that names the cup: it too")
    ok([x["id"] for x in items.in_frame(p, s0, False)] == [], "a frame without the hero: no unplaced prop")
    ok(items.unplaced({**p, "mode": "none"}) == [] and items.unplaced({**p, "scenes": []}) == [], "no people, or no scenes: nothing unplaced")
    h = plan_of("She holds the bouquet close.", "Her fingers cradle the bouquet.")
    ok([x["id"] for x in items.unplaced(h)] == ["i-b", "i-c"], "named in her hands: hers in every frame (GPU test: one close-up of her hands)")
    ok(items.placed(BOUQUET, plan_of("The bouquet lies on the bench.")) and not items.placed(BOUQUET, plan_of("She stands on the steps, the bouquet resting in her arms.")),
       "put down with nobody in the sentence: placed")
    print("carry")
    items.carry(p)
    c = p["cast"][0]
    ok(c["outfit_en"] == "a black cocktail dress, holding a bouquet of red roses wrapped in kraft paper" and c["items_carried"] == ["i-b"],
       f"the bouquet into the hero's hands ({c['outfit_en']!r})")
    ok(c["outfit_ru"] == "чёрное платье, в руках Букет", "the Russian outfit says it too")
    items.carry(p)
    ok(c["outfit_en"].count("bouquet") == 1, "carried once, again and again")
    q = plan_of("The bouquet of roses lies on the bench.")
    items.carry(q)
    ok("bouquet" not in q["cast"][0]["outfit_en"] and q["cast"][0]["items_carried"] == ["i-c"], "a prop the writer put down: not added (the cup, named nowhere, is)")
    r = plan_of("She dances on the rooftop.", "The bouquet catches the last light.")
    r["scenes"][1]["who"] = []   # a clip's insert without the hero names it (GPU test 2026-12-11)
    ok([x["id"] for x in items.unplaced(r)] == ["i-b", "i-c"], "named in an insert, not put down: still hers to hold")
    ok([x["id"] for x in items.in_frame(r, r["scenes"][1], False)] == ["i-b"], "... and the insert's own frame keeps it")
    print("the writer's brief")
    t = items.writer_lines(plan_of("x"))
    ok("They must be seen" in t and "every scene they are in" in t and "«bouquet»" in t, "the writer is told: the hero has them in every scene")
    t = items.writer_lines({**plan_of("x"), "mode": "none"})
    ok("They must be seen" in t and "character 1" not in t.split("objects")[1], "a video without people: shown where they are")


if __name__ == "__main__":
    run()
    print("FAILED: %d" % failed if failed else "all passed")
    sys.exit(1 if failed else 0)
