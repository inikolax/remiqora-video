r"""The ready graphs added from docs/STUDIO_NEXT_CONCEPT.md §5 (bridge, photos on the beat, before/after, a looping cover,
a remaster, one scene in three styles, looks on the beat): each is made into a canvas, says what is missing while empty,
and once filled with made-up files has no error left. No GPU, no LLM, temp folders only.

    .venv\Scripts\python.exe tools\test_graph_new_templates.py
"""
from __future__ import annotations

import asyncio
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from app import beatedit, config, graph, graph_io, items, jobs, loras, projects, song, videomodels  # noqa: E402
from PIL import Image  # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))
import test_beatedit  # noqa: E402 - the made-up song
from test_looks import AsgiClient  # noqa: E402

jobs.journal.record = lambda job: None   # these fake jobs are not the studio's history

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


tmp = Path(tempfile.mkdtemp(prefix="test_graph_new_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()
config.COMFY_INPUT = tmp / "input"
config.COMFY_INPUT.mkdir()
song.SONGS = tmp / "songs"
graph_io.USER_TEMPLATES = tmp / "graph_templates"
cl = AsgiClient(main.app)

clip = tmp / "a.mp4"
subprocess.run([config.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=360x640:rate=24:duration=4",
                "-f", "lavfi", "-i", "sine=duration=4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-shortest", str(clip)], check=True)
picture = tmp / "ph.png"
Image.new("RGB", (540, 960), (120, 90, 60)).save(picture)
wav = tmp / "click.wav"
test_beatedit.make_wav(wav)
sid = song.store(wav, "click.wav")
thing = items.save({"name": "Jacket", "kind": "jacket", "desc_en": "a yellow raincoat"})
items.put_image(thing["id"], picture)


def make(template: str) -> str:
    r = cl.post("/api/graphs", {"name": template, "aspect": "9:16", "template": template})
    ok(r.status_code == 200, f"{template}: the canvas is made ({r.status_code})")
    return r.json()["project"]


def arts(pid: str) -> tuple[dict, dict]:
    g = graph.load(pid)
    return {n["id"]: n for n in g["nodes"]}, graph.evaluate(graph.Ctx(projects.load(pid), g))


def run(pid: str, targets: list[str]) -> None:
    job = jobs.Job(id="t-new", params={}, kind="graph", status="running", steps=0)
    job.started = time.time()
    job.progress = {}
    asyncio.run(graph.run(job, pid, targets, None))


def errors(pid: str) -> list[str]:
    nodes, a = arts(pid)
    return [f"{(nodes[i]['data'].get('title') or nodes[i]['type'])}: {x.error}" for i, x in a.items() if x.state == "error"]


def fill(pid: str) -> None:
    folder = projects.folder(pid)
    shutil.copyfile(clip, folder / "up.mp4")
    shutil.copyfile(picture, folder / "up.png")
    shutil.copyfile(wav, folder / "up.wav")

    def change(g):
        for n in g["nodes"]:
            d = n["data"]
            if n["type"] == "footage":
                d["file"] = "up.mp4"
            elif n["type"] == "photo":
                d["file"] = "up.png"
            elif n["type"] == "hero":
                d.update(photo="up.png", en="a woman of 30 with short dark hair")
            elif n["type"] == "item":
                d["item"] = thing["id"]
            elif n["type"] == "song":
                d.update(song=sid, file="up.wav", name="click.wav")
            elif n["type"] == "track":
                d["file"] = "up.wav"
    graph.update(pid, change)


NEW = {"video-bridge": 2, "photo-beat": 7, "before-after": 1, "track-loop": 1, "remaster-video": 1, "three-styles": 0,
       "looks-beat": 5}   # template -> how many of its nodes ask for something while it is empty (at least)
restore = loras.LoraInfo(id="d0/ltx-2.5/ltx-2.5-ic-lora-restore.safetensors", name="ltx-2.5-ic-lora-restore", folder="ltx-2.5",
                         path=clip, comfy_name="restore", size_mb=1, mtime=0, model="ltx25", v2v=True)
orig = loras.scan_all, loras.get
loras.scan_all = lambda: []
loras.get = lambda lid: None
try:
    listed = {t["id"]: t for t in graph_io.templates()}
    for tid, least in NEW.items():
        print(tid)
        ok(tid in listed and listed[tid]["shelf"] == "graph" and listed[tid]["purpose"], f"{tid}: a ready graph with its words")
        pid = make(tid)
        said = errors(pid)
        ok(len(said) >= least and all(x.split(": ", 1)[1] for x in said), f"{tid}: empty, it says what is missing: {said}")
        if tid == "looks-beat":   # an empty «Герой» is not an error of its own: its card is «empty»
            nodes, a = arts(pid)
            ok(any(x.state == "empty" for i, x in a.items() if nodes[i]["type"] == "hero"), f"{tid}: the hero is empty")
        fill(pid)
        if tid == "remaster-video":   # the LoRA is asked for once the video's copy is made (the node waits till then)
            g = graph.load(pid)
            c = graph.Ctx(projects.load(pid), g)
            f = next(n for n in g["nodes"] if n["type"] == "footage")
            graph._make_footage(c, f, graph.evaluate(c)[f["id"]])
            left = errors(pid)
            ok(len(left) == 1 and "LoRA" in left[0], f"{tid}: without the Restore LoRA only that is asked for: {left}")
            loras.scan_all, loras.get = (lambda: [restore]), (lambda lid: restore if lid == restore.id else None)
        ok(not errors(pid), f"{tid}: filled, no node is in error: {errors(pid)}")
        if tid == "video-bridge":   # the two «Кадр»: the end of the first and the start of the second, cut by ffmpeg
            frames = [i for i, n in arts(pid)[0].items() if n["type"] == "frame"]
            run(pid, frames)
            nodes, a = arts(pid)
            ok(all(a[i].state == "ready" and a[i].path.is_file() for i in frames), f"{tid}: both frames are cut")
            scene = next(i for i, n in nodes.items() if n["type"] == "scene")
            ok(a[scene].state == "todo" and not a[scene].warn, f"{tid}: the transition is ready to shoot, start and end taken ({a[scene].state} {a[scene].warn or ''})")
        nodes, a = arts(pid)
        out = [x for i, x in a.items() if nodes[i]["type"] == "output"]
        ok(out and all(x.state in ("todo", "wait") for x in out), f"{tid}: the output waits to be made ({[x.state for x in out]})")
        if tid in ("photo-beat", "looks-beat"):   # every photo and every outfit is really seen, none of them takes the clip over
            cfg = {"clips": [{"id": i, "path": "", "role": n["data"].get("role")} for i, n in nodes.items() if n["type"] == "scene"],
                   "analysis": {"beats": [i * 60 / 128 for i in range(60)], "bpm": 128}, "drop": 11.25, "preset": "techno"}
            seen = dict.fromkeys((x["id"] for x in cfg["clips"]), 0.0)
            edl = beatedit.plan(cfg).edl
            for x in edl:
                seen[x["title"]] += x["t1"] - x["t0"]
            total = sum(seen.values())
            ok(min(seen.values()) >= 0.08 * total and max(seen.values()) <= 0.4 * total,
               f"{tid}: a fair share for every shot: {[round(x, 1) for x in seen.values()]} of {total:.1f} s")
        warns = [f"{nodes[i]['data'].get('title')}: {x.warn}" for i, x in a.items() if x.warn and nodes[i]["type"] == "scene"]
        if tid == "three-styles":
            ok(len(warns) == 3 and all("LoRA" in w for w in warns), f"{tid}: no LoRA chosen - every scene says so")
        elif videomodels.installed():
            ok(not warns, f"{tid}: no scene warns of an input it will not use: {warns}")
finally:
    loras.scan_all, loras.get = orig
shutil.rmtree(tmp, ignore_errors=True)
print("FAILED" if failed else "all ok", failed or "")
sys.exit(1 if failed else 0)
