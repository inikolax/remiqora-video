r"""The «Своё видео» node (type `footage`, app/footage.py, app/graph.py) and its templates without a GPU: the upload keeps
only videos that can be read, the node is made by the queue as a normalised copy (24 fps, a sound track, no larger than
the final frame), every consumer of a clip takes it, a real CPU run goes footage -> join / montage / beat montage, and
the «Переделать своё видео» and «Свои кадры в бит» templates and the /make page fill it.

    .venv\Scripts\python.exe tools\test_graph_footage.py
"""
from __future__ import annotations

import asyncio
import io
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):   # a Windows console in cp1251 has no «→»: printed as UTF-8, never a crash
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from app import beat_clip, config, footage, graph, graph_api, graph_build, graph_io, jobs, loras, projects, song  # noqa: E402
from fastapi import HTTPException, UploadFile  # noqa: E402
from PIL import Image  # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))
import test_beatedit  # noqa: E402 - the made-up song
from test_looks import AsgiClient  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


tmp = Path(tempfile.mkdtemp(prefix="test_graph_footage_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()
config.COMFY_INPUT = tmp / "input"
config.COMFY_INPUT.mkdir()
song.SONGS = tmp / "songs"
graph_io.USER_TEMPLATES = tmp / "graph_templates"
Image.new("RGB", (64, 64), (90, 90, 120)).save(config.COMFY_INPUT / "hero.png")
cl = AsgiClient(main.app)


def ff(*args: str) -> None:
    subprocess.run([config.FFMPEG, "-y", "-v", "error", *args], check=True)


def clip(name: str, size="640x360", rate=24, seconds=3, sound=True) -> Path:
    p = tmp / name
    audio = ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"] if sound else []
    codec = ["-c:v", "libvpx", "-b:v", "500k"] if p.suffix == ".webm" else ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    ff("-f", "lavfi", "-i", f"testsrc=size={size}:rate={rate}:duration={seconds}", *audio, *codec, *(["-shortest"] if sound else []), str(p))
    return p


def streams(p: Path) -> dict:
    r = subprocess.run([config.FFPROBE, "-v", "error", "-count_frames", "-show_entries",
                        "stream=codec_type,width,height,r_frame_rate,nb_read_frames", "-of", "json", str(p)], capture_output=True, text=True)
    return {s["codec_type"]: s for s in json.loads(r.stdout)["streams"]}


def upload(pid: str, name: str, data: bytes, kind: str = "video"):
    f = UploadFile(file=io.BytesIO(data), filename=name)
    try:
        return asyncio.run(graph_api.nodes_upload(pid, f, kind)), None
    except HTTPException as e:
        return None, e


def node(i, typ, x=0, y=0, **data) -> dict:
    return {"id": i, "type": typ, "position": {"x": x, "y": y}, "data": data}


def edge(a, ah, b, bh) -> dict:
    return {"id": f"{a}-{ah}-{b}-{bh}", "source": a, "sourceHandle": ah, "target": b, "targetHandle": bh}


def ctx(pid: str) -> graph.Ctx:
    return graph.Ctx(projects.load(pid), graph.load(pid))


def arts(pid: str) -> dict:
    return graph.evaluate(ctx(pid))


def run(pid: str, targets=None) -> jobs.Job:
    job = jobs.Job(id="t-footage", params={}, kind="graph", status="running", steps=0)
    job.started = time.time()
    job.progress = {}
    asyncio.run(graph.run(job, pid, targets, None))
    return job


mp4 = clip("src.mp4")                                                         # landscape, 24 fps, with sound
silent = clip("phone.mov", size="360x640", rate=30, seconds=4, sound=False)   # portrait, 30 fps, no sound
webm = clip("small.webm", size="128x96", seconds=2)
turned = tmp / "turned.mp4"
ff("-display_rotation", "90", "-i", str(mp4), "-c", "copy", str(turned))      # as a phone stores a portrait video

print("the upload")
pid = graph_io.new_project("footage", "16:9")["id"]
folder = projects.folder(pid)
got = {}
for f in (mp4, silent, webm, turned):
    r, e = upload(pid, f.name, f.read_bytes())
    ok(e is None and r["file"].endswith(f.suffix) and (folder / r["file"]).is_file() and r["poster"] and (folder / r["poster"]).is_file(),
       f"{f.name}: stored, with a poster")
    got[f.name] = r["file"] if r else ""
before = set(folder.iterdir())
for name, data, kind, what in (("x.mp4", b"\0" * 64, "video", "junk bytes"), ("x.png", b"\0", "video", "a picture"), ("x.mp4", b"\0", "image", "a video as an image"),
                               ("x.mp4", b"\0", "audio", "a video as a sound"), ("x.mp3", b"\0", "other", "an unknown kind")):
    r, e = upload(pid, name, data, kind)
    ok(e is not None and e.status_code == 400, f"{what} is refused")
playlist = f"#EXTM3U\n#EXTINF:3,\n{mp4}\n#EXT-X-ENDLIST\n".encode()
ok(upload(pid, "list.mp4", playlist)[1] is not None, "a playlist renamed .mp4 is refused")
snd = tmp / "only.mp4"
ff("-f", "lavfi", "-i", "sine=duration=1", "-c:a", "aac", str(snd))
ok(upload(pid, "only.mp4", snd.read_bytes())[1] is not None, "a file with no picture is refused")
big = footage.MAX_BYTES
footage.MAX_BYTES = 1000
e = upload(pid, "big.mp4", mp4.read_bytes())[1]
ok(e is not None and e.status_code == 413, "over the size limit: 413")
footage.MAX_BYTES = big
ok(set(folder.iterdir()) == before, "a refused upload leaves nothing in the project")
r, e = upload(pid, "../../evil.mp4", mp4.read_bytes())
ok(e is None and (folder / r["file"]).is_file() and r["name"] == "evil.mp4" and "/" not in r["file"], "the stored name is ours, not the sender's")

long_sound = tmp / "long_sound.webm"   # 2 s of picture under 5 s of sound: the header says 5
ff("-f", "lavfi", "-i", "testsrc=size=128x96:rate=24:duration=2", "-f", "lavfi", "-i", "sine=duration=5", "-c:v", "libvpx", "-c:a", "libopus", str(long_sound))
info = footage.probe(long_sound)
ok(info and abs(info["seconds"] - 2) < 0.1, f"a webm whose sound outlasts the picture is as long as the picture ({info})")
r, _ = upload(pid, long_sound.name, long_sound.read_bytes())
got["long_sound"] = r["file"]

print("evaluation")
ok("footage" in graph.TYPES and graph.TYPES["footage"]["out"] == {"clip": "clip"} and graph.TYPES["footage"]["in"] == {} and "footage" in graph.MAKES,
   "the node type: no inputs, one clip output, made by the queue")


def one(data: dict) -> graph.Art:
    return graph.evaluate(graph.Ctx(projects.load(pid), {"rev": 0, "nodes": [node("f", "footage", **data)], "edges": []}))["f"]


a = one({"file": got["src.mp4"]})
ok(a.state == "todo" and abs(a.seconds - 3.0) < 0.05 and a.path.parent == folder / "out", "the whole video: to make, 3 s")
ok(one({"file": got["src.mp4"], "start": 0.5, "seconds": 1}).seconds == 1.0, "a piece: its length")
ok(one({"file": got["src.mp4"], "start": 0.5, "seconds": 1}).key != a.key, "another piece: another key")
ok(abs(one({"file": got["src.mp4"], "start": 0, "seconds": 99}).seconds - 3.0) < 0.05, "a length past the end: what there is")
ok(abs(one({"file": got["small.webm"]}).seconds - 2.0) < 0.1, "a webm: its length")
for data, what in (({}, "no file"), ({"file": "video_gone.mp4"}, "a missing file"), ({"file": "../../src.mp4"}, "a path out of the project"),
                   ({"file": str(mp4)}, "an absolute path"), ({"file": got["src.mp4"], "start": 9}, "a start past the end"),
                   ({"file": got["src.mp4"], "start": "nan"}, "a start that is no number"), ({"file": got["src.mp4"], "seconds": "inf"}, "an endless length")):
    ok(one(data).state == "error", f"{what}: an error")

print("a CPU run: footage -> join, montage, frame")
graph.update(pid, lambda g: g.update(
    nodes=[node("a", "footage", file=got["src.mp4"], start=0.5, seconds=2), node("b", "footage", 0, 300, file=got["phone.mov"]),
           node("t", "footage", 0, 600, file=got["turned.mp4"]), node("j", "join", 300, 0), node("m", "montage", 300, 300),
           node("fr", "frame", 300, 600), node("o", "output", 600, 0, output={"size": "off"}), node("o2", "output", 600, 300, output={"size": "off"})],
    edges=[edge("a", "clip", "j", "clips"), edge("b", "clip", "j", "clips"), edge("a", "clip", "m", "clips"), edge("b", "clip", "m", "clips"),
           edge("b", "clip", "fr", "clip"), edge("j", "video", "o", "video"), edge("m", "video", "o2", "video")]))
st = arts(pid)
ok(st["a"].state == "todo" and st["j"].state == "wait" and st["m"].state == "wait", "before the run: the copies to make, the joins wait")
run(pid, ["o", "o2", "fr", "t"])
st = arts(pid)
wanted = ("a", "b", "t", "j", "m", "fr", "o", "o2")
ok(all(st[x].state == "ready" for x in wanted), "after the run: all ready " + str({x: (st[x].state, st[x].error) for x in wanted if st[x].state != "ready"}))
sa, sb, stv = streams(st["a"].path), streams(st["b"].path), streams(st["t"].path)
ok(sa["video"]["r_frame_rate"] == "24/1" and sb["video"]["r_frame_rate"] == "24/1", "the copies are 24 fps")
ok(sa["video"]["nb_read_frames"] == "48" and sb["video"]["nb_read_frames"] == "96", "their frame counts are the asked lengths")
ok("audio" in sa and "audio" in sb, "both have a sound track (a silent one added)")
ok(stv["video"]["height"] > stv["video"]["width"], "a turned video stands upright")
c = ctx(pid)
ok((sa["video"]["width"], sa["video"]["height"]) == (640, 360), "a smaller video is not enlarged")
ok(sb["video"]["width"] <= c.pw and sb["video"]["height"] <= c.ph and sb["video"]["height"] > sb["video"]["width"], "portrait stays portrait, inside the frame")
ok(graph.clip_size(c, "b") == (sb["video"]["width"], sb["video"]["height"]), "clip_size says the copy's size")
ok(st["fr"].path.exists(), "«Кадр» takes a frame of it")
sj = streams(st["j"].path)
ok(abs(int(sj["video"]["nb_read_frames"]) - 144) <= 2 and "audio" in sj, f"the join has both ({sj['video']['nb_read_frames']} frames)")
ok((sj["video"]["width"], sj["video"]["height"]) == (c.w, c.h), "mixed sizes: the project's frame")
mt = st["a"].path.stat().st_mtime_ns
run(pid, ["o"])
ok(arts(pid)["a"].path.stat().st_mtime_ns == mt, "a second run reuses the copy")
cu = graph_io.cleanup(projects.load(pid))
ok(not any(st["a"].path.name == Path(str(x)).name for x in cu["names"]), "cleanup keeps the copies in use")
ok(st["a"].path.with_suffix(".png").exists(), "the last frame beside the copy")
q = graph.Ctx(projects.load(pid), graph.load(pid), "final")
ok(graph.evaluate_node(q, "a").key == st["a"].key, "a draft and a final share the copy")

print("a spare slot: an empty «Своё видео» beside a filled one")
g5 = {"rev": 0, "nodes": [node("a", "footage"), node("b", "footage", y=300), node("j", "join"), node("v", "v2v"), node("o", "output", output={"size": "off"})],
      "edges": [edge("a", "clip", "j", "clips"), edge("b", "clip", "j", "clips"), edge("j", "video", "o", "video")]}
p5 = graph_io.new_project("spare", "16:9", g=g5)["id"]
ok([arts(p5)[x].state for x in "ab"] == ["error", "error"], "none filled: both say there is no video")
shutil.copyfile(folder / got["long_sound"], projects.folder(p5) / "l.webm")
graph.update(p5, lambda g: graph.node(g, "a")["data"].update(file="l.webm"))
ok(arts(p5)["b"].state == "empty" and arts(p5)["b"].error is None, "one filled: the other is a spare slot, not an error")
ok("b" not in graph.ancestors(ctx(p5), ["o"]), "... and the video does not wait for it")
job = run(p5)
ok("b" not in job.progress["nodes"] and all(x["status"] == "done" for x in job.progress["nodes"].values() if x["type"] in ("footage", "join")), f"the run does not show it ({job.progress['nodes']})")
s = streams(arts(p5)["a"].path)
ok(int(s["video"]["nb_read_frames"]) == 48 and arts(p5)["a"].seconds == 2, f"the copy is as long as the node says ({s['video']['nb_read_frames']} frames)")
graph.update(p5, lambda g: graph.node(g, "a")["data"].update(start=3))
ok(arts(p5)["a"].state == "error" and "за концом" in arts(p5)["a"].error, "a start past the picture's end is said, not cut into an empty file")
graph.update(p5, lambda g: g["edges"].append(edge("b", "clip", "v", "clip")))
ok(arts(p5)["b"].state == "error", "a slot another node reads too is needed")

print("the other consumers")
graph.update(pid, lambda g: g.update(
    nodes=[node("a", "footage", file=got["src.mp4"]), node("v", "v2v", 300, 0), node("x", "facefix", 300, 300), node("s", "sound", 300, 600)],
    edges=[edge("a", "clip", "v", "clip"), edge("a", "clip", "x", "clip"), edge("a", "clip", "s", "clip")]))
ok(len(graph.clean(graph.load(pid))["edges"]) == 3, "the edges to v2v, faces and scene sound survive clean")
run(pid, ["a"])
st = arts(pid)
ok(st["v"].state == "error" and "LoRA" in (st["v"].error or ""), f"v2v with no LoRA says «выберите LoRA» ({st['v'].state} {st['v'].error or ''})")
for x in ("x", "s"):
    ok(st[x].state in ("todo", "error"), f"{x}: goes on from the copy, or says what is missing ({st[x].state} {st[x].error or ''})")
graph.estimate(ctx(pid), st, {"a", "x", "s"})

print("lora_hint and remake-video")
mk = lambda name, v2v=True: loras.LoraInfo(id=f"d0/ref2va/{name}.safetensors", name=name, folder="ref2va", path=tmp / f"{name}.safetensors",  # noqa: E731
                                           comfy_name=name, size_mb=1, mtime=0, model="h3", v2v=v2v)
pool = [mk("h3_character_swap_pro4500_1000"), mk("alpha_gen"), mk("plain", v2v=False)]
orig_scan, orig_get = loras.scan_all, loras.get
loras.scan_all = lambda: pool
loras.get = lambda lid: next((x for x in pool if x.id == lid), None)
try:
    info, prof = graph.v2v_lora({"lora_hint": "CHARACTER_SWAP"})
    ok(info is not None and info.name == "h3_character_swap_pro4500_1000", "one match: that LoRA is used, whatever the case")
    ok(graph.v2v_lora({"lora_hint": "nothing_like_it"})[0] is None and graph.v2v_lora({"lora_hint": "plain"})[0] is None, "no match, or a plain LoRA: none")
    pool.append(mk("h3_character_swap_v2"))
    ok(graph.v2v_lora({"lora_hint": "character_swap"})[0] is None, "two matches: the user chooses")
    info, prof = graph.v2v_lora({"lora": "d0/ref2va/alpha_gen.safetensors", "lora_hint": "character_swap"})
    ok(info is not None and info.name == "alpha_gen", "a chosen LoRA wins over the hint")
    del pool[-1]
    r = cl.post("/api/graphs/from-template", {"template": "remake-video", "aspect": "9:16", "photos": {"Картинка-образец": "hero.png"}})
    ok(r.status_code == 200, "remake-video: from-template takes the picture")
    p2 = r.json()["project"]
    up = upload(p2, "dance.mp4", mp4.read_bytes())[0]
    graph.update(p2, lambda g: next(n for n in g["nodes"] if n["type"] == "footage")["data"].update(file=up["file"]))
    fid = next(n for n in graph.load(p2)["nodes"] if n["type"] == "footage")["id"]
    vid = next(n for n in graph.load(p2)["nodes"] if n["type"] == "v2v")["id"]
    run(p2, [fid])
    st = arts(p2)
    ok(st[fid].state == "ready" and st[vid].state == "todo", f"its v2v is ready to shoot ({st[vid].state} {st[vid].error or ''})")
finally:
    loras.scan_all, loras.get = orig_scan, orig_get

print("the templates")
tpls = {t["id"]: t for t in graph_io.templates()}
ok("dance-by-reference" not in tpls, "the old dance template is folded into remake-video")
for tid in ("remake-video", "footage-beat"):
    t = tpls.get(tid)
    ok(t is not None and "footage" in t["needs"], f"{tid}: listed, it asks for a video")
    ok(len(graph.clean({"nodes": t["nodes"], "edges": t["edges"]})["edges"]) == len(t["edges"]), f"{tid}: every edge is valid")
    ru = json.loads((ROOT / f"app/graph_templates/{tid}.json").read_text(encoding="utf-8"))
    en = json.loads((ROOT / f"app/graph_templates/en/{tid}.json").read_text(encoding="utf-8"))
    ok([(n["id"], n["type"], n["position"]) for n in ru["nodes"]] == [(n["id"], n["type"], n["position"]) for n in en["nodes"]] and ru["edges"] == en["edges"],
       f"{tid}: the English twin has the same nodes and edges")
ins = graph_build.template_inputs("footage-beat")["inputs"]
ok([x["expects"] for x in ins].count("video") == 4 and sum(1 for x in ins if x["expects"] == "video" and not x["optional"]) == 1,
   "footage-beat on /make: four videos, one of them required")

print("footage -> beat montage, a CPU run")
wav = tmp / "click.wav"
test_beatedit.make_wav(wav)
sid = song.store(wav, "click.wav")
p3 = graph_io.new_project("beat", "9:16", g={"rev": 0, "nodes": [
    node("f1", "footage", role="hero"), node("f2", "footage", 0, 300, role="close"), node("f3", "footage", 0, 600, role="atmos"),
    node("song", "song", 0, 900, song=sid, file="song.wav", name="click.wav", length="whole"),
    node("bm", "beat_montage", 700, 0, preview=True, params={"build_bars": 2, "drop_bars": 4}),
    node("o", "output", 1000, 0, output={"size": "off"}, phone=False, cover=False)],
    "edges": [edge("f1", "clip", "bm", "clips"), edge("f2", "clip", "bm", "clips"), edge("f3", "clip", "bm", "clips"),
              edge("song", "song", "bm", "track"), edge("bm", "video", "o", "video")]})["id"]
shutil.copyfile(wav, projects.folder(p3) / "song.wav")
ok(arts(p3)["bm"].state in ("error", "blocked"), "no videos yet: nothing to cut")
u1, u2 = upload(p3, "a.mp4", mp4.read_bytes())[0], upload(p3, "b.mov", silent.read_bytes())[0]
graph.update(p3, lambda g: (graph.node(g, "f1")["data"].update(file=u1["file"]), graph.node(g, "f2")["data"].update(file=u2["file"])))
st = arts(p3)
ok(st["bm"].state == "wait" and graph.join_order(ctx(p3), "bm") == ["f1", "f2"], f"the empty slot is skipped ({st['bm'].state} {st['bm'].error or ''})")
ok(beat_clip.beat_view(p3, "bm")["scenes_ready"], "videos not copied yet do not block the preview")
run(p3, ["o"])
st = arts(p3)
ok(st["bm"].state == "ready" and st["o"].state == "ready", f"the beat montage is made ({st['bm'].state} {st['bm'].error or ''})")
if st["bm"].state == "ready":
    s = streams(st["bm"].path)
    ok((s["video"]["width"], s["video"]["height"]) in ((540, 960), (1080, 1920)) and "audio" in s, "vertical, with the song")
    cfg = [x.get("pre", 0) for x in (st["bm"].beat or {}).get("clips", [])]
    ok(all(x == 0 for x in cfg), f"no still start cut off the user's video {cfg}")

print("the /make page")
up = asyncio.run(main.upload_footage(UploadFile(file=io.BytesIO(mp4.read_bytes()), filename="mine.mp4")))
ok(up["name"].startswith("h3s_") and up["name"].endswith(".mp4") and (config.COMFY_INPUT / up["name"]).is_file(), "the upload for the form")
try:
    asyncio.run(main.upload_footage(UploadFile(file=io.BytesIO(b"\0" * 64), filename="bad.mp4")))
    ok(False, "junk refused")
except HTTPException as e:
    ok(e.status_code == 400 and len(list(config.COMFY_INPUT.glob("h3s_*.mp4"))) == 1, "junk refused and not kept")
fid = next(x["node"] for x in graph_build.template_inputs("footage-beat")["inputs"] if x["expects"] == "video" and not x["optional"])
r = cl.post("/api/graphs/build", {"kind": "template", "template": "footage-beat", "aspect": "9:16", "fill": {fid: up["name"]}})
ok(r.status_code == 200, f"build answers 200 ({r.status_code} {r.json() if r.status_code != 200 else ''})")
out = r.json()
n4 = next(n for n in graph.load(out["project"])["nodes"] if n["id"] == out["ids"][fid])
ok((projects.folder(out["project"]) / n4["data"]["file"]).is_file(), "the video is copied into the project")
r = cl.post("/api/graphs/build", {"kind": "template", "template": "footage-beat", "aspect": "9:16", "fill": {fid: "../hero.png"}})
ok(r.status_code == 400, f"a foreign file name is refused ({r.status_code})")

print("a template saved from the canvas keeps no file")
g4 = graph.load(out["project"])
graph_io.save_template("mine", "", g4["nodes"], g4["edges"])
data = "".join(p.read_text(encoding="utf-8") for p in graph_io.USER_TEMPLATES.glob("*.json"))
ok(data and n4["data"]["file"] not in data, "no video file name in the saved template")

shutil.rmtree(tmp, ignore_errors=True)
print("all ok" if not failed else f"{failed} FAILED")
sys.exit(1 if failed else 0)
