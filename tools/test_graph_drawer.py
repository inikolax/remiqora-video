"""A «Картинка»'s `drawer` belongs to its kind (`model`): a canvas saved with the FLUX a re-expansion left on a picture from
words keeps the picture it has (its key as before 2026-12-31), «Развернуть» takes the drawer off when it changes the kind,
and FLUX named by a script on a picture from words is FLUX's kind. No GPU.

    .venv\\Scripts\\python.exe tools\\test_graph_drawer.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401
from app import config, graph, graph_io, projects  # noqa: E402
config.PIC_TEXT_MODEL, config.PIC_REF_MODEL = "krea2", "flux2"   # not this machine's own choice
config.KREA_UNET, config.KREA_STEPS = "krea2_turbo_int8_convrot.safetensors", 8

failed = 0
OLD_KEY = "111f118307bb1606"   # what the studio before 4821dfe gave this picture at 1344x768


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


def pic(**d) -> dict:
    return {"id": "p", "type": "picture", "position": {"x": 0, "y": 0}, "data": {"prompt": "a lighthouse at dawn", "seed": 7, **d}}


def key(pid: str) -> str:
    c = graph.Ctx(projects.load(pid), graph.load(pid))
    c.pw, c.ph = 1344, 768
    return graph.evaluate_node(c, "p").key


def data(pid: str) -> dict:
    return graph.node(graph.load(pid), "p")["data"]


def raw(pid: str, *nodes: dict) -> None:
    """graph.json as the studio wrote it before the mark."""
    graph.path_of(pid).write_text(json.dumps({"rev": 3, "nodes": list(nodes), "edges": []}), encoding="utf-8")


def run() -> None:
    pid = graph_io.new_project("drawer", "16:9", g={"nodes": [pic()], "edges": []})["id"]
    try:
        print("a canvas saved before")
        for left in ("flux2", "flux3"):
            raw(pid, pic(model="krea2", drawer=left))
            ok(key(pid) == OLD_KEY and "drawer" not in data(pid), f"{left} left on a picture from words: taken off, the picture's key is the old one")
        raw(pid, pic(model="krea2", drawer="moss"))
        ok(data(pid)["drawer"] == "moss", "MOSS Image chosen on it stays")
        raw(pid, pic(model="flux2", drawer="flux3"))
        ok(data(pid) == pic(model="flux2", drawer="flux3")["data"], "FLUX.3 on a picture by reference stays")
        raw(pid, pic(model="krea2", drawer="flux3"))
        graph.update(pid, lambda g: None)
        ok(key(pid) == OLD_KEY and data(pid)["model"] == "krea2", "saved by the server: the same")
        raw(pid, pic(model="krea2", drawer="flux3"))
        graph.save(pid, {"nodes": [pic(model="krea2", drawer="flux3")], "edges": []}, 3)
        ok(key(pid) == OLD_KEY and "drawer" not in data(pid), "sent back by a page opened before: the same")

        print("a canvas saved now")
        graph.save(pid, {"nodes": [pic(drawer="flux3")], "edges": []}, None)
        ok(data(pid)["model"] == "flux2" and data(pid)["drawer"] == "flux3" and key(pid) != OLD_KEY, "a script names FLUX.3 on a picture from words: FLUX's kind, drawn by it")
        d = pic(model="flux2", drawer="flux3")["data"]
        graph.set_pic(d, {"model": "krea2", "prompt": "x"})
        ok("drawer" not in d and d["prompt"] == "x", "another kind: the drawer goes")
        d = pic(drawer="moss")["data"]
        graph.set_pic(d, {"model": "krea2"})
        ok(d["drawer"] == "moss", "the same kind (none written is from words): it stays")
        d = pic(model="flux2", drawer="flux3")["data"]
        graph.set_pic(d, {"prompt": "y"})
        ok(d["drawer"] == "flux3", "no model in the fields: it stays")

        print("«Развернуть» of a clip writer, the hero's portrait and a place set to FLUX.3 by the user")
        plan = {"mode": "one", "cast": [{"id": "c1", "name": "Anna", "en": "a woman in a red coat"}], "clip": {"from": 0, "to": 8, "bpm": 120},
                "places": [{"id": "pl1", "name_ru": "Маяк", "en": "a lighthouse on a cliff"}],
                "scenes": [{"id": "s1", "index": 0, "kind": "new", "seconds": 4, "start": 0, "end": 4, "who": [0], "place": "pl1", "beats_en": ["Anna walks"], "seed": 5}]}
        w = {"id": "w", "type": "clip_writer", "position": {"x": 0, "y": 0}, "data": {"plan": plan, "v": graph.CLIP_V}}
        graph.save(pid, {"nodes": [w], "edges": []}, None)
        try:
            graph.expand_clip(pid, "w", "replace")
        except Exception as e:  # noqa: BLE001 - said as a failure
            ok(False, f"expanded: {type(e).__name__}: {e}")
            return
        words = lambda: [n for n in graph.load(pid)["nodes"] if n["type"] == "picture" and n["data"].get("scene") is None]   # noqa: E731
        ok(len(words()) == 2 and all(n["data"]["model"] == "krea2" for n in words()), "a portrait and a place, both from words")

        def choose(g: dict) -> None:
            for n in g["nodes"]:
                if n["type"] == "picture" and n["data"].get("scene") is None:
                    n["data"].update(model="flux2", drawer="flux3")
        graph.update(pid, choose)
        graph.expand_clip(pid, "w", "replace")
        ok(all(n["data"]["model"] == "krea2" and "drawer" not in n["data"] for n in words()), "made again: from words, no FLUX left on them")
        graph.update(pid, choose)
        graph.expand_clip(pid, "w", "keep")
        ok(all(n["data"]["drawer"] == "flux3" and n["data"]["model"] == "flux2" for n in words()), "kept as edited: FLUX.3 stays")
    finally:
        projects.remove(pid)


run()
print("all ok" if not failed else f"{failed} failed")
sys.exit(1 if failed else 0)
