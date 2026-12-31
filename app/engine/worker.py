"""H3 in our own worker process (phase 7): h3worker.py runs ComfyUI's core as a library - no server, no port, no
WebSocket, no Comfy Desktop config. The same interface as comfy.Comfy (ensure, run, free, interrupt, stop, state), so
jobs.py and render.py don't care which one shoots.

The worker is ComfyUI's python with ComfyUI's folder as its cwd (its code and packages: torch, comfy-kitchen,
comfy-aimdo). It is put into a Windows Job Object (winjob.py): when H3 Studio dies, the worker goes with it.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

from .. import config
from . import winjob
from .errors import EngineDown, EngineError, Interrupted
from .. import i18n

_REJECTED = "ComfyUI не принял граф:"   # h3worker.py's words (it runs in ComfyUI's python, without app.i18n)


class NoAnswer(EngineDown):
    """The worker did not answer in time."""


def _worker_message(m: Optional[str]) -> Optional[str]:
    if m and m.startswith(_REJECTED):
        return i18n.L(m, "ComfyUI rejected the graph:" + m[len(_REJECTED):])
    return m

START_TIMEOUT = 240   # seconds: importing torch and ComfyUI's nodes
LIST_TIMEOUT, FREE_TIMEOUT = 60, 120   # seconds for a whole request (not for each message)
DRAIN_TIMEOUT = 180   # seconds a cancelled graph has to end (reading 20+ GB of weights can't be interrupted), then a restart
SCRIPT = Path(__file__).with_name("h3worker.py")
KINDS = {"diffusion_models": ("diffusion_models", "unet"), "text_encoders": ("text_encoders", "clip"),
         "vae": ("vae",), "loras": ("loras",), "checkpoints": ("checkpoints",),   # phase 10: LTX 2.3 is one checkpoint,
         "latent_upscale_models": ("latent_upscale_models",)}                     # LTX's second stage upscales the latent


def model_folders() -> dict[str, list[str]]:
    """Where the worker looks for each kind of weights: H3_MODEL_ROOTS and H3_REF_DIR by their sub-folders, LORA_DIRS
    and Krea's and LTX's LoRA folders."""
    out: dict[str, list[str]] = {k: [] for k in KINDS}
    for root in [*config.H3_MODEL_ROOTS, config.H3_REF_DIR]:
        for kind, subs in KINDS.items():
            out[kind] += [str(root / s) for s in subs if (root / s).is_dir()]
    out["loras"] += [str(d) for d in [*config.LORA_DIRS, *config.KREA_LORA_DIRS, *config.LTX23_LORA_DIRS, *config.LTX25_LORA_DIRS,
                                      *config.WAN_LORA_DIRS, *config.MOSS_LORA_DIRS, *config.FLUX2_LORA_DIRS] if d.is_dir()]
    return out


def _log_tail(n: int = 25) -> str:
    try:
        return "\n".join(config.WORKER_LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
    except OSError:
        return ""


LOW_RAM_GB, LOW_RAM_SHARE = 8.0, 0.15   # free physical RAM under max(this, this share of it) counts as low


def low_ram() -> str:
    """A line for the crash message when the computer is short of free RAM, else "": loading a checkpoint into too
    little of it is where torch died with an access violation (2026-11-04, another worker held 40+ GB)."""
    from .. import sysinfo
    r = sysinfo.ram()
    if not r:
        return ""
    free = round(r["total"] - r["used"], 1)
    if free >= max(LOW_RAM_GB, r["total"] * LOW_RAM_SHARE):
        return ""
    return i18n.L(f"Мало свободной памяти ({free:g} ГБ из {r['total']:g}): закройте другие программы или вторую студию и повторите.\n",
                  f"Little free memory ({free:g} GB of {r['total']:g}): close other programs or a second studio and try again.\n")


def crashed() -> str:
    """The message of a worker that died: the low-RAM hint when it applies, before the end of its log."""
    return (i18n.L("Видео-воркер упал. ", "The video worker crashed. ") + low_ram()
            + i18n.L("Конец журнала data\\h3worker.log:\n", "The end of data\\h3worker.log:\n") + _log_tail())


class Worker:
    def __init__(self) -> None:
        self.proc: Optional[subprocess.Popen] = None
        self._job = None
        self._lock = asyncio.Lock()     # start / stop
        self._talk = asyncio.Lock()     # one request at a time on the pipe
        self._events: Optional[asyncio.Queue] = None
        self.started_at: Optional[float] = None
        self.work_pid: Optional[int] = None   # the worker's own process (proc may be a venv's launcher)
        self.warm = False   # the H3 weights are in memory (a shot since the last start / free)
        self.model = "h3"   # phase 10: whose weights `warm` means (a videomodels card id)
        self.folders: Optional[dict] = None   # the weights folders it was started with
        self._rid: Optional[str] = None   # the graph running now (interrupt() names it)

    # ----- state -----
    @property
    def pid(self) -> Optional[int]:
        return self.proc.pid if self.proc and self.proc.poll() is None else None

    @property
    def stats_pid(self) -> Optional[int]:
        """The process that holds the memory, for the header's meters."""
        return (self.work_pid or self.pid) if self.pid else None

    def problems(self) -> list[str]:
        out = []
        if not (config.COMFY_DIR / "ComfyUI" / "comfy").is_dir():
            out.append(i18n.L(f"Не найдено ядро ComfyUI: {config.COMFY_DIR}\\ComfyUI\\comfy («Настройки» или COMFY_DIR в .env)", f"ComfyUI core not found: {config.COMFY_DIR}\\ComfyUI\\comfy («Settings» or COMFY_DIR in .env)"))
        if not config.COMFY_PYTHON.exists():
            out.append(i18n.L(f"Не найден python для H3: {config.COMFY_PYTHON} («Настройки» или COMFY_PYTHON в .env)", f"Python for H3 not found: {config.COMFY_PYTHON} («Settings» or COMFY_PYTHON in .env)"))
        if not any(r.is_dir() for r in config.H3_MODEL_ROOTS):
            out.append(i18n.L("Нет папки с весами H3: ", "No H3 weights folder: ") + "; ".join(map(str, config.H3_MODEL_ROOTS)) + i18n.L(" (H3_MODEL_ROOTS в .env)", " (H3_MODEL_ROOTS in .env)"))
        return out

    def state(self) -> str:
        """off | starting | ready"""
        if self.proc and self.proc.poll() is None:
            return "ready" if self.started_at else "starting"
        return "off"

    # ----- the pipe -----
    def _reader(self, loop: asyncio.AbstractEventLoop, q: asyncio.Queue, stdout) -> None:
        for line in stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            loop.call_soon_threadsafe(q.put_nowait, msg)
        loop.call_soon_threadsafe(q.put_nowait, {"event": "exit"})

    def _send(self, msg: dict) -> None:
        if not self.pid:
            raise EngineDown(i18n.L("Видео-воркер не запущен", "The video worker is not running"))
        try:
            self.proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
            self.proc.stdin.flush()
        except (OSError, ValueError) as e:   # ValueError: the pipe was closed by stop()
            raise EngineDown(crashed()) from e

    async def _next(self, timeout: Optional[float] = None) -> dict:
        try:
            msg = await asyncio.wait_for(self._events.get(), timeout)
        except asyncio.TimeoutError as e:
            raise NoAnswer(i18n.L("Видео-воркер не ответил. Конец журнала data\\h3worker.log:\n", "The video worker did not answer. The end of data\\h3worker.log:\n") + _log_tail()) from e
        if msg.get("event") == "exit":
            self.started_at, self.warm = None, False
            raise EngineDown(crashed())
        return msg

    async def _ask(self, cmd: dict, want: str, timeout: float) -> dict:
        """One request and its answer: every reply carries the request's id, replies to other (older, cancelled)
        requests are skipped, and the whole request has `timeout` seconds - not each message (a stream of a cancelled
        graph's progress never stretches it). A worker that does not answer in time is restarted: it is never left
        in a state nobody knows."""
        async with self._talk:
            await self.ensure()
            rid = uuid.uuid4().hex
            self._send({**cmd, "id": rid})
            deadline = time.monotonic() + timeout
            try:
                while True:
                    msg = await self._next(max(0.05, deadline - time.monotonic()))
                    if msg.get("id") != rid:
                        continue
                    if msg.get("event") == want:
                        return msg
                    if msg.get("event") == "error":
                        raise EngineError(_worker_message(msg.get("message")) or i18n.L("ошибка видео-воркера", "video worker error"))
            except NoAnswer:
                await self.stop()
                raise

    # ----- start / stop -----
    async def ensure(self, on_status: Callable[[str], None] = lambda s: None) -> None:
        async with self._lock:
            if self.pid and self.started_at:
                return
            if self.proc:
                await self.stop()
            if issues := self.problems():
                raise EngineError("; ".join(issues))
            self.folders = model_folders()   # what it is told now; jobs.shoot restarts it when that changes
            self.attention = config.COMFY_ATTENTION   # the same for the attention mode (the «Быстрое внимание» switch)
            settings = {"input": str(config.COMFY_INPUT), "output": str(config.COMFY_OUTPUT), "folders": self.folders,
                        "attention": config.COMFY_ATTENTION,
                        "args": [*(["--use-ck-attention"] if config.COMFY_ATTENTION == "ck" else []), *config.COMFY_ARGS]}
            sfile = config.DATA_DIR / "h3worker.json"
            sfile.write_text(json.dumps(settings, ensure_ascii=False, indent=1), encoding="utf-8")
            _keep_previous_log()
            log = open(config.WORKER_LOG, "w", encoding="utf-8", errors="replace")
            env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
            on_status(i18n.L("Запускаю H3…", "Starting H3…"))
            self.started_at, self.warm = None, False
            try:
                self.proc = subprocess.Popen([str(config.COMFY_PYTHON), "-s", str(SCRIPT), str(sfile)],
                                             cwd=config.COMFY_DIR / "ComfyUI", stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=log, env=env, text=True, encoding="utf-8", errors="replace",
                                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            finally:
                log.close()
            if self._job:   # never lose a handle: the old tree goes with it
                winjob.close(self._job)
            self._job = winjob.kill_with_us(self.proc.pid)
            self._events = asyncio.Queue()
            threading.Thread(target=self._reader, args=(asyncio.get_running_loop(), self._events, self.proc.stdout),
                             daemon=True).start()
            t0 = time.time()
            try:
                while True:
                    msg = await self._next(max(1.0, START_TIMEOUT - (time.time() - t0)))
                    if msg.get("event") == "ready":
                        self.started_at, self.work_pid = time.time(), msg.get("pid")
                        return
            except BaseException:   # it did not start (or the start was cancelled): no half-started worker stays
                await self.stop()
                raise

    async def stop(self) -> None:
        """The worker ends: EOF first (it leaves its loop), killed after 10 s. Cancellation-safe: whatever happens to
        the caller meanwhile, the process is killed and its job handle closed (the tree goes with it) - a cancel in
        the wait left a worker with 20-40 GB of RAM living beside the next one."""
        p, job = self.proc, self._job
        self.proc, self._job, self.started_at, self.warm = None, None, None, False
        try:
            if p and p.poll() is None:
                try:
                    p.stdin.close()   # the worker leaves its loop on EOF
                except OSError:
                    pass
                await asyncio.shield(asyncio.to_thread(_wait_quietly, p, 10))
        finally:
            if p and p.poll() is None:
                if job is None:   # not in a job object (AssignProcessToJobObject failed): its children too
                    _taskkill(p.pid)
                try:
                    p.kill()
                except OSError:
                    pass
            winjob.close(job)

    async def free(self) -> None:
        """Unload the models but keep the worker (the next shot loads them again from the disk cache)."""
        self.warm = False
        if not (self.pid and self.started_at):
            return
        try:
            await self._ask({"cmd": "free"}, "freed", FREE_TIMEOUT)
        except EngineError as e:
            # the free failed, hung or killed the worker (2026-12-11: an access violation in ComfyUI's unload): a
            # process that ends gives back all its memory, so the free is done either way - the worker is stopped
            # and the next shot starts a fresh one. A model swap never fails on the unloading of the old model.
            from .. import console
            console.trace("worker free")
            console.event("!", "amber", i18n.L("Видео-воркер не выгрузил модели и перезапущен: ", "The video worker failed to unload its models and was restarted: ")
                          + str(e).splitlines()[0][:200])
            await self.stop()

    async def interrupt(self) -> None:
        """Stop the graph that runs now (only that one: the worker ignores an interrupt for another id)."""
        if self.pid and self._rid:
            try:
                self._send({"cmd": "interrupt", "id": self._rid})   # read on the worker's own thread, even mid-graph
            except EngineError:
                pass

    async def _list(self, cmd: dict) -> list[str]:
        return list((await self._ask(cmd, "list", LIST_TIMEOUT)).get("names") or [])

    async def lora_names(self) -> list[str]:
        return await self._list({"cmd": "loras"})

    async def object_info(self, node: str) -> dict:
        """Only what jobs.py asks: the UNETLoader's list of diffusion models (the shape of ComfyUI's /object_info)."""
        if node != "UNETLoader":
            return {}
        names = await self._list({"cmd": "models", "kind": "diffusion_models"})
        return {"input": {"required": {"unet_name": [names]}}}

    # ----- running a graph -----
    async def run(self, graph: dict, on_node: Callable[[str], None], on_progress: Callable[[int, int, str], None]) -> dict:
        """The API-format graph -> the outputs {node_id: {...}} as ComfyUI's history gives them.

        Cancelled: the pipe is not given to the next request while the worker is still in this graph (it notices
        «стоп» only between layers or nodes; reading 20+ GB of weights is not interrupted). The graph is interrupted
        and its end (done / interrupted / error of this id) is waited for, shielded from a second cancel, at most
        DRAIN_TIMEOUT seconds - after that the worker is restarted."""
        await self._talk.acquire()
        handed = False   # the drain task releases _talk
        try:
            await self.ensure()
            rid = uuid.uuid4().hex
            self._send({"cmd": "run", "id": rid, "graph": graph})
            self._rid = rid
            try:
                while True:
                    msg = await self._next()
                    if msg.get("id") != rid:
                        continue   # an older (cancelled) graph's tail, another request's answer
                    ev = msg.get("event")
                    if ev == "executing":
                        on_node(str(msg.get("node")))
                    elif ev == "progress":
                        on_progress(int(msg.get("value", 0)), int(msg.get("max", 0)), str(msg.get("node")))
                    elif ev == "done":
                        return msg.get("outputs") or {}
                    elif ev == "interrupted":
                        raise Interrupted(i18n.L("остановлено", "stopped"))
                    elif ev == "error":
                        raise EngineError(_worker_message(msg.get("message")) or i18n.L("ошибка видео-воркера", "video worker error"))
            except asyncio.CancelledError:
                handed = True
                await asyncio.shield(asyncio.ensure_future(self._drain(rid)))
                raise
        finally:
            self._rid = None
            if not handed:
                self._talk.release()

    async def _drain(self, rid: str) -> None:
        """A cancelled graph: interrupt it and wait for its end; no end in DRAIN_TIMEOUT - restart the worker. Then
        the pipe is free (_talk released here, whatever happens)."""
        try:
            try:
                self._send({"cmd": "interrupt", "id": rid})
            except EngineError:
                return   # not running any more: nothing to wait for
            deadline = time.monotonic() + DRAIN_TIMEOUT
            while True:
                msg = await self._next(max(0.05, deadline - time.monotonic()))
                if msg.get("id") == rid and msg.get("event") in ("done", "interrupted", "error"):
                    return
        except EngineError:   # no answer in time, or it died: a fresh worker for the next job
            await self.stop()
        finally:
            self._talk.release()


def _wait_quietly(p: subprocess.Popen, timeout: float) -> None:
    try:
        p.wait(timeout)
    except subprocess.TimeoutExpired:
        pass


def _taskkill(pid: int) -> None:
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=15,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        pass


def _keep_previous_log() -> None:
    """The last run's log (a crash's trace) is kept as h3worker.prev.log: a crashed shot restarts the worker at once,
    and its new log must not wipe the one that says why."""
    try:
        if config.WORKER_LOG.exists() and config.WORKER_LOG.stat().st_size:
            os.replace(config.WORKER_LOG, config.WORKER_LOG.with_name(config.WORKER_LOG.stem + ".prev.log"))
    except OSError:
        pass
