r"""The two shelves of the built-in templates (meta/gallery.json `shelf`): every template loads through graph.clean without
losing a node or a wire, the English twin is the same graph, every wire's ports exist, a ready graph has its column frames
and one note, a piece works whole and put onto a selected node (`attach`). No GPU, no LLM, nothing is written.

    .venv\Scripts\python.exe tools\test_graph_shelves.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import graph, graph_io  # noqa: E402

failed = 0
TPL = graph_io.BUILTIN_TEMPLATES
SHELVES = ("graph", "piece", "hidden")
COLUMNS = {"ru": ["Что даю", "Сценарий", "Кадры", "Съёмка", "Сборка"], "en": ["What you give", "Script", "Frames", "Shooting", "Assembly"]}
FRAMES = ("note", "group")


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


def load(tid: str, lang: str) -> dict:
    return json.loads(((TPL / "en") if lang == "en" else TPL).joinpath(f"{tid}.json").read_text(encoding="utf-8"))


def ports_bad(nodes: list, edges: list) -> list:
    by = {n["id"]: n for n in nodes}
    bad = []
    for e in edges:
        s, t = by.get(e["source"]), by.get(e["target"])
        out = s and graph.TYPES[s["type"]]["out"].get(e["sourceHandle"])
        inp = t and graph.TYPES[t["type"]]["in"].get(e["targetHandle"])
        if not out or not inp or out != inp[0]:
            bad.append(e["id"])
    return bad


def whole(tid: str, t: dict, lang: str) -> None:
    ids = [n["id"] for n in t["nodes"]]
    ok(len(ids) == len(set(ids)) and all(n["type"] in graph.TYPES for n in t["nodes"]), f"{tid} [{lang}]: unique ids, known types")
    ok(not ports_bad(t["nodes"], t["edges"]), f"{tid} [{lang}]: every wire's ports exist and match")
    g = graph.clean({"nodes": t["nodes"], "edges": t["edges"]})
    ok(len(g["nodes"]) == len(t["nodes"]) and len(g["edges"]) == len(t["edges"]), f"{tid} [{lang}]: clean loses nothing")


def twins(tid: str, ru: dict, en: dict) -> None:
    shape = lambda t: [(n["id"], n["type"]) for n in t["nodes"]]  # noqa: E731
    ok(shape(ru) == shape(en) and ru["edges"] == en["edges"] and ru.get("order") == en.get("order"), f"{tid}: the English twin is the same graph")
    cyr = lambda s: any("а" <= ch.lower() <= "я" for ch in s)   # noqa: E731
    shown = [en.get("name", ""), en.get("about", "")] + [str(n["data"].get(k) or "") for n in en["nodes"] for k in ("title",)] + \
            [n["data"].get("text", "") for n in en["nodes"] if n["type"] == "note"]
    ok(not any(cyr(s) for s in shown), f"{tid}: no Russian left in the twin's names, titles and note")


def picture_starts(tid: str, t: dict) -> None:
    """A scene that starts from a picture node: its prompt names no place (H3 cuts away to a described one)."""
    by = {n["id"]: n for n in t["nodes"]}
    into = lambda i, p: [e["source"] for e in t["edges"] if e["target"] == i and e["targetHandle"] == p]  # noqa: E731
    for n in t["nodes"]:
        if n["type"] == "scene" and any(by[s]["type"] in ("picture", "photo") for s in into(n["id"], "start")):
            for p in into(n["id"], "prompt"):
                ok("Scene:" not in by[p]["data"]["text"], f"{tid}: the prompt of «{n['id']}», which starts from a picture, describes no place")


def ready(tid: str, t: dict, lang: str) -> None:
    nodes = [n for n in t["nodes"] if n["type"] not in FRAMES]
    groups = sorted((n for n in t["nodes"] if n["type"] == "group"), key=lambda n: n["position"]["x"])
    titles = [n["data"]["title"] for n in groups]
    ok(titles == [c for c in COLUMNS[lang] if c in titles] and titles, f"{tid} [{lang}]: the frames are the columns, left to right: {titles}")
    ok(sum(n["type"] == "note" for n in t["nodes"]) == 1, f"{tid} [{lang}]: exactly one note")
    inside = lambda g, n: all(g["position"][a] <= n["position"][a] < g["position"][a] + g["data"][s] for a, s in (("x", "w"), ("y", "h")))  # noqa: E731
    ok(all(sum(inside(g, n) for g in groups) == 1 for n in nodes), f"{tid} [{lang}]: every node is in one frame")
    apart = all(a["position"]["x"] + a["data"]["w"] <= b["position"]["x"] for a, b in zip(groups, groups[1:]))
    ok(apart, f"{tid} [{lang}]: the frames don't overlap")
    spots = [(n["position"]["x"], n["position"]["y"]) for n in nodes]
    ok(len(spots) == len(set(spots)), f"{tid} [{lang}]: no two nodes on one spot")


def piece(tid: str, t: dict, attach: dict) -> None:
    by = {n["id"]: n for n in t["nodes"]}
    ok(2 <= len(t["nodes"]) <= 6 and not any(n["type"] in ("idea", "output", "note", "group") for n in t["nodes"]),
       f"{tid}: 2-6 nodes, no idea / output / note")
    nid = attach.get("node")
    ok(nid in by and by[nid]["type"] == attach.get("type"), f"{tid}: the attach node exists and is a «{attach.get('type')}»")
    if nid not in by:
        return
    gone = {nid, *attach.get("with", [])}
    ok(gone <= set(by), f"{tid}: the `with` nodes exist")
    ok(all(e["target"] in gone for e in t["edges"] if e["source"] in attach.get("with", [])), f"{tid}: a `with` node feeds only the stand-in")
    feeders = {e["source"] for e in t["edges"] if e["target"] == nid and by[e["source"]]["type"] == "prompt"}
    ok(feeders == set(attach.get("with", [])), f"{tid}: the stand-in's own prompt is left out with it (nothing replaces the selected node's)")
    ok(any(nid in (e["source"], e["target"]) for e in t["edges"]), f"{tid}: the stand-in has wires to move to the selected node")
    # put onto a selected node of that type
    mine = {"id": "selected", "type": attach["type"], "position": {"x": 0, "y": 0}, "data": {}}
    nodes = [n for n in t["nodes"] if n["id"] not in gone] + [mine]
    move = lambda i: "selected" if i == nid else i  # noqa: E731
    left = gone - {nid}
    edges = [{**e, "source": move(e["source"]), "target": move(e["target"])} for e in t["edges"] if e["source"] not in left and e["target"] not in left]
    g = graph.clean({"nodes": nodes, "edges": edges})
    ok(edges and not ports_bad(nodes, edges) and len(g["edges"]) == len(edges), f"{tid}: put onto a selected node, every wire holds")
    # put in whole: every scene has its prompt
    ok(all(any(e["target"] == n["id"] and e["targetHandle"] == "prompt" for e in t["edges"]) for n in t["nodes"] if n["type"] == "scene"),
       f"{tid}: put in whole, every scene has a prompt")


meta = graph_io.gallery_meta()
ids = sorted(f.stem for f in TPL.glob("*.json"))
print("every template")
ok(ids == sorted(f.stem for f in (TPL / "en").glob("*.json")), "the same files in both languages")
ok(sorted(meta) == ids, "every template has a gallery entry and every entry a template")
for tid in ids:
    entry = meta.get(tid, {})
    shelf = entry.get("shelf")
    ok(shelf in SHELVES, f"{tid}: a shelf ({shelf})")
    ru, en = load(tid, "ru"), load(tid, "en")
    for lang, t in (("ru", ru), ("en", en)):
        whole(tid, t, lang)
        if shelf == "graph":
            ready(tid, t, lang)
    twins(tid, ru, en)
    if shelf != "hidden":
        picture_starts(tid, ru)
    ok((shelf == "piece") == ("attach" in entry), f"{tid}: `attach` on pieces only")
    if shelf == "piece":
        piece(tid, ru, entry.get("attach") or {})

shelved = lambda s: [k for k, v in meta.items() if v.get("shelf") == s]  # noqa: E731
orders = [load(k, "ru")["order"] for k in shelved("graph")]
ok(len(orders) == len(set(orders)), "ready graphs have distinct places in the order")
print(f"ready {len(shelved('graph'))}, pieces {len(shelved('piece'))}, hidden {len(shelved('hidden'))}")

print("FAILED" if failed else "all ok", failed or "")
sys.exit(1 if failed else 0)
