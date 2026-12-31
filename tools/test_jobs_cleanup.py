"""The queue and what a job leaves behind (review 2026-12-11, backend-engine №2, 4, 8, 9 and the graph review's
jobs.py:368). No GPU, no worker:

- the queue loop survives an exception past a job's handlers and an interrupt that fails in the cancel handler;
- a cancelled job's tool (a process started through app.proc in a thread) is killed with the job;
- files a job put into ComfyUI's input are removed when it ends; the start-up sweep removes only our old files and
  leaves one still open;
- v2v.make cancelled while ffmpeg still holds its file: the job stays «cancelled» (no WinError 32 in its place);
- a tool's UTF-8 output («И» is 0xD0 0x98: no cp1251 decode) comes back whole.

    .venv/Scripts/python.exe tools/test_jobs_cleanup.py
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import comfy_inputs, config, jobs, proc  # noqa: E402
from app.engine.comfy import COMFY  # noqa: E402
from app import journal  # noqa: E402

journal.record = lambda job: None   # these fake jobs are not the studio's history

failed = 0


def check(cond, what):
    global failed
    print(f"  {'ok ' if cond else 'FAIL'} {what}")
    failed += not cond


tmp = Path(tempfile.mkdtemp(prefix="rv-jtest-"))
config.COMFY_INPUT = tmp / "input"
config.COMFY_INPUT.mkdir()
config.ENGINE = "local"


async def bad_interrupt():
    raise RuntimeError("the link broke")


COMFY.interrupt = bad_interrupt


async def until(cond, secs=10.0):
    t0 = time.time()
    while not cond() and time.time() - t0 < secs:
        await asyncio.sleep(0.05)
    return cond()


async def queue_tests() -> None:
    loop_task = asyncio.ensure_future(jobs.worker())

    # a cancelled render whose engine interrupt fails: cancelled, and the queue goes on
    started = asyncio.Event()

    async def long_render(job):
        started.set()
        await asyncio.sleep(30)
    j1 = jobs.submit_task("render", {}, long_render)
    await asyncio.wait_for(started.wait(), 5)
    jobs.cancel(j1.id)
    check(await until(lambda: j1.status == "cancelled"), f"a cancel whose interrupt fails: the job is cancelled ({j1.status})")

    async def quick(job):
        return 42
    j2 = jobs.submit_task("write", {}, quick)
    check(await until(lambda: j2.status == "done") and j2.result == 42, "the queue runs the next job after it")

    # an exception that escapes a job's own handlers: the job is an error, the loop lives on
    real = jobs._run_task

    async def broken(job):
        raise RuntimeError("past the handlers")
    jobs._run_task = broken
    j3 = jobs.submit_task("write", {}, quick)
    check(await until(lambda: j3.status == "error"), f"an exception past the handlers: the job is an error ({j3.status})")
    jobs._run_task = real
    j4 = jobs.submit_task("write", {}, quick)
    check(await until(lambda: j4.status == "done"), "and the queue still runs jobs after it")

    # a cancelled job's tool dies with it; the job's input files go when it ends
    pid = {}

    async def with_tool(job):
        comfy_inputs.put("h3s_proj_track.wav").write_bytes(b"x")
        (config.COMFY_INPUT / "h3s_upload_by_page.png").write_bytes(b"y")   # not this job's: stays

        def tool():
            p = proc.popen([sys.executable, "-c", "import time; time.sleep(60)"])
            pid["p"] = p
            p.wait()
        await asyncio.to_thread(tool)
    j5 = jobs.submit_task("render", {}, with_tool)
    check(await until(lambda: "p" in pid), "the tool started")
    jobs.cancel(j5.id)
    check(await until(lambda: j5.status == "cancelled"), "the job with a tool is cancelled")
    check(await until(lambda: pid["p"].poll() is not None, 15), "its tool process was killed with it")
    check(not (config.COMFY_INPUT / "h3s_proj_track.wav").exists(), "the job's own input file was removed")
    check((config.COMFY_INPUT / "h3s_upload_by_page.png").exists(), "a file it did not put there stays")
    loop_task.cancel()


asyncio.run(queue_tests())

# the start-up sweep: our old files only, never one still open
old = time.time() - comfy_inputs.SWEEP_AGE - 60
files = {n: config.COMFY_INPUT / n for n in ("h3s_old_track.wav", "v2v_old_0.mp4", "h3s_fresh.png", "someone_elses.png", "h3s_open.wav")}
for n, f in files.items():
    f.write_bytes(b"x")
    if n != "h3s_fresh.png":
        os.utime(f, (old, old))
held = open(files["h3s_open.wav"], "rb")
n = comfy_inputs.sweep()
held.close()
left = {f.name for f in config.COMFY_INPUT.iterdir()}
check("h3s_old_track.wav" not in left and "v2v_old_0.mp4" not in left, "the sweep removes our old files")
check({"h3s_fresh.png", "someone_elses.png"} <= left, "it keeps a fresh one and one not ours")
check("h3s_open.wav" in left if os.name == "nt" else True, "it leaves a file still open (Windows refuses, no error)")

# proc.unlink: never raises on a held file
f = config.COMFY_INPUT / "v2v_held.mp4"
f.write_bytes(b"x")
held = open(f, "rb")
try:
    r = proc.unlink(f)
    check(r is (os.name != "nt"), "proc.unlink on a held file: no exception")
except OSError as e:
    check(False, f"proc.unlink raised {e}")
held.close()

# v2v.make cancelled while its encoder still holds a file in the input folder
from app import v2v  # noqa: E402


class Info:
    id, name = "lora", "IC"


async def v2v_cancel() -> str:
    held: list = []

    async def engine(job, eng, loras, ref=False):
        return []

    def fake_ffmpeg(args):
        p = Path(args[-1])
        p.write_bytes(b"x")
        held.append(open(p, "rb"))   # ffmpeg still writing it

    async def run(job, g, prof, k, of, want=".mp4"):
        raise asyncio.CancelledError()
    v2v.jobs.engine, v2v._ffmpeg, v2v._run = engine, fake_ffmpeg, run
    v2v.probe = lambda p: {"w": 64, "h": 64, "frames": 40, "sound": False}
    v2v.picture_error, v2v.prompt_of = (lambda *a: None), (lambda *a: "x")
    v2v.other_graphs.ltx_ic = lambda *a, **k: {}
    prof = {"engine": "ltx25", "stages": 1, "ref_down": 1, "scale": 1, "max_frames": 200, "picture": "none", "out": "video"}
    job = jobs.Job(id="v", params={})
    try:
        await v2v.make(job, tmp / "src.mp4", Info(), prof, 1.0, 1.0, 1, "", [], [], tmp / "out" / "v2v_k.mp4", tmp / "out" / "v.png", None, "V2V")
        return "finished"
    except asyncio.CancelledError:
        return "cancelled"
    except Exception as e:  # noqa: BLE001
        return f"error {type(e).__name__}: {e}"
    finally:
        for h in held:
            h.close()

r = asyncio.run(v2v_cancel())
check(r == "cancelled", f"v2v cancelled while ffmpeg holds its file: still a cancel ({r})")

# a tool's UTF-8 text
r = proc.run([sys.executable, "-c", "import sys; sys.stderr.buffer.write('путь D:/Видео/Иван'.encode('utf-8'))"], capture_output=True, text=True)
check(r.stderr == "путь D:/Видео/Иван", f"a tool's UTF-8 stderr comes back whole ({r.stderr!r})")

print("failed:", failed)
sys.exit(1 if failed else 0)
