"""The prompt issues 4-7, without a GPU or an LLM (writer.RULES_V 14): spoken lines push no action out of the timeline
(prompts.lines_timeline), lighting words are no change of clothes, WAN keeps the actions of a row with speech
(videomodels._silent), only explicit signage becomes lights and never in quoted words (model_prompts.no_signs); an
older plan's prompts - and so its shots' keys - as they were.

    .venv\\Scripts\\python.exe tools\\test_issues_prompts.py
"""
from __future__ import annotations

import itertools
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import graph, projects, render, videomodels  # noqa: E402
from app.planner import model_prompts, prompts  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


def times(text: str) -> list[tuple[int, int, str]]:
    out = []
    for row in text.split("\n"):
        m = re.match(r"\[(-?\d+)s-(-?\d+)s\] ", row)
        a, b = m.groups()
        out.append((int(a), int(b), row[m.end():]))
    return out


def old(beats, lines, seconds, spoken="English") -> str:
    return prompts.lines_timeline(beats, lines, seconds, spoken, keep_all=False)


print("4. every action stays in the timeline")
beats = ["She grips a spoon.", "The spoon bends.", "She holds up the bent spoon."]
line = [("The heroine", "", "This is a very strong pudding.")]
text = prompts.lines_timeline(beats, line, 5, "English")
ok(all(text.count(b) == 1 for b in beats), "the issue's scene: the three actions, once each")
ok([t[2] for t in times(text)][1] == 'The spoon bends. The heroine says, in English: "This is a very strong pudding."',
   "the middle one shares the line's seconds, the action first")
ok("The spoon bends." not in old(beats, line, 5), "before rules_v 14: dropped, as it was")

BEATS = [f"Action number {k}." for k in range(1, 6)]
TEXTS = ["Yes.", "This is a very strong pudding.", "Follow me to the far end of the old stone pier before the tide comes in tonight.",
         "No."]
bad, same, combos = [], 0, 0
for seconds, n, m in itertools.product(range(1, 16), range(6), range(5)):
    for texts in itertools.permutations(TEXTS, m) if m < 3 else [TEXTS[:m], TEXTS[::-1][:m]]:
        if not n and not m:
            continue
        b, lines = BEATS[:n], [(f"Character {k + 1}", "", t) for k, t in enumerate(texts)]
        text, combos = prompts.lines_timeline(b, lines, seconds, "English"), combos + 1
        rows = times(text)
        said = [f'"{t}"' for t in texts]
        at = [text.find(x) for x in b]
        covered = rows[0][0] == 0 and rows[-1][1] == seconds and all(x[1] == y[0] for x, y in zip(rows, rows[1:]))
        if not (covered and all(y > x for x, y, _ in rows) and all(text.count(x) == 1 for x in b) and at == sorted(at)
                and all(text.count(s) >= texts.count(s[1:-1]) for s in said)):
            bad.append((seconds, n, m, text))
        if not m:
            continue
        was = old(b, lines, seconds)
        if all(was.count(x) == 1 for x in b) and times(was)[-1][1] == seconds and all(y > x for x, y, _ in times(was)):   # nothing lost
            same += 1
            if was != text:
                bad.append(("differs", seconds, n, m, was, text))
for x in bad[:5]:
    print("     ", x)
ok(not bad and same > 300, f"{combos} combinations: whole length, contiguous, every action once in order; {same} that fitted - word for word")

plan = {"mode": "one", "cast": [{"gender": "female", "age": 27, "en": "a woman", "outfit_en": "a coat"}], "style_en": "night",
        "prompt_v": prompts.PROMPT_V, "rules_v": 14}
s = {"index": 0, "kind": "new", "beats_en": beats, "who": [1], "framing": "medium", "camera": "static", "place_en": "A kitchen.",
     "lines": [{"who": 1, "text": "This is a very strong pudding.", "how": ""}], "id": "a"}
p13 = {**plan, "rules_v": 13}
ok("The spoon bends." in prompts.compose(plan, s) and "The spoon bends." not in prompts.compose(p13, s), "a new plan's prompt has it; rules_v 13 as it was")
bare, lines = prompts.split_lines(plan, s)
ok(prompts.weave_lines(bare, lines, 5, prompts.plan_lang_name(plan)) == prompts.compose(plan, s), "the graph weaves a new plan's scene word for word")
bare13, lines13 = prompts.split_lines(p13, s)
ok(prompts.weave_lines(bare13, lines13, 5, prompts.plan_lang_name(p13), keep_all=False) == prompts.compose(p13, s),
   "... and an older plan's scene as before (graph.earlier_texts finds its shot)")

print("5. lighting words are no change of clothes")


def outfit(place: str, beat: str = "She looks up.") -> bool:
    sc = {**s, "lines": [], "beats_en": [beat], "place_en": place}
    return any("outfit never changes" in x for x in prompts.scene_problems(plan, sc))


lit = ["A small workshop lit by cool blue overhead strip lights.", "A strip light hums.", "LED strip lighting along the wall.",
       "Pink strip-lights.", "Red light strips on the floor.", "Strips of LED lights frame the door."]
ok(not any(outfit(x) for x in lit), "six lighting places: no warning")
worn = ["The man in the light strips off his jacket.", "She strips off her coat.", "Under strip lights, he removes his jacket.",
        "He strips to the waist.", "She takes off her hat in the strip light."]
ok(all(outfit("A room.", x) for x in worn), "real undressing still warns")

print("6. WAN keeps the action of a row with speech")
wan = videomodels.card("wan5b")
SAID = 'Character 1 says, in English: "We are ready."'
for row, want in [
    (f"He nods. {SAID}", "He nods."),
    (f"{SAID} He nods.", "He nods."),
    ('He nods and says, in English: "We are ready."', "He nods."),
    ('He nods, then says: "Go."', "He nods."),
    ('He nods and then quietly says: "Go."', "He nods."),
    (f"He nods and the woman in the red coat says softly: {chr(171)}Go.{chr(187)}", "He nods."),
    ("She turns and asks: “Why?” Then she leaves.", "She turns. Then she leaves."),
    ('He says: "Hi." and waves.', "He waves."),
    ('He nods and says: "Hi", then leaves.', "He nods, then leaves."),
    ('He nods and the woman says: "Hi" and waves.', "He nods. The woman waves."),
    ('She says: "Look" as the door opens.', "The door opens."),
    ('A man with black and white hair says: "Hi."', ""),
    ("Mr. Jones says: «Привет.» He sits down.", "He sits down."),
    ('Standing by the door, she says: "Bye."', "Standing by the door."),
    (SAID, ""),
    ('The heroine says, in Russian: "Он сказал ”да”, и всё. Пока!"', ""),
    ("The sign on the door: a red circle.", "The sign on the door: a red circle."),
    ("He reads two words: stop and go.", "He reads two words: stop and go."),
    ('Character 1 says, in English: "A." Character 2 shouts, in English: "B."', ""),
    ("Мужчина кивает: пора.", "Мужчина кивает: пора."),
]:
    got = videomodels.timeline_sentences(wan, f"[0s-5s] {row}")
    ok(got == want, f"{row!r} -> {got!r}")
row = f"[1s-5s] He nods. {SAID}"
ok(videomodels.timeline_sentences(wan, row, said=True) == "", "before rules_v 14: the whole row dropped, as it was")
ok(videomodels.timeline_sentences(videomodels.card("ltx23"), row).endswith('"We are ready."'), "LTX keeps the words")
prompt = f"A room.\n\nTimeline:\n{row}"
ok(render.said_prompt(wan, prompt) == "A room." and render.said_prompt(wan, videomodels.adapt(wan, prompt)) is None
   and videomodels.adapt(wan, "A room.") == "A room." and render.said_prompt(videomodels.card("ltx23"), prompt) is None,
   "a shot made with the dropped row is found by its old words")

long = {**s, "beats_en": beats, "lines": [{"who": 1, "text": TEXTS[2], "how": ""}]}
ok(all(b in model_prompts.for_model("wan5b", plan, long) for b in beats), "a new plan's WAN prompt: every action, lines or not")
ok("The spoon bends." not in model_prompts.for_model("wan5b", p13, long), "rules_v 13: as it was")

print("7. only signage becomes lights, quoted words stay")
new = lambda t: model_prompts.no_signs(t, plan)  # noqa: E731
for t, want in [
    ("The artist signs the canvas.", None),
    ('He says, in English: "Follow the signs to the beach."', None),
    ("She says: “A neon sign” and «billboards».", None),
    ("The man at the bar signs a napkin.", None),
    ("The clerk at the shop signs his name.", None),
    ("A sign by the road, signs of spring.", None),
    ("magenta signage", "magenta lights"),
    ("a flickering red neon sign", "a flickering red light"),
    ("a neon motel sign over the door", "a light over the door"),
    ("a neon pharmacy sign", "a light"),
    ("Neon signs and billboards.", "lights and lights."),
    ("shop signs, a road sign, the cafe sign", "lights, a light, the light"),
]:
    got = new(t)
    ok(got == (want or t), f"{t!r} -> {got!r}")
ok(model_prompts.no_signs("The artist signs the canvas.", p13) == "The artist lights the canvas.", "rules_v 13: as it was")
sc = {**s, "lines": [], "beats_en": ["The artist signs the canvas."]}
ok(all("signs the canvas" in model_prompts.for_model(m, plan, sc) for m in ("ltx23", "ltx25", "wan5b")), "a new plan's LTX and WAN prompts keep the verb")

print("a canvas shot made before rules_v 14 is found, not shot again")
with tempfile.TemporaryDirectory() as tmp:
    projects.ROOT = Path(tmp)
    pid = projects.create({})["id"]
    words = [{"who": "The woman", "how": "", "text": "This is a very strong pudding."}]
    hand = "A kitchen.\n\nTimeline:\n" + "\n".join(f"[{k}s-{k + 1}s] {b}" for k, b in enumerate(beats))
    for model in ("h3", "wan5b"):
        g = {"nodes": [{"id": "p", "type": "prompt", "data": {"text": hand, "lines": words}}, {"id": "n", "type": "scene", "data": {"model": model, "takes": [7]}}],
             "edges": [{"source": "p", "sourceHandle": "text", "target": "n", "targetHandle": "prompt"}]}
        proj = projects.load(pid)
        a = graph.evaluate_node(graph.Ctx(proj, g), "n")
        ok(a.state == "todo" and all(b in a.text for b in beats), f"{model}: a new shot takes every action")
        c = graph.Ctx(proj, g)
        was = graph.scene_text(c, "n", cut=True)
        card, w, h = graph.scene_card(c, c.by["n"])
        keyed = render.said_prompt(card, was) or was
        key = render.scene_key(keyed, 7, w, h, videomodels.frames(card, a.seconds), a.loras, None, [], card.id)
        shots = c.folder / "scenes"
        shots.mkdir(exist_ok=True)
        for f in render.shot_paths(shots, key):
            f.write_bytes(b"x")
        b = graph.evaluate_node(graph.Ctx(proj, g), "n")
        ok((b.state, b.key, b.text) == ("ready", key, was), f"{model}: the shot made with the earlier weaving is kept")

print(f"\n{'FAILED: ' + str(failed) if failed else 'all ok'}")
sys.exit(1 if failed else 0)
