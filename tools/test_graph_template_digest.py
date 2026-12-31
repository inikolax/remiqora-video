r"""The templates list carries a digest for the home's cards (graph_io.digest): `mini` - the nodes by layers, `needs` -
the empty inputs the user brings. Built-in templates are read as the server serves them; no GPU, no LLM.

    .venv\Scripts\python.exe tools\test_graph_template_digest.py
"""
from __future__ import annotations

import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):   # a Windows console in cp1251 has no «→»: printed as UTF-8, never a crash
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import graph_io  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


def node(i, t, **data):
    return {"id": i, "type": t, "position": {"x": 0, "y": int(i[1:]) * 10 if i[1:].isdigit() else 0}, "data": data}


def edge(a, b):
    return {"id": a + b, "source": a, "target": b}


print("a made-up graph")
d = graph_io.digest([node("n1", "song", title="x"), node("n2", "idea", text="a story"), node("n3", "clip_writer"), node("n4", "note"),
                     node("n5", "scene"), node("n6", "scene"), node("n7", "output")],
                    [edge("n1", "n3"), edge("n2", "n3"), edge("n3", "n5"), edge("n3", "n6"), edge("n5", "n7"), edge("n6", "n7")])
ok([[x["type"] for x in c] for c in d["mini"]] == [["song", "idea"], ["clip_writer"], ["scene"], ["output"]], "layers by the longest path, the note left out")
ok(d["mini"][2] == [{"type": "scene", "n": 2}], "two scenes in one layer are one entry with n=2")
ok(d["needs"] == ["song"], "an empty song is asked for, an idea with text is not")

d = graph_io.digest([node("n1", "footage"), node("n2", "footage", file="a.mp4")], [])
ok(d["needs"] == ["footage"], "an own video without a file is asked for")

print("a long chain is cut to five layers, the last one kept")
chain = [node(f"n{i}", "scene") for i in range(1, 10)]
d = graph_io.digest(chain, [edge(f"n{i}", f"n{i + 1}") for i in range(1, 9)])
ok(len(d["mini"]) == 5, "five layers at most")

print("a loop does not hang")
d = graph_io.digest([node("n1", "scene"), node("n2", "scene")], [edge("n1", "n2"), edge("n2", "n1")])
ok(bool(d["mini"]), "answers")

print("the built-in templates")
tp = {t["id"]: t for t in graph_io.templates()}
ok(all("mini" in t and "needs" in t for t in tp.values()), "every template has both")
ok(tp["song-clip"]["needs"] == ["song", "hero"] or set(tp["song-clip"]["needs"]) >= {"song"}, "«Песня → клип» asks for a song")
ok(tp["music-video"]["needs"] == ["track"], "a clip to your own track asks for the track")
ok(tp["animate-photo"]["needs"] == ["photo"], "animate a photo asks for the photo")
ok(tp["idea-writer"]["needs"] == [], "a template with its own idea asks for nothing")
ok("idea" in tp["idea-writer"]["sample"], "and says its idea is an example to replace")
ok(not set(tp["song-clip"]["sample"]) & set(tp["song-clip"]["needs"]), "a type is asked for or is an example, never both")
ok(all(len(t["mini"]) <= 5 and all(len(c) <= 3 for c in t["mini"]) for t in tp.values()), "the picture stays small")
print("«Человек, одежда, место»")
op = tp.get("outfit-place")
ok(op is not None, "the template is listed")
ok(op and op["order"] == 5.2 and tp["face-photo"]["order"] < 5.2, "after «Одно лицо», order 5.2")
ok(op and op["needs"] == ["photo"], "it asks for photos")
ok(op and sum(1 for n in op["nodes"] if n["type"] == "photo" and not (n["data"].get("file"))) == 3, "three empty photo nodes")
ok(op and sum(1 for n in op["nodes"] if n["type"] == "scene") == 2 and any(n["type"] == "output" for n in op["nodes"]), "two scenes, an output")
ok(op and op["mini"][0][0] == {"type": "photo", "n": 3}, "the first layer starts with the three photos")
print("FAILED" if failed else "all ok", failed or "")
sys.exit(1 if failed else 0)
