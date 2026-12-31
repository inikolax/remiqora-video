"""Canvas templates and the hero pick, without a GPU or an LLM: no two templates carry the same example prompt (the
scene cache would give byte-identical videos), no built-in «beautiful / feminine / pretty» in a template's hero, the
trailer's 4K output is final-quality only, «Клип под свой трек» has one heroine on every scene, a wired LoRA node with
no LoRA warns, and the autopilot's hero pick is always one of the tries it offered.

    .venv\\Scripts\\python.exe tools\\test_templates_cast.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import autopilot, graph, graph_io, hero  # noqa: E402

failed = 0
TPL = graph_io.BUILTIN_TEMPLATES


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


def load(name: str, en: bool = False) -> dict:
    return json.loads(((TPL / "en") if en else TPL).joinpath(f"{name}.json").read_text(encoding="utf-8"))


def templates() -> dict[str, dict]:
    return {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in sorted(TPL.glob("*.json"))}


def texts() -> None:
    print("example prompts and words")
    seen: dict[str, str] = {}
    dup = []
    for name, t in templates().items():
        for n in t["nodes"]:
            x = (n["data"].get("text") or "").strip() if n["type"] == "prompt" else ""
            if x:
                if x in seen and not (name == "three-styles" and seen[x].startswith("three-styles/")):   # one text under three LoRAs is its point
                    dup.append(f"{name}/{n['id']} = {seen[x]}")
                seen.setdefault(x, f"{name}/{n['id']}")
    ok(not dup, "no two prompts of the templates are the same text" + (f": {dup}" if dup else ""))
    bad = re.compile(r"beautiful|feminine|pretty|красив|женствен|миловид", re.I)
    hits = [f.name for d in (TPL, TPL / "en") for f in d.glob("*.json") if bad.search(f.read_text(encoding="utf-8"))]
    ok(not hits, "no «beautiful / feminine / pretty» in any template or its twin" + (f": {hits}" if hits else ""))
    for name in templates():
        ru, en = load(name), load(name, True)
        same = [(n["id"], n["type"]) for n in ru["nodes"]] == [(n["id"], n["type"]) for n in en["nodes"]] and ru["edges"] == en["edges"]
        ok(same, f"{name}: the English twin has the same nodes and wires")
        g = graph.clean({"nodes": ru["nodes"], "edges": ru["edges"]})
        ok(len(g["edges"]) == len(ru["edges"]) and len(g["nodes"]) == len(ru["nodes"]), f"{name}: every node and wire is valid")


def music_video() -> None:
    print("«Клип под свой трек»: one heroine")
    for en in (False, True):
        t = load("music-video", en)
        types = {n["id"]: n["type"] for n in t["nodes"]}
        hs = [n for n in t["nodes"] if n["type"] == "hero"]
        ok(len(hs) == 1 and (hs[0]["data"].get("en") or "").strip(), "a hero node with a described look")
        scenes = [k for k, v in types.items() if v == "scene"]
        faces = {e["target"] for e in t["edges"] if e["targetHandle"] == "faces" and types.get(e["source"]) in ("picture", "hero")}
        ok(set(scenes) == faces, "every scene gets the heroine's face")
        ok(all("<Picture 1>" in n["data"]["text"] for n in t["nodes"] if n["type"] == "prompt"), "every prompt names her as <Picture 1>")
        pic = next(n for n in t["nodes"] if n["type"] == "picture")
        ok(not re.search(r"beautiful|feminine|pretty", pic["data"]["prompt"], re.I), "the portrait prompt carries no beauty words")


def outputs() -> None:
    print("the trailer's 4K output")
    t = load("trailer")
    o = next(n for n in t["nodes"] if n["type"] == "output")
    ok(o["data"]["output"]["size"] == "4k" and o["data"].get("final_4k"), "the trailer's output is 4K, final quality only")
    draft, final = SimpleNamespace(quality="draft"), SimpleNamespace(quality="final")
    ok(graph.output_set(draft, o["data"])["size"] == "1080p", "a draft is 1080p")
    ok(graph.output_set(final, o["data"])["size"] == "4k", "the final is 4K")
    own = {"output": {"size": "4k", "hdr": True, "fps48": False}}   # the user's own pick (no mark): kept in a draft
    ok(graph.output_set(draft, own)["size"] == "4k", "a 4K the user chose stays 4K in a draft")
    ok(graph.output_set(draft, {**o["data"], "output": {"size": "4k", "hdr": True, "fps48": True}})["hdr"] is True, "HDR and 48 fps stay")


def lora_warning() -> None:
    print("a LoRA node with no LoRA")
    t = load("lora-style")
    proj = {"id": "t-templates-cast", "settings": {"aspect": "16:9", "quality": "draft"}}
    st = graph.state(proj, {"rev": 0, "nodes": t["nodes"], "edges": t["edges"]})["nodes"]
    lo = next(n for n in t["nodes"] if n["type"] == "lora")
    ok("LoRA не выбрана" in (st[lo["id"]].get("warn") or "") or "No LoRA chosen" in (st[lo["id"]].get("warn") or ""), "the LoRA node warns")
    ok(bool(st["s1"].get("warn")), "a scene wired to it warns too")
    t["nodes"][[n["id"] for n in t["nodes"]].index(lo["id"])]["data"]["items"] = [{"id": "x", "strength": 0.8}]
    st = graph.state(proj, {"rev": 0, "nodes": t["nodes"], "edges": t["edges"]})["nodes"]
    ok(not st[lo["id"]].get("warn"), "no warning once a LoRA is in it")


def hero_pick() -> None:
    print("the hero pick")
    new = [{"file": f"cast_{k}.png", "faces": 2} for k in "abc"]
    orig = hero.one_face
    hero.one_face = lambda pid, i, name: {"file": "cast_cut.png", "faces": 1, "cut_of": name}
    try:
        b = autopilot._best("p", new, False, crop=False)
        ok(b in new, "asked: the default is one of the tries offered, not a cut copy")
        b = autopilot._best("p", new, False)
        ok(b["file"] == "cast_cut.png", "not asked: the cut to one face is taken, as before")
        two = new[:1] + [{"file": "cast_one.png", "faces": 1}]
        ok(autopilot._best("p", two, False, crop=False)["file"] == "cast_one.png", "a try with one face beats the first")
    finally:
        hero.one_face = orig


def faces_count() -> None:
    print("faces on a portrait")
    import numpy as np
    from app import checks
    orig = checks._confident_faces
    row = lambda sc: np.array([0, 0, 10, 10] + [0] * 10 + [sc], dtype=float)  # noqa: E731
    try:
        checks._confident_faces = lambda img: [row(0.92), row(0.70)]   # a face and a clock dial
        ok(len(hero.portrait_faces(None)) == 1, "a weak detection beside a confident face (a clock) is not a face")
        checks._confident_faces = lambda img: [row(0.92), row(0.86)]
        ok(len(hero.portrait_faces(None)) == 2, "two confident faces are two faces")
        checks._confident_faces = lambda img: [row(0.70)]
        ok(len(hero.portrait_faces(None)) == 1, "a lone weak face still counts")
    finally:
        checks._confident_faces = orig


if __name__ == "__main__":
    texts()
    music_video()
    outputs()
    lora_warning()
    hero_pick()
    faces_count()
    print("FAILED: %d" % failed if failed else "all passed")
    sys.exit(1 if failed else 0)
