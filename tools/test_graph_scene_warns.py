r"""The scene area's silent drops, said, without a GPU: a Scene says every wired input or choice its
model will not take (faces on LTX, a length past the model's, an end on H3, a sound on LTX, another model's LoRA, a
song on «голос» of a non-clip scene, a scene model that is not offered), all of them, not only the first; the face-drift
warning keeps the scene's own after it; «Видео → видео» on H3 warns when Ref2VA will not fit 16 GB (the clip goes in
twice) and refuses a clip under 2 s before loading anything; a Russian prompt of a remake or «Лица» is flagged.

    .venv\Scripts\python.exe tools\test_graph_scene_warns.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

if hasattr(sys.stdout, "reconfigure"):   # a Windows console in cp1251 has no «→»: printed as UTF-8, never a crash
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from app import config, graph, projects, render, v2v  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


tmp = Path(tempfile.mkdtemp(prefix="test_graph_scene_warns_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()
proj = projects.create({"name": "scenes", "aspect": "9:16"})
pid = proj["id"]
projects.folder(pid).mkdir(parents=True, exist_ok=True)


def P(model: str = "h3") -> dict:
    p = projects.load(pid)
    p["settings"] = {**(p.get("settings") or {}), "video_model": model, "quality": "draft"}
    return p


def node(nid, typ, data):
    return {"id": nid, "type": typ, "position": {"x": 0, "y": 0}, "data": data}


def edge(s, sh, t, th):
    return {"id": f"{s}-{t}-{th}", "source": s, "sourceHandle": sh, "target": t, "targetHandle": th}


(projects.folder(pid) / "face.png").write_bytes(b"\x89PNG fake")
(projects.folder(pid) / "track.wav").write_bytes(b"RIFF fake")

print("H3 Ref2VA tokens (v2v.py)")
ok(v2v.h3_tokens(544, 960, 192) == 58140, "8 s at 544x960 (a real run): 58,140 tokens")
ok(v2v.h3_tokens(544, 960, 124) == 37740, "5 s at 544x960: 37,740 tokens, under the 38k budget")
ok(any(x in (v2v.h3_heavy(544, 960, 8) or "") for x in ("16 ГБ", "16 GB")),
   "8 s at 544x960 is heavy")
ok(v2v.h3_heavy(544, 960, 5) is None, "5 s at 544x960 fits")
ok(abs(v2v.h3_fit_seconds(544, 960) - 5.2) < 0.01, "the longest that fits at 544x960: ~5.2 s")
ok(v2v.h3_heavy(768, 1344, 4) is not None and v2v.h3_heavy(768, 1344, 3) is None, "at the final 768x1344: 4 s heavy, 3 s (56 frames on the grid) fits")
ok(v2v.h3_fit_seconds(768, 1344) >= 2.0, "at 768x1344 ~2.3 s still fits (Ref2VA's 2 s minimum)")
ok(v2v.h3_fit_seconds(1536, 2688) < 2.0 and ("даже 2 с" in v2v.h3_heavy(1536, 2688, 3) or "even 2 s" in v2v.h3_heavy(1536, 2688, 3)), "an x2-upscaled clip: not even 2 s")
ok(v2v.h3_tokens(544, 960, 600) == v2v.h3_tokens(544, 960, 365), "past 15 s make() cuts at 365 frames")

print("mostly_russian")
ok(graph.mostly_russian("Девушка идёт по улице под дождём"), "a Russian description is Russian")
ok(not graph.mostly_russian('A woman walks in the rain and says in Russian: «Привет, как дела у тебя сегодня?»'), "an English prompt with a quoted Russian line is not")
ok(not graph.mostly_russian(""), "empty is not")

print("a Scene says what its model will not take")
scene = node("s", "scene", {"seconds": 15})
nodes = [node("p", "prompt", {"text": "A woman walks along the river at dusk."}), node("f", "photo", {"file": "face.png"}),
         node("e", "photo", {"file": "face.png"}), node("t", "track", {"file": "track.wav"}),
         node("l", "lora", {"items": [{"id": "ltx23:nobody/foreign.safetensors", "strength": 0.8}]}), scene]
edges = [edge("p", "text", "s", "prompt"), edge("f", "image", "s", "faces"), edge("t", "audio", "s", "sound"),
         edge("l", "lora", "s", "lora")]
g = {"rev": 0, "nodes": nodes, "edges": edges}
a = graph.evaluate(graph.Ctx(P("ltx23"), g))["s"]
w = a.warn or ""
ok("«лица»" in w or "«faces»" in w, "faces on LTX 2.3: said")
ok("15" in w and ("10 с" in w or "10 s" in w), "15 s on LTX 2.3 (10 s at most): said")
ok("«звук»" in w or "«sound»" in w, "a sound on LTX: said (with the others, not instead)")
ok("foreign" not in w or "LoRA" in w, "the LoRA line names it")
a = graph.evaluate(graph.Ctx(P("h3"), {**g, "edges": edges + [edge("e", "image", "s", "end")]}))["s"]
w = a.warn or ""
ok(("«конец»" in w or "«end»" in w) and ("LoRA не для" in w or "LoRA not for" in w), "H3: the end and an LTX LoRA, both said")
ok("«лица»" not in w and "«faces»" not in w and "«звук»" not in w and "«sound»" not in w, "H3 takes faces and the sound: nothing said of them")
ok(not ("15 с" in w or "15 s" in w), "15 s is H3's own limit: nothing said")

a = graph.evaluate(graph.Ctx(P("h3"), {**g, "nodes": nodes[:-1] + [node("s", "scene", {"model": "rq_ltx23"})]}))["s"]
ok("rq_ltx23" in (a.warn or ""), "a scene model that is not offered: the graph's shoots it, said")

g2 = {"rev": 0, "nodes": [nodes[0], nodes[3], node("s", "scene", {})], "edges": [edge("p", "text", "s", "prompt"), edge("t", "audio", "s", "voice")]}
a = graph.evaluate(graph.Ctx(P("ltx23"), g2))["s"]
ok("Сценариста клипа" in (a.warn or "") or "Clip writer" in (a.warn or ""), "a song on «голос» of a plain LTX 2.3 scene: only a clip's scene sings, said")

g3 = {"rev": 0, "nodes": [nodes[0], node("l0", "lora", {"items": []}), node("s", "scene", {})],
      "edges": [edge("p", "text", "s", "prompt"), edge("l0", "lora", "s", "lora")]}
a = graph.evaluate(graph.Ctx(P("h3"), g3))["s"]
ok((a.warn or "").startswith(("LoRA не выбрана", "No LoRA chosen")), "an empty LoRA node: its warning first (the card knows it by its start)")

print("the face drift keeps the scene's own warning")
chain = [node("p", "prompt", {"text": "A woman walks along the river."})]
ch_edges = []
for k in range(5):
    chain.append(node(f"c{k}", "scene", {}))
    ch_edges.append(edge("p", "text", f"c{k}", "prompt"))
    if k:
        ch_edges.append(edge(f"c{k - 1}", "frame", f"c{k}", "start"))
chain.append(node("e", "photo", {"file": "face.png"}))
ch_edges.append(edge("e", "image", "c4", "end"))
gch = {"rev": 0, "nodes": chain, "edges": ch_edges}
for k in range(4):   # the chain shot up to c4 (empty files where the keys say), so c4 is evaluated, not waiting
    cc = graph.Ctx(P("h3"), gch)
    ak = graph.evaluate_node(cc, f"c{k}")
    for f in render.shot_paths(cc.folder / "scenes", ak.key):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x")
s = graph.state(P("h3"), gch)
w = s["nodes"]["c4"].get("warn") or ""
ok(("уплыть" in w or "drift" in w) and ("«конец»" in w or "«end»" in w), "drift first, the ignored end after it")

print("«Видео → видео» on H3")
info = SimpleNamespace(id="h3:swap.safetensors", name="swap", size_mb=100, v2v=True)
prof = {**v2v.DEFAULT["h3"], "engine": "h3", "note": "", "own": False, "ref_down": 1}
graph.v2v_lora = lambda d: (info, prof) if d.get("lora") else (None, "no")


def v2v_graph(secs, prompt="Replace the person with the one in <Picture 1>."):
    return {"rev": 0, "nodes": [node("p", "prompt", {"text": "A woman dances."}), node("s", "scene", {"seconds": secs}),
                                node("v", "v2v", {"lora": "h3:swap.safetensors", "prompt": prompt})],
            "edges": [edge("p", "text", "s", "prompt"), edge("s", "clip", "v", "clip")]}


def shot(g, p):
    """The scene's shot made (empty files where the key says), so the remake is not waiting."""
    c = graph.Ctx(p, g)
    a = graph.evaluate_node(c, "s")
    mp4, png = render.shot_paths(c.folder / "scenes", a.key)
    mp4.parent.mkdir(parents=True, exist_ok=True)
    mp4.write_bytes(b"x")
    png.write_bytes(b"x")


g8 = v2v_graph(8)
shot(g8, P("h3"))
c = graph.Ctx(P("h3"), g8)
ok(graph.clip_size(c, "s") == (544, 960), "the scene's clip is 544x960 (9:16 draft)")
a = graph.evaluate(c)["v"]
ok(a.state == "todo" and a.warn and ("16 ГБ" in a.warn or "16 GB" in a.warn) and ("58" in a.warn), "8 s: todo, with the 16 GB warning and its numbers")
g5 = v2v_graph(5)
shot(g5, P("h3"))
a = graph.evaluate(graph.Ctx(P("h3"), g5))["v"]
ok(a.state == "todo" and not a.warn, "5 s: no warning")
gru = v2v_graph(5, "Замени девушку на героиню с картинки")
shot(gru, P("h3"))
a = graph.evaluate(graph.Ctx(P("h3"), gru))["v"]
ok(a.warn and ("по-русски" in a.warn or "in Russian" in a.warn), "a Russian remake prompt is flagged")
g1 = v2v_graph(5)
g1["nodes"][1]["data"] = {"seconds": 1.5, "cut": {"start": 0, "end": 1.5}}
shot(g1, P("h3"))
a = graph.evaluate(graph.Ctx(P("h3"), g1))["v"]
ok(a.state == "error" and ("2 с" in (a.error or "") or "2 s" in (a.error or "")), "a 1.5 s clip: refused before the run")

print("«Лица» with a Russian «Кто в кадре»")
gf = {"rev": 0, "nodes": [node("p", "prompt", {"text": "A woman dances."}), node("s", "scene", {"seconds": 5}),
                          node("ff", "facefix", {"prompt": "Молодая женщина с короткими тёмными волосами"})],
      "edges": [edge("p", "text", "s", "prompt"), edge("s", "clip", "ff", "clip")]}
shot(gf, P("h3"))
a = graph.evaluate(graph.Ctx(P("h3"), gf))["ff"]
ok(a.warn and ("по-русски" in a.warn or "in Russian" in a.warn), "flagged")
gf["nodes"][2]["data"]["prompt"] = "A young woman with short dark hair"
ok(not graph.evaluate(graph.Ctx(P("h3"), gf))["ff"].warn, "English: no warning")

print("all ok" if not failed else f"{failed} FAILED")
sys.exit(1 if failed else 0)
