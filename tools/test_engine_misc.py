"""The smaller engine fixes of the review 2026-12-11 (backend-engine №10, 11, 12, 17, 18, 21, 22, 25 and the graph
review's jobs №15, №18). No GPU, no network.

    .venv/Scripts/python.exe tools/test_engine_misc.py
"""
from __future__ import annotations

import asyncio
import http.client
import io
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config, downloads, edit, fsio, hdr, i18n, jobs, settings  # noqa: E402
from app.engine.errors import EngineError  # noqa: E402
from app.llm import client as llm  # noqa: E402

failed = 0


def check(cond, what):
    global failed
    print(f"  {'ok ' if cond else 'FAIL'} {what}")
    failed += not cond


tmp = Path(tempfile.mkdtemp(prefix="rv-mtest-"))


class Resp(io.BytesIO):
    status = 200
    headers: dict = {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


# №10: a pinned model file - its sha256 checked, a timeout given, nothing left on a mismatch
import hashlib  # noqa: E402
body = b"onnx-bytes"
seen: dict = {}


def fake_open(req, timeout=None):
    seen["timeout"] = timeout
    return Resp(body)


downloads.urlopen = fake_open
dest = tmp / "m" / "voice.onnx"
try:
    downloads.fetch_pinned("https://huggingface.co/x/resolve/abc/v.onnx", dest, "0" * 64)
    check(False, "a wrong sha256 is refused")
except downloads.DownloadError:
    check(not dest.exists() and not dest.with_name("voice.onnx.part").exists(), "a wrong sha256: refused, nothing left")
downloads.fetch_pinned("https://huggingface.co/x/resolve/abc/v.onnx", dest, hashlib.sha256(body).hexdigest())
check(dest.read_bytes() == body and seen["timeout"], "the right sha256: the file lands, with a timeout")
from app import checks, voice  # noqa: E402
check("/main/" not in voice.MODEL_URL and "/main/" not in checks.YUNET_URL and "/main/" not in checks.SFACE_URL,
      "the voice and face models are pinned to a commit")

# №21: a download thread that meets an unexpected exception ends «failed», not «running» for good
downloads.size = lambda *a, **k: None
downloads.pin = lambda *a, **k: None


def boom(req, timeout=None):
    raise http.client.IncompleteRead(b"")


downloads.urlopen = boom
d = downloads.Download("o/m", "w.bin", tmp / "dl")
d.run()
check(d.status == "failed" and d.error, f"an HTTPException in the thread: failed ({d.status})")
check(downloads.active() is None, "and no download is left «running»")

# №11: ffmpeg older than 7 is named; 7+ and git builds pass; «Настройки» refuses an old one
answers = {"old": "ffmpeg version 6.1.1-essentials_build", "new": "ffmpeg version 7.1-full_build", "git": "ffmpeg version N-118000-g1234"}
real_run = edit.proc.run
edit.proc.run = lambda args, **k: subprocess.CompletedProcess(args, 0, answers[args[0]], "")
edit._ffmpeg_major.cache_clear()
check(edit.ffmpeg_problem("old") and "7" in edit.ffmpeg_problem("old"), "ffmpeg 6: a message that 7+ is needed")
check(edit.ffmpeg_problem("new") is None and edit.ffmpeg_problem("git") is None, "ffmpeg 7.1 and a git build: fine")
try:
    settings._value("FFMPEG", "old")
    check(False, "«Настройки» refuses ffmpeg 6")
except ValueError:
    check(True, "«Настройки» refuses ffmpeg 6")
check(settings._value("FFMPEG", "new") == "new", "and takes ffmpeg 7")
edit.proc.run = real_run
edit._ffmpeg_major.cache_clear()

# №25: a LUT path with an apostrophe in a filter graph (with a real ffmpeg when there is one)
lut_dir = tmp / "it's dir"
lut_dir.mkdir()
lut = lut_dir / "a'b.cube"
lut.write_text("LUT_3D_SIZE 2\n" + "\n".join(f"{r} {g} {b}" for b in (0, 1) for g in (0, 1) for r in (0, 1)) + "\n", encoding="utf-8")
v = edit.filter_value(lut.as_posix())
check("'" not in v.replace("\\'", ""), "the apostrophe is escaped")
if shutil.which(str(config.FFMPEG)):
    script = tmp / "f.txt"
    script.write_text(f"[0:v]lut3d=file={v},format=yuv420p[v]", encoding="utf-8")
    r = subprocess.run([str(config.FFMPEG), "-v", "error", "-f", "lavfi", "-i", "color=red:s=32x32:d=0.1", "-/filter_complex", str(script),
                        "-map", "[v]", "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    check(r.returncode == 0, f"ffmpeg reads the LUT from a folder with an apostrophe ({r.stderr.strip()[-120:]})")

# №17: a broken frame source does not leave ffmpeg holding the .part
if shutil.which(str(config.FFMPEG)):
    def chunks():
        yield b"\0" * (16 * 16 * 3)
        raise ValueError("frames of shape (1, 2)")
    t0 = time.time()
    try:
        hdr._pipe([str(config.FFMPEG), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "16x16", "-i", "pipe:0",
                   "-f", "null", "-"], chunks())
        check(False, "the frames' error goes up")
    except ValueError:
        check(time.time() - t0 < 20, "the frames' error goes up and ffmpeg is gone (no hang)")

# №18: the writer's broken cache entry is asked again; files are written whole
bad = tmp / "cache.json"
bad.write_text('{"half": ', encoding="utf-8")
check(llm._read_cache(bad) is None, "a broken cache entry counts as missing")
fsio.write_text(tmp / "w.json", '{"a": 1}')
check((tmp / "w.json").read_text(encoding="utf-8") == '{"a": 1}' and not list(tmp.glob("w.part-*")), "fsio.write_text: whole file, no temp left")

# №12: llama-server that refuses the connection -> LLMError in words; a start cancelled mid-load is stopped
import urllib.error  # noqa: E402
llm.cloud = lambda: False


def refused(*a, **k):
    raise urllib.error.URLError(ConnectionRefusedError(10061, "refused"))


real_urlopen = llm.urllib.request.urlopen
llm.urllib.request.urlopen = refused
try:
    llm._post("/v1/chat/completions", {})
    check(False, "a refused llama-server raises LLMError")
except llm.LLMError as e:
    check("llama-server" in str(e), "a refused llama-server: LLMError with a readable text")
llm.urllib.request.urlopen = real_urlopen

stops: list = []


async def session_cancel():
    s = llm.LlamaServer()

    async def start(m):
        await asyncio.sleep(10)

    async def stop():
        stops.append(1)
    s.start, s.stop = start, stop
    llm.SERVER = s

    async def free():
        pass
    llm.COMFY.free = free
    llm.find = lambda mid: type("M", (), {"path": Path("m.gguf"), "name": "m"})()

    async def use():
        async with llm.session("m"):
            pass
    t = asyncio.ensure_future(use())
    await asyncio.sleep(0.2)
    t.cancel()
    try:
        await t
    except asyncio.CancelledError:
        pass
asyncio.run(session_cancel())
check(stops == [1], "a session cancelled while the model loads stops the server")
check(llm.LlamaServer().ready is False, "a server is not «ready» before /health answers")

# graph review №18: a job's error text
check(jobs.error_text(EngineError("ComfyUI не принял граф")) == "ComfyUI не принял граф", "an engine error shows as it is")
t = jobs.error_text(KeyError("p"))
check("KeyError" in t and "studio.log" in t, f"a KeyError shows as an internal error pointing to the log ({t})")

# graph review №15: old finished jobs are pruned
jobs.JOBS.clear()
for k in range(jobs.KEEP_ANY + 5):
    j = jobs.Job(id=f"j{k}", params={}, status="done", result={"big": k}, progress={"thinking": "x"})
    j.finished = 1000.0 + k
    jobs.JOBS[j.id] = j
jobs._prune()
check(len(jobs.JOBS) == jobs.KEEP_ANY, f"past {jobs.KEEP_ANY} finished jobs the oldest go ({len(jobs.JOBS)})")
newest, older = jobs.JOBS[f"j{jobs.KEEP_ANY + 4}"], jobs.JOBS[f"j{jobs.KEEP_ANY + 4 - jobs.KEEP_FULL}"]
check(newest.result and older.result is None and older.progress == {}, "past the newest 200 they lose result and progress")

# №22: a refused LoRA attachment leaves the record as it was
from fastapi import HTTPException  # noqa: E402
from app import lora_catalog  # noqa: E402
writes: list = []
lora_catalog._known = lambda model, lid: ("h3", type("I", (), {"name": "x", "path": Path("x.safetensors")})())
lora_catalog._write = lambda data: writes.append(data)
body = lora_catalog.RecordBody(model="h3", id="x", name="X", type="style", trigger="", insert_trigger=False,
                               attach={"kind": "actor", "id": "a1"})
try:
    lora_catalog.save_record(body)
    check(False, "a style LoRA on an actor is refused")
except HTTPException as e:
    check(e.status_code == 400 and not writes, "a style LoRA on an actor: 400 and nothing written")

print("failed:", failed)
sys.exit(1 if failed else 0)
