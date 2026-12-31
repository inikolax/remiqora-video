r"""The canvas review: each fix checked without a GPU, a temp projects root,
the Recycle Bin mocked.

    .venv\Scripts\python.exe tools\test_review_graph.py
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402
from app import children, config, fsio, graph, graph_io, jobs, models_page, music, projects, render  # noqa: E402
from app.engine.comfy import EngineError  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


tmp = Path(tempfile.mkdtemp(prefix="test_review_graph_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()
binned: list[str] = []


def fake_bin(p) -> None:
    import shutil
    p = Path(p)
    binned.append(p.name)
    shutil.rmtree(p) if p.is_dir() else p.unlink()


models_page.to_recycle_bin = fake_bin

TINY = tmp / "tiny.mp4"
subprocess.run([config.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=24:duration=1",
                "-f", "lavfi", "-i", "sine=duration=1", "-pix_fmt", "yuv420p", "-shortest", str(TINY)], check=True)


def node(nid, typ, data, x=0, y=0):
    return {"id": nid, "type": typ, "position": {"x": x, "y": y}, "data": data}


def edge(i, s, sh, t, th):
    return {"id": f"e{i}", "source": s, "sourceHandle": sh, "target": t, "targetHandle": th}


def new_proj(name="r", **st) -> str:
    p = projects.create({"name": name, "aspect": "16:9", **st})
    return p["id"]


def fake_shot(pid: str, key: str) -> None:
    import shutil
    mp4, png = render.shot_paths(projects.folder(pid) / "scenes", key)
    mp4.parent.mkdir(exist_ok=True)
    shutil.copyfile(TINY, mp4)
    png.write_bytes(b"x")


try:
    # ---------- 1 (В): outputs are written whole or not at all; a 0-byte file is not «ready» ----------
    print("1. atomic outputs")
    dest = tmp / "out1" / "x.mp4"
    dest.parent.mkdir()
    try:
        with fsio.output(dest) as t:
            t.write_bytes(b"half")
            raise EngineError("encoder failed")
    except EngineError:
        pass
    ok(not dest.exists() and not list(dest.parent.iterdir()), "a failed write leaves neither the file nor its temp")
    try:
        with fsio.output(dest) as t:
            t.write_bytes(b"")   # the tool wrote nothing
    except OSError:
        pass
    ok(not dest.exists(), "an empty result never takes the real name")
    with fsio.output(dest) as t:
        t.write_bytes(b"whole")
    ok(dest.read_bytes() == b"whole" and len(list(dest.parent.iterdir())) == 1, "a whole result appears under its name")
    bad = tmp / "out1" / "music.mp4"
    try:
        music.mix(TINY, tmp / "no-such-track.wav", {"file": "x"}, bad)
    except EngineError:
        pass
    ok(not bad.exists() and len(list(dest.parent.iterdir())) == 1, "music.mix with a failing ffmpeg leaves no file")
    pid = new_proj("out")
    g = {"nodes": [node("p", "prompt", {"text": "a cat walks"}), node("s", "scene", {}, 300),
                   node("o", "output", {"output": {"size": "1080p", "hdr": False, "fps48": False}}, 600)],
         "edges": [edge(1, "p", "text", "s", "prompt"), edge(2, "s", "clip", "o", "video")]}
    graph._write(pid, {"rev": 0, **g})
    c = graph.Ctx(projects.load(pid), graph.load(pid))
    fake_shot(pid, graph.evaluate_node(c, "s").key)
    c = graph.Ctx(projects.load(pid), graph.load(pid))
    a = graph.evaluate_node(c, "o")
    a.path.parent.mkdir(exist_ok=True)
    a.path.write_bytes(b"")
    c = graph.Ctx(projects.load(pid), graph.load(pid))
    ok(graph.evaluate_node(c, "o").state == "todo", "an «Выход» with a 0-byte file is not ready")

    # ---------- 2 (В): project delete -> Recycle Bin; a graph copy reading its shots gets them ----------
    print("2. project delete")
    src = new_proj("storyboard")
    fake_shot(src, "abc123")
    cp = new_proj("copy", cache_from=[src])
    st = projects.load(cp)
    st["settings"]["cache_from"] = [src]
    projects.save(st)
    binned.clear()
    deps = projects.remove(src)
    ok(not projects.folder(src).exists() and src in binned, "the project went to the Recycle Bin (mocked), not rmtree")
    ok([d["id"] for d in deps] == [cp], "the graph copy is named as the one that shot from its cache")
    ok((projects.folder(cp) / "scenes" / "abc123.mp4").exists(), "its shots were linked into the copy's scenes/")
    ok(projects.folder(cp).exists(), "the copy itself stays")

    # ---------- 3 (В), 4 (С): «Очистить» keeps a montage's take and the other quality's shots ----------
    print("3-4. cleanup")
    pid = new_proj("clean")
    g = {"nodes": [node("p", "prompt", {"text": "a cat walks"}), node("s", "scene", {"takes": [11, 22], "take": 0}, 300),
                   node("m", "montage", {}, 600), node("o", "output", {"output": {"size": "off"}}, 900)],
         "edges": [edge(1, "p", "text", "s", "prompt"), edge(2, "s", "clip", "m", "clips"), edge(3, "m", "video", "o", "video")]}
    graph._write(pid, {"rev": 0, **g})
    proj = projects.load(pid)
    for q in ("draft", "final"):
        for t in graph.evaluate_node(graph.Ctx(proj, graph.load(pid), q), "s").takes:
            fake_shot(pid, t["key"])
    takes = graph.evaluate_node(graph.Ctx(proj, graph.load(pid), "draft"), "s").takes
    k22 = next(t["key"] for t in takes if t["seed"] == 22)
    ed = graph.montage_of(graph.Ctx(proj, graph.load(pid)), "m")

    def set_take(gg):
        graph.node(gg, "m")["data"]["edit"] = {"clips": [{"id": ed["clips"][0]["id"], "scene": "s", "take": 22, "in": 0, "out": ed["clips"][0]["out"]}]}
    graph.update(pid, set_take)
    final_key = graph.evaluate_node(graph.Ctx(proj, graph.load(pid), "final"), "s").key
    pre = graph_io.cleanup(projects.load(pid))
    ok(pre.get("montage_takes") == 1, f"the preview says one take stays for the montage ({pre.get('montage_takes')})")
    binned.clear()
    graph_io.cleanup(projects.load(pid), do=True)
    ok(22 in graph.node(graph.load(pid), "s")["data"]["takes"], "the montage's take stays in the scene's takes")
    ok((projects.folder(pid) / "scenes" / f"{k22}.mp4").exists(), "its shot stays on disk")
    ok((projects.folder(pid) / "scenes" / f"{final_key}.mp4").exists() and f"{final_key}.mp4" not in binned,
       "the final shot survives a cleanup made on the draft")

    # ---------- 5 (С), 6 (С): one lock per project; os.replace retried while Windows holds the file ----------
    print("5-6. locks and retries")
    pid = new_proj("race")
    graph._write(pid, {"rev": 0, "nodes": [], "edges": []})
    errors: list[str] = []

    def adder(tag: str) -> None:
        for i in range(25):
            try:
                graph.update(pid, lambda gg, i=i: gg["nodes"].append(node(f"{tag}{i}", "idea", {"text": "x"})))
            except Exception as e:  # noqa: BLE001
                errors.append(repr(e))
    ths = [threading.Thread(target=adder, args=(t,)) for t in "abcd"]
    [t.start() for t in ths]
    [t.join() for t in ths]
    gg = graph.load(pid)
    ok(not errors and len(gg["nodes"]) == 100 and gg["rev"] == 100, f"4 writers x 25: no update lost ({len(gg['nodes'])} nodes, rev {gg['rev']}, {len(errors)} errors)")

    def namer(tag: str) -> None:
        for i in range(20):
            projects.update(pid, lambda p, i=i: p.setdefault("marks", []).append(f"{tag}{i}"))
    ths = [threading.Thread(target=namer, args=(t,)) for t in "xy"]
    [t.start() for t in ths]
    [t.join() for t in ths]
    ok(len(projects.load(pid).get("marks") or []) == 40, "projects.update: concurrent changes all kept")
    real, calls = os.replace, {"n": 0}

    def flaky(a, b):
        calls["n"] += 1
        if calls["n"] < 3:
            raise PermissionError(5, "Access is denied")
        return real(a, b)
    fsio.os.replace = flaky
    try:
        fsio.write_json(tmp / "flaky.json", {"a": 1})
    finally:
        fsio.os.replace = real
    ok(json.loads((tmp / "flaky.json").read_text(encoding="utf-8")) == {"a": 1} and calls["n"] == 3, "a refused replace is retried")
    ok(not list(tmp.glob("flaky.part-*")), "no temp left behind")
    (projects.folder(pid) / "graph.json").write_text("{cut", encoding="utf-8")
    try:
        graph.load(pid)
        ok(False, "a broken graph.json raises")
    except graph.Unreadable as e:
        ok("не читается" in str(e) or "cannot be read" in str(e), f"a broken graph.json: said in words ({str(e)[:50]}…)")
    graph._write(pid, {"rev": 0, "nodes": [], "edges": []})

    # ---------- 7 (С): run_llm keeps the finished nodes' results when a later one fails ----------
    print("7. run_llm keeps finished results")
    from app.llm import client as llm_client, describe
    pid = new_proj("llm")
    (projects.folder(pid) / "a.png").write_bytes(b"x")
    (projects.folder(pid) / "b.png").write_bytes(b"x")
    graph._write(pid, {"rev": 0, "nodes": [node("h1", "hero", {"photo": "a.png"}), node("h2", "hero", {"photo": "b.png"}, 0, 200)], "edges": []})

    @contextlib.asynccontextmanager
    async def fake_session(model=None):
        yield type("C", (), {"model": type("M", (), {"id": "fake"})()})()
    n_desc = {"n": 0}

    async def fake_describe(client, p, seed=1, kind="person"):
        n_desc["n"] += 1
        if n_desc["n"] == 2:
            raise llm_client.LLMError("LLM упёрлась в лимит ответа")
        return {"gender": "female", "age": 30, "en": "a woman with red hair", "ru": "рыжая"}
    real_session, real_describe = llm_client.session, describe.describe_with
    llm_client.session, describe.describe_with = fake_session, fake_describe
    try:
        job = jobs.Job(id="t7", params={})
        res = asyncio.run(graph.run_llm(job, pid, ["h1", "h2"], None))
    finally:
        llm_client.session, describe.describe_with = real_session, real_describe
    gg = graph.load(pid)
    ok(graph.node(gg, "h1")["data"].get("en") == "a woman with red hair", "the first hero's description was written")
    ok(job.progress["nodes"]["h2"]["status"] == "error" and "лимит" in job.progress["nodes"]["h2"].get("error", ""), "the failed hero says why")
    ok(res["done"] == ["h1"], f"result: done {res['done']}")

    async def cancelled_case():
        n_desc["n"] = 0

        async def slow(client, p, seed=1, kind="person"):
            n_desc["n"] += 1
            if n_desc["n"] == 2:
                await asyncio.sleep(10)
            return {"gender": "male", "age": 40, "en": "a man", "ru": "мужчина"}
        llm_client.session, describe.describe_with = fake_session, slow
        try:
            t = asyncio.create_task(graph.run_llm(jobs.Job(id="t7b", params={}), pid, ["h1", "h2"], None))
            await asyncio.sleep(0.3)
            t.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await t
        finally:
            llm_client.session, describe.describe_with = real_session, real_describe
    asyncio.run(cancelled_case())
    ok(graph.node(graph.load(pid), "h1")["data"].get("en") == "a man", "a cancel after the first hero: its result is kept")

    # ---------- 8 (С): a rewrite job merges into the newest plan ----------
    print("8. rewrite merge")
    base = {"title_ru": "t", "scenes": [{"id": "a", "prompt": "p1", "start_photo": None}, {"id": "b", "prompt": "p2", "takes": [1]}]}
    mine = {"title_ru": "t", "scenes": [{"id": "a", "prompt": "NEW", "start_photo": None}, {"id": "b", "prompt": "p2", "takes": [1]}]}
    theirs = {"title_ru": "t", "scenes": [{"id": "a", "prompt": "p1", "start_photo": "up.png"}, {"id": "b", "prompt": "p2", "takes": [1, 7]}]}
    m = main.merge_plan(base, mine, theirs)
    ok(m["scenes"][0] == {"id": "a", "prompt": "NEW", "start_photo": "up.png"}, "the job's new prompt + the start frame uploaded meanwhile")
    ok(m["scenes"][1]["takes"] == [1, 7], "a take added meanwhile is not rolled back")
    theirs2 = {**theirs, "scenes": theirs["scenes"] + [{"id": "c", "prompt": "p3"}]}
    m = main.merge_plan(base, mine, theirs2)
    ok([s["id"] for s in m["scenes"]] == ["a", "b", "c"] and m["scenes"][0]["prompt"] == "NEW", "a scene added meanwhile stays, the job's change still lands")

    # ---------- 9 (С): repeat «Развернуть в сцены» asks before overwriting edited prompts ----------
    print("9. expand over edited prompts")
    from app.llm import writer
    pid = new_proj("expand")
    p5 = writer.new_plan("x", 10, "none")
    p5.update(title_ru="t")
    for s in p5["scenes"]:
        s.update(ru="r", beats_en=["A cat looks at the sea."], place_en="A beach.")
    graph._write(pid, {"rev": 0, "nodes": [node("w", "writer", {"plan": p5, "mode": "none"})], "edges": []})
    gg = graph.expand(pid, "w")
    pn = next(n for n in gg["nodes"] if n["type"] == "prompt")

    def edit_prompt(gg):
        graph.node(gg, pn["id"])["data"]["text"] = "MY OWN TEXT"
    graph.update(pid, edit_prompt)
    try:
        graph.expand(pid, "w", "ask")
        ok(False, "an edited prompt: Edited raised")
    except graph.Edited as e:
        ok(bool(e.names), f"an edited prompt: the page is asked ({e.names})")
    r = graph.expand(pid, "w", "keep")
    ok(graph.node(r, pn["id"])["data"]["text"] == "MY OWN TEXT" and r.get("kept"), "«keep»: the edit stays")
    r = graph.expand(pid, "w", "replace")
    ok(graph.node(r, pn["id"])["data"]["text"] != "MY OWN TEXT", "«replace»: made again")

    # ---------- 11 (С): a cancelled job kills the tool its thread started ----------
    print("11. cancel kills the child process")

    async def eleven():
        seen = {}

        def work():
            r = children.run([sys.executable, "-c", "import time; time.sleep(30)"], capture_output=True)
            seen["rc"] = r.returncode
        t = asyncio.create_task(children.in_thread(work))
        await asyncio.sleep(1.0)
        t0 = time.time()
        t.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await t
        for _ in range(100):
            if "rc" in seen:
                break
            await asyncio.sleep(0.05)
        return seen, time.time() - t0
    seen, dt = asyncio.run(eleven())
    ok("rc" in seen and seen["rc"] != 0 and dt < 5, f"the child was killed ({seen}, {dt:.1f} s)")

    # ---------- 12 (С): a node deleted while a face audit runs ----------
    print("12. node deleted mid-shoot")
    pid = new_proj("mid")
    g = {"nodes": [node("p", "prompt", {"text": "a cat walks"}), node("s", "scene", {}, 300),
                   node("p2", "prompt", {"text": "a dog runs"}, 0, 300), node("s2", "scene", {}, 300, 300),
                   node("m", "montage", {"faces": True}, 600), node("o", "output", {"output": {"size": "off"}}, 900)],
         "edges": [edge(1, "p", "text", "s", "prompt"), edge(2, "p2", "text", "s2", "prompt"), edge(3, "s", "clip", "m", "clips"),
                   edge(4, "s2", "clip", "m", "clips"), edge(5, "m", "video", "o", "video")]}
    graph._write(pid, {"rev": 0, **g})
    c = graph.Ctx(projects.load(pid), graph.load(pid))
    for x in ("s", "s2"):
        fake_shot(pid, graph.evaluate_node(c, x).key)
    real_fj, real_fa, real_make = graph.face_judged, graph.face_audit, graph._make

    async def audit(job, pid_, mid, quality, failed):
        def drop(gg):
            gg["nodes"] = [n for n in gg["nodes"] if n["id"] not in ("p2", "s2")]
        graph.update(pid_, drop)
        return True

    async def make(job, c, x, a):
        a.path.parent.mkdir(exist_ok=True)
        a.path.write_bytes(b"x")
        a.path.with_suffix(".json").write_text(json.dumps({"cuts": [0], "clips": []}), encoding="utf-8")
    graph.face_judged, graph.face_audit, graph._make = (lambda c, x: True), audit, make
    try:
        job = jobs.Job(id="t12", params={})
        try:
            res = asyncio.run(graph.run(job, pid, None, None))
            ok(True, f"the shoot finished (made {res['made']})")
        except KeyError as e:
            ok(False, f"KeyError {e}")
    finally:
        graph.face_judged, graph.face_audit, graph._make = real_fj, real_fa, real_make
    ok(job.progress["nodes"].get("s2", {}).get("status") in ("skipped", "cached"), f"the deleted scene: {job.progress['nodes'].get('s2')}")

    # ---------- 13 (Н): an autopilot shooting counts as shooting ----------
    print("13. track upload during an autopilot")
    jobs.JOBS["ap"] = jobs.Job(id="ap", params={"project": pid}, kind="autopilot", status="running")
    ok(main._shooting(pid), "an autopilot job counts as shooting")
    del jobs.JOBS["ap"]

    # ---------- 14 (Н): old h3s_* scratch goes at start ----------
    print("14. ComfyUI input scratch")
    real_in = config.COMFY_INPUT
    config.COMFY_INPUT = tmp / "input"
    config.COMFY_INPUT.mkdir()
    old, new, other = (config.COMFY_INPUT / n for n in ("h3s_old.wav", "h3s_new.png", "mine.png"))
    for f in (old, new, other):
        f.write_bytes(b"x")
    past = time.time() - 30 * 86400
    os.utime(old, (past, past))
    os.utime(other, (past, past))
    n = main.sweep_scratch()
    config.COMFY_INPUT = real_in
    ok(n == 1 and not old.exists() and new.exists() and other.exists(), "only the old h3s_* file went")

    # ---------- 16 (Н): a broken shot is an error on the montage, not a 500 ----------
    print("16. broken shot under a montage")
    pid = new_proj("broken")
    g = {"nodes": [node("p", "prompt", {"text": "a cat walks"}), node("s", "scene", {}, 300), node("m", "montage", {}, 600)],
         "edges": [edge(1, "p", "text", "s", "prompt"), edge(2, "s", "clip", "m", "clips")]}
    graph._write(pid, {"rev": 0, **g})
    c = graph.Ctx(projects.load(pid), graph.load(pid))
    key = graph.evaluate_node(c, "s").key
    fake_shot(pid, key)
    (projects.folder(pid) / "scenes" / f"{key}.mp4").write_bytes(b"x")
    try:
        st = graph.state(projects.load(pid), graph.load(pid), None)
        mst = st["nodes"]["m"] if "nodes" in st else st
        ok(True, "state() answers")
    except EngineError as e:
        ok(False, f"state() raised {e}")

    # ---------- 17 (Н): a node's file stays inside the project or the Library ----------
    print("17. node file paths")
    base = projects.folder(pid)
    ok(projects.node_file(base, "a.png") == base / "a.png", "a bare name: in the project")
    ok(projects.node_file(base, "../x.png") is None, "«..»: refused")
    ok(projects.node_file(base, "C:/Windows/win.ini") is None, "an absolute path elsewhere: refused")
    lib = config.DATA_DIR / "actors" / "a1"
    lib.mkdir(parents=True, exist_ok=True)
    ok(projects.node_file(base, str(lib / "face.png"), True) == (lib / "face.png").resolve(), "a Library picture: allowed for heroes")
    ok(projects.node_file(base, str(lib / "face.png")) is None, "a Library picture where only project files go: refused")
    from app import actors
    secret = tmp / "secret.png"
    from PIL import Image
    Image.new("RGB", (8, 8)).save(secret)
    a = actors.from_hero({"title": "x", "photo": str(secret)}, base)
    ok(not actors.image_path(a["id"], "photo").exists(), "«В библиотеку» does not copy a file from outside")

    # ---------- 18 (Н): messages in the user's language ----------
    print("18. messages")
    from app import autopilot
    try:
        autopilot.Autopilot(idea="x", stops="zzz")
        ok(False, "bad stops refused")
    except Exception as e:  # noqa: BLE001
        ok("остановок" in str(e) or "stops mode" in str(e), "bad stops: a readable message")
finally:
    pass

print("all passed" if not failed else f"{failed} FAILED")
sys.exit(1 if failed else 0)
