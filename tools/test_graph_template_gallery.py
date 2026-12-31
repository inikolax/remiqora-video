r"""The templates gallery's data (graph_io.gallery, app/graph_templates/meta/gallery.json): every built-in template has
tags and a purpose in both languages, the counts the card's GPU time is made of, and GET /api/graph/templates
serves them while the old fields stay. No GPU, no LLM.

    .venv\Scripts\python.exe tools\test_graph_template_gallery.py
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):   # a Windows console in cp1251 has no «→»: printed as UTF-8, never a crash
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import graph_io, i18n  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


def node(i, t, **data):
    return {"id": i, "type": t, "position": {"x": 0, "y": 0}, "data": data}


print("gallery() of a made-up template")
g = graph_io.gallery({"nodes": [node("a", "photo"), node("b", "picture"), node("c", "picture", model="flux2"), node("d", "scene"),
                                 node("e", "scene", seconds=3), node("f", "note"), node("g", "output")],
                      "edges": [{"source": "a", "target": "d", "targetHandle": "faces"}]},
                     {"tags": ["photo", "nonsense"], "purpose": {"ru": "Зачем", "en": "Why"}, "steps": {"ru": ["раз", "два"], "en": ["one"]},
                      "cover": "idea:x"})
ok(g["tags"] == ["photo"], "unknown tags are dropped")
ok(g["scenes"] == 2 and g["seconds"] == 8 and g["pictures"] == 2, "two scenes, 5 + 3 s, two pictures")
ok(g["models"] == ["krea2", "flux2", "ref2va"], "a picture without a model is Krea 2; a faces link is Ref2VA")
ok(g["size"] == 6 and g["writer"] is False and g["story_seconds"] == 0, "the note is not counted, no writer")
ok(g["cover"] == "idea:x" and g["purpose"] in ("Зачем", "Why") and len(g["steps"]) in (1, 2), "cover, purpose, steps in one language")

print("a user's template with its own fields, a broken one")
g = graph_io.gallery({"tags": ["clip"], "purpose": "Мой", "nodes": [node("w", "writer", seconds=30, ref_photo=True)], "edges": []}, {})
ok(g["tags"] == ["clip"] and g["purpose"] == "Мой", "the template's own tags and purpose are read")
ok(g["writer"] and g["story_seconds"] == 30 and g["models"] == ["ref2va"], "a writer with a length and «лицо по фото»")
g = graph_io.gallery({"nodes": [{"type": "scene", "data": None}, "junk"], "edges": ["junk"], "steps": "not a list"}, {})
ok(g["scenes"] == 1 and g["seconds"] == 5 and g["steps"] == [], "bad data does not break it")

print("the shelf and a piece's stand-in")
piece = {"nodes": [node("s", "scene"), node("p", "prompt")], "edges": []}
g = graph_io.gallery(piece, {})
ok(g["shelf"] == "graph" and g["attach"] is None, "nothing said: a ready graph, no stand-in")
g = graph_io.gallery(piece, {"shelf": "piece", "attach": {"node": "s", "type": "scene", "extra": 1}})
ok(g["shelf"] == "piece" and g["attach"] == {"node": "s", "type": "scene"}, "a piece with its stand-in")
g = graph_io.gallery({**piece, "shelf": "hidden", "attach": {"node": "p", "type": "prompt"}}, {})
ok(g["shelf"] == "hidden" and g["attach"] == {"node": "p", "type": "prompt"}, "a user's template carries both itself")
for bad in ({"node": "s", "type": "photo"}, {"node": "x", "type": "scene"}, {"node": ["s"], "type": "scene"}, "s", None):
    ok(graph_io.gallery(piece, {"attach": bad})["attach"] is None, f"a wrong stand-in is null: {bad}")
ok(graph_io.gallery(piece, {"shelf": "other"})["shelf"] == "graph", "an unknown shelf is «graph»")

print("the built-in templates, both languages")
meta = graph_io.gallery_meta()
for lang in ("ru", "en"):
    tok = i18n.set_request(lang)
    try:
        tp = {t["id"]: t for t in graph_io.templates()}
    finally:
        i18n.reset_request(tok)
    built = {k: v for k, v in tp.items() if not v["own"]}
    ok(len(built) >= 24 and not any(k.startswith("_") or k == "gallery" for k in built), f"{lang}: {len(built)} templates, the meta file is not one")
    ok(set(meta) <= set(built), f"{lang}: every meta entry names a template")
    ok(all(t["tags"] and t["purpose"] and t["steps"] for t in built.values()), f"{lang}: every built-in has tags, purpose, steps")
    cyr = lambda s: any("а" <= ch.lower() <= "я" for ch in s)   # noqa: E731
    ok(all(cyr(t["purpose"]) == (lang == "ru") for t in built.values()), f"{lang}: purposes in {lang}")
    ok(all(t["cover"] == "" or t["cover"].startswith("idea:") for t in built.values()), f"{lang}: covers are ideas or none")
    ok(built["chain-3"]["scenes"] == 3 and built["chain-3"]["seconds"] == 15 and not built["chain-3"]["writer"], f"{lang}: chain of three = 3 scenes, 15 s")
    ok(built["fashion-walk"]["seconds"] == 20 and built["fashion-walk"]["models"][:1] == ["flux2"], f"{lang}: fashion walk = 5 × 4 s, FLUX.2")
    ok(built["writer-face"]["writer"] and "ref2va" in built["writer-face"]["models"], f"{lang}: writer + face is a writer with Ref2VA")
    ok(all(t["shelf"] in graph_io.SHELVES and "attach" in t for t in built.values()), f"{lang}: every built-in has a shelf")
    ok(all(k in t for t in built.values() for k in ("id", "name", "about", "own", "order", "nodes", "edges", "mini", "needs", "sample")),
       f"{lang}: the old fields stay")

ideas_ids = {r[0] for r in __import__("app.ideas", fromlist=["_ROWS"])._ROWS}
ok(all(v.get("cover", "idea:")[5:] in ideas_ids for v in meta.values() if v.get("cover")), "every idea cover names a known idea")


print("GET /api/graph/templates")
import app.main as main  # noqa: E402


def get(path: str, lang: str):
    out = {"status": 0, "body": b""}

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(msg):
        if msg["type"] == "http.response.start":
            out["status"] = msg["status"]
        elif msg["type"] == "http.response.body":
            out["body"] += msg.get("body", b"")
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "http", "path": path,
             "raw_path": path.encode(), "query_string": b"", "root_path": "", "client": ("127.0.0.1", 1), "server": ("testserver", 80),
             "headers": [(b"host", b"127.0.0.1"), (b"x-lang", lang.encode())]}
    asyncio.run(main.app(scope, receive, send))
    return out["status"], json.loads(out["body"] or b"null")


for lang in ("ru", "en"):
    st, body = get("/api/graph/templates", lang)
    one = next((t for t in body or [] if t.get("id") == "song-clip"), {})
    ok(st == 200 and isinstance(body, list), f"{lang}: 200, a list")
    ok(one.get("tags") == ["clip"] and one.get("cover") == "idea:yellow-dress" and one.get("writer") is True, f"{lang}: song-clip has its gallery fields")
    ok(one.get("purpose", "").startswith("Клип" if lang == "ru" else "A clip"), f"{lang}: its purpose in {lang}")

print("FAILED" if failed else "all ok", failed or "")
sys.exit(1 if failed else 0)
