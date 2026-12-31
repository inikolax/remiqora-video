"""The GPU queue: one job at a time, in order, with one worker - the LLM and H3 never run together.
A job is a scene of the lab (kind "scene") or a task (any other kind: its coroutine is given to submit_task, its
answer lands in job.result): the writer's calls, a project's shooting (kind "render", render.py). State is in memory (it is only a progress display); finished scenes live in outputs/ as
<name>.mp4 + <name>.png (last frame) + <name>.json."""
from __future__ import annotations

import asyncio
import json
import shutil
import time
import uuid
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Awaitable, Callable, Optional

from . import config, timings
from .engine import graphs
from .engine.comfy import COMFY, EngineDown, EngineError, Interrupted, output_files
from .llm import client as llm
from . import loras as lora_lib
from . import comfy_inputs, console, fsio, i18n, journal, proc



@dataclass
class Job:
    id: str
    params: dict
    kind: str = "scene"         # scene | describe | write ...
    status: str = "queued"      # queued | running | done | error | cancelled
    phase: str = "queued"       # queued | starting | loading | encoding | sampling | decoding | saving | llm | done
    step: int = 0
    steps: int = graphs.STEPS
    estimate: float = 0         # seconds, for "about N min left"
    file: Optional[str] = None  # name in outputs/
    result: Any = None          # what a task answered
    progress: dict = field(default_factory=dict)   # a render's per-scene state, for the video screen
    stop_after: bool = False    # a render: stop after the scene being shot
    error: Optional[str] = None
    created: float = field(default_factory=time.time)
    started: Optional[float] = None
    finished: Optional[float] = None

    def public(self) -> dict:
        d = asdict(self)
        d["elapsed"] = round((self.finished or time.time()) - self.started, 1) if self.started else 0
        d["queue_pos"] = queue_pos(self.id) if self.status == "queued" else 0
        d["can_retry"] = can_retry(self)
        return d

    def brief(self) -> dict:
        """The queue panel's history row: what it shows and opens, without the result and the progress (a writer's
        thinking, a render's plan) - the panel reads up to HISTORY rows."""
        pr = self.progress or {}
        return {"id": self.id, "kind": self.kind, "status": self.status, "phase": self.phase, "step": self.step,
                "steps": self.steps, "estimate": self.estimate, "file": self.file, "error": self.error,
                "created": self.created, "started": self.started, "finished": self.finished, "params": self.params,
                "stop_after": self.stop_after,
                "elapsed": round((self.finished or time.time()) - self.started, 1) if self.started else 0,
                "queue_pos": queue_pos(self.id) if self.status == "queued" else 0, "can_retry": can_retry(self),
                # the few progress words the panel's titles read (a write job's stage, an autopilot's)
                "progress": {k: pr[k] for k in ("stage", "message", "current", "scene", "done", "total") if k in pr}
                            | ({"auto": {"stage": pr["auto"].get("stage")}} if isinstance(pr.get("auto"), dict) else {})}


class _Line:
    """The waiting jobs' ids in order - an asyncio.Queue that also lets a waiting job go first («В начало очереди»).
    A getter waits on a future of its own loop (no loop is bound at import)."""

    def __init__(self) -> None:
        self.ids: deque[str] = deque()
        self._waiters: deque[asyncio.Future] = deque()

    def put_nowait(self, job_id: str) -> None:
        self.ids.append(job_id)
        self._wake()

    def _wake(self) -> None:
        while self._waiters:
            w = self._waiters.popleft()
            if not w.done():
                w.set_result(None)
                return

    async def get(self) -> str:
        while not self.ids:
            w = asyncio.get_running_loop().create_future()
            self._waiters.append(w)
            try:
                await w
            except asyncio.CancelledError:
                if w in self._waiters:
                    self._waiters.remove(w)
                raise
        return self.ids.popleft()

    def to_front(self, job_id: str) -> bool:
        if job_id not in self.ids:
            return False
        self.ids.remove(job_id)
        self.ids.appendleft(job_id)
        return True

    def qsize(self) -> int:
        return len(self.ids)


JOBS: dict[str, Job] = {}
_queue = _Line()
_current: dict = {"task": None, "id": None}
_tasks: dict[str, Callable[[Job], Awaitable[Any]]] = {}
# what «Повторить» needs of a task: its function and first estimate (a task's function takes the job, so the same
# function runs again in a new job with the same params); dropped with the job's result (_prune)
_again: dict[str, tuple[Callable[[Job], Awaitable[Any]], float]] = {}
# kinds that refuse a second live job of the same project (their endpoints say «уже снимается»): a retry too
ONE_PER_PROJECT = ("render", "autopilot", "graph", "write", "rewrite")
HISTORY = 50   # the queue panel's history rows (GET /api/jobs/history)


def queue_pos(job_id: str) -> int:
    """A waiting job's place in the line, 1 = next; 0 when not waiting."""
    n = 0
    for i in _queue.ids:
        j = JOBS.get(i)
        if j and j.status == "queued":
            n += 1
            if i == job_id:
                return n
    return 0


def submitting(pid: str):
    """A project's lock, held by a route from its «is a job running already?» to submit_task: the routes run in threads,
    and of two presses at once both saw no job (the second one then went on past the first one's stop)."""
    return fsio.lock("submit:" + pid)


def can_retry(job: Job) -> bool:
    return job.status in ("error", "cancelled") and (job.kind == "scene" or job.id in _again)


def to_front(job_id: str) -> bool:
    """«В начало очереди»: a waiting job goes next after the running one."""
    job = JOBS.get(job_id)
    return bool(job and job.status == "queued" and _queue.to_front(job_id))


class RetryError(Exception):
    def __init__(self, status: int, text: str):
        super().__init__(text)
        self.status = status


def retry(job_id: str) -> Job:
    """«Повторить»: a failed or cancelled job again with the same params, as a new job at the end of the line. A lab
    scene is submitted again (its seed too: the same shot); a task runs its same function again."""
    job = JOBS.get(job_id)
    if not job:
        raise RetryError(404, i18n.L("Задача не найдена", "Job not found"))
    if job.status not in ("error", "cancelled"):
        raise RetryError(400, i18n.L("Повторить можно только упавшую или отменённую задачу", "Only a failed or cancelled job can be retried"))
    if not can_retry(job):
        raise RetryError(400, i18n.L("Эту задачу уже не повторить: запустите её заново с её экрана", "This job can't be retried any more: start it again from its screen"))
    if job.kind == "scene":
        return submit(dict(job.params))
    pid = (job.params or {}).get("project")
    with submitting(pid or job.id):
        if pid and job.kind in ONE_PER_PROJECT and any(
                j.status in ("queued", "running") and j.kind in ONE_PER_PROJECT and j.params.get("project") == pid for j in JOBS.values()):
            raise RetryError(409, i18n.L("Этот проект уже в работе: дождитесь его задачи", "This project is already busy: wait for its job"))
        fn, est = _again[job.id]
        return submit_task(job.kind, dict(job.params), fn, est)


def estimate(p: dict) -> float:
    """Seconds for one warm scene: from this machine's recent shots (timings.py), of its model (phase 10)."""
    from . import videomodels
    c = videomodels.card(p.get("model"))
    if c.id == "h3":
        return timings.scene_seconds(p["quality"], p["width"], p["height"], p["length"])
    cw, ch = videomodels.size(c, 16 / 9, p["quality"])
    base = c.base.get(p["quality"], c.base["draft"]) * p["width"] * p["height"] / (cw * ch) * p["length"] / videomodels.frames(c, 5)
    return timings.scene_seconds(videomodels.timing_key(c, p["quality"]), p["width"], p["height"], p["length"], base)


def cold_extra(quality: str, model: str = "h3") -> float:
    """What a scene costs on top when ComfyUI must start or load the model first (another model in memory counts)."""
    from . import videomodels
    from .engine.comfy import COMFY
    if COMFY.warm and getattr(COMFY, "model", "h3") == model:
        return 0.0
    return timings.cold_seconds(videomodels.timing_key(videomodels.card(model), quality)) + (0 if COMFY.pid else 12)


def submit(params: dict) -> Job:
    job = Job(id=uuid.uuid4().hex[:10], params=params, estimate=round(estimate(params)))
    JOBS[job.id] = job
    _queue.put_nowait(job.id)
    return job


def submit_task(kind: str, params: dict, fn: Callable[[Job], Awaitable[Any]], estimate: float = 30) -> Job:
    """An LLM job: `fn(job)` runs in the queue, its return value becomes job.result."""
    job = Job(id=uuid.uuid4().hex[:10], params=params, kind=kind, steps=0, estimate=estimate)
    JOBS[job.id] = job
    _tasks[job.id] = fn
    _again[job.id] = (fn, estimate)
    _queue.put_nowait(job.id)
    return job


def cancel(job_id: str) -> bool:
    job = JOBS.get(job_id)
    if not job or job.status not in ("queued", "running"):
        return False
    if job.status == "queued":
        job.status, job.phase, job.finished = "cancelled", "done", time.time()
        _tasks.pop(job_id, None)
    elif _current["id"] == job_id and _current["task"]:
        _current["task"].cancel()
    return True


def history(n: int = HISTORY) -> list[dict]:
    """The queue panel: the running job, the waiting ones in their order, then the finished ones newest first - n at most."""
    run = [j for j in JOBS.values() if j.status == "running"]
    wait = sorted((j for j in JOBS.values() if j.status == "queued"), key=lambda j: queue_pos(j.id) or 10**9)
    ended = sorted((j for j in JOBS.values() if j.status not in ("queued", "running")),
                   key=lambda j: j.finished or j.created, reverse=True)
    return [j.brief() for j in (run + wait + ended)[:max(1, n)]]


def busy() -> bool:
    return _current["id"] is not None


async def comfy_loras(job: Job, items: list[dict]) -> list[tuple[str, float]]:
    """(name as ComfyUI lists it, strength). A LoRA folder ComfyUI doesn't know yet (LORA_DIRS changed, a new
    sub-folder) costs one restart of ComfyUI: it reads our paths yaml only at start."""
    want = []
    for item in items:
        info = lora_lib.get(item["id"])
        if not info:
            raise EngineError(i18n.L(f"LoRA не найдена: {item.get('name', item['id'])}", f"LoRA not found: {item.get('name', item['id'])}"))
        if info.verdict == "blocked":
            raise EngineError(i18n.L(f"LoRA «{info.name}» нельзя использовать: {info.note}", f"LoRA «{info.name}» can't be used: {info.note}"))
        want.append((info, float(item["strength"])))
    if not want:
        return []
    known = set(await COMFY.lora_names())
    if any(i.comfy_name not in known for i, _ in want) and COMFY.pid:
        job.phase = "starting"
        await COMFY.stop()
        await COMFY.ensure()
        known = set(await COMFY.lora_names())
    missing = [i.name for i, _ in want if i.comfy_name not in known]
    if missing:
        raise EngineError(i18n.L("ComfyUI не видит LoRA: ", "ComfyUI can't see the LoRA: ") + ", ".join(missing))
    return [(i.comfy_name, s) for i, s in want]


async def _ref_models(job: Job) -> None:
    """Ref2VA needs the ref2va weights and their turbo LoRA from H3_REF_DIR (the worker is given the folder at its
    start; a changed folder restarts it - see shoot)."""
    async def have() -> bool:
        unets = (await COMFY.object_info("UNETLoader")).get("input", {}).get("required", {}).get("unet_name", [[]])[0]
        return config.H3_REF_UNET in unets and config.H3_REF_LORA in await COMFY.lora_names()
    if await have():
        return
    if not (config.H3_REF_DIR / "diffusion_models" / config.H3_REF_UNET).exists():
        raise EngineError(i18n.L(f"Нет модели Ref2VA: {config.H3_REF_DIR}\\diffusion_models\\{config.H3_REF_UNET} («Настройки» или H3_REF_DIR в .env)", f"No Ref2VA model: {config.H3_REF_DIR}\\diffusion_models\\{config.H3_REF_UNET} («Settings» or H3_REF_DIR in .env)"))
    # the worker is told every folder at its start: missing means not there
    raise EngineError(i18n.L(f"Видео-воркер не видит {config.H3_REF_UNET} или {config.H3_REF_LORA} в {config.H3_REF_DIR}", f"The video worker can't see {config.H3_REF_UNET} or {config.H3_REF_LORA} in {config.H3_REF_DIR}"))


async def engine(job: Job, model: str, loras: list[dict], ref: bool = False) -> list[tuple[str, float]]:
    """The worker up for a model's weights (a videomodels card id): the LLM down, the worker told of every weights
    folder, another model in memory freed first (two 20 GB models never share it), Ref2VA's weights seen. -> the LoRA
    as ComfyUI names them. A scene (shoot) and «Видео → видео» (v2v.py) start their graphs after this."""
    from . import videomodels
    card = videomodels.card(model)
    if (missing := videomodels.weights_missing(card)):
        raise EngineError(i18n.L(f"{card.name}: нет файлов " + ", ".join(missing) + f" («Настройки» → {card.name})", f"{card.name}: missing files " + ", ".join(missing) + f" («Settings» → {card.name})"))
    await llm.SERVER.stop()   # normally already down: a writer job stops it after itself
    await COMFY.ensure()
    from .engine.worker import model_folders
    if (getattr(COMFY, "folders", None) is not None and COMFY.folders != model_folders()) or \
            getattr(COMFY, "attention", config.COMFY_ATTENTION) != config.COMFY_ATTENTION:
        job.phase = "starting"   # a weights folder appeared since the worker started (a download): it must know it
        await COMFY.stop()
        await COMFY.ensure()
    if getattr(COMFY, "model", "h3") != card.id:
        if COMFY.warm:
            job.phase = "loading"
            await COMFY.free()   # another model is in memory: out with it first
            if _worker_bloated():
                job.phase = "starting"   # what free() left still fills the RAM: a fresh process instead
                await COMFY.stop()
                await COMFY.ensure()
        COMFY.model = card.id
    if ref:
        await _ref_models(job)
    return await comfy_loras(job, loras)


WORKER_RAM_SHARE = 0.5   # a local worker holding more of the RAM than this after free() is restarted on a model swap


def _worker_bloated() -> bool:
    """The local worker still holds most of the RAM after unloading: loading the next model's 10+ GB beside it is
    where torch died with an access violation (2026-11-04)."""
    if config.ENGINE == "remote" or not COMFY.pid:
        return False
    from . import sysinfo
    held, ram = sysinfo.process_ram(COMFY.stats_pid), sysinfo.ram()
    return bool(held and ram and held > ram["total"] * WORKER_RAM_SHARE)


def _worker_died() -> bool:
    """The local worker's process is gone (a crash, not a scene's error): a retry starts it again."""
    return config.ENGINE != "remote" and COMFY.proc is not None and COMFY.pid is None


def scene_graph(model: str, prompt: str, width: int, height: int, length: int, seed: int, prefix: str,
                names: list[tuple[str, float]], first_frame: Optional[str] = None, ref_images: list[str] = (),
                track: Optional[str] = None, track_start: float = 0.0, voice: Optional[dict] = None,
                last_frame: Optional[str] = None, audio: Optional[str] = None, audio_from: float = 0.0, speed: float = 1.0) -> dict:
    """A scene's graph for the worker, by its model (a videomodels card id) - what shoot() sends, and what the scene's
    «Граф для ComfyUI» shows without shooting (render.scene_graph_preview)."""
    from . import videomodels
    from .engine import other_graphs
    card = videomodels.card(model)
    if card.id == "h3":
        return graphs.scene(prompt, width, height, length, seed, prefix, names, first_frame, list(ref_images), audio=audio, audio_from=audio_from)
    if videomodels.family(card) == "wan5b":
        return other_graphs.wan(prompt, width, height, length, seed, prefix, names, first_frame, card.id == "wan5b_fast")
    if card.id == "ltx25":
        return other_graphs.ltx25(prompt, width, height, length, seed, prefix, names, first_frame, last_frame, speed)
    return other_graphs.ltx23(prompt, width, height, length, seed, prefix, names, first_frame, track, track_start, voice, last_frame)


async def shoot(job: Job, prompt: str, width: int, height: int, length: int, seed: int, loras: list[dict],
                first_frame: Optional[str], prefix: str, quality: str = "draft",
                ref_images: list[str] = (), model: str = "h3", track: Optional[str] = None,
                track_start: float = 0.0, voice: Optional[dict] = None, last_frame: Optional[str] = None,
                audio: Optional[str] = None, audio_from: float = 0.0) -> tuple[str, Optional[str]]:
    """One scene through ComfyUI: (the mp4, the last frame png) in COMFY_OUTPUT. job.phase / step follow it; the time
    goes to timings.py, so the next estimates are this machine's. `model` - a videomodels card (phase 10): its graph
    (other_graphs.py), its sampler's steps; another model than the one in memory frees the worker first, so two 20 GB
    models never share it. `track` (LTX 2.3): a file in COMFY_INPUT the picture is made to, from `track_start`. `voice`
    (LTX 2.3, ID-LoRA): {lora: {id, strength}, voice: a file in COMFY_INPUT, from, secs, identity}. `last_frame` (LTX,
    flf2v): a picture in COMFY_INPUT the scene ends on. `audio` (H3): a file in COMFY_INPUT the scene is drawn under,
    from `audio_from` seconds of it (graphs.scene)."""
    from . import videomodels
    from .engine import other_graphs
    card = videomodels.card(model)
    h3 = card.id == "h3"
    phase_of = graphs.phase_of if h3 else other_graphs.phase_of
    samplers = (graphs.SAMPLE,) if h3 else other_graphs.SAMPLERS
    done_before = {"n": 0}   # LTX: the second stage's steps go on from the first's
    # until the sampler reports its first step the worker is mostly loading weights: ComfyUI loads a model when a node
    # first needs it (the cloud's first scene: ~3 min from the network volume), and a 24 GB card swaps the text
    # encoder and the model every scene. A warm local card does not wait there, so it keeps its phases.
    swaps = {"on": config.ENGINE == "remote" or not COMFY.warm, "sampled": False}

    def on_node(node: str) -> None:
        if ph := phase_of(node):
            job.phase = "loading" if swaps["on"] and not swaps["sampled"] and ph in ("encoding", "sampling") else ph
        if node == "sample2":
            done_before["n"] = len(other_graphs.LTX_SIGMAS_1.split(",")) - 1

    def on_progress(value: int, maximum: int, node: str) -> None:
        if node in samplers:
            swaps["sampled"] = True
            job.phase, job.step = "sampling", done_before["n"] + value
            job.steps = maximum if h3 or videomodels.family(card) == "wan5b" else card.steps

    # the steps are known before the sampler reports any: the sampler's node is announced first, and 0 of 0 steps
    # made the video screen say NaN%
    job.phase, job.step, job.steps = "starting", 0, (graphs.REF_STEPS if ref_images else graphs.STEPS) if h3 else card.steps
    names = await engine(job, card.id, loras + ([voice["lora"]] if voice else []), bool(ref_images) and h3)
    idv = None
    if voice:   # the ID-LoRA as ComfyUI names it is the last; the graph puts it on after the others
        (lname, lstrength), names = names[-1], names[:-1]
        idv = {**voice, "lora": lname, "strength": lstrength}
    t0, cold = time.time(), not COMFY.warm
    job.phase = "loading"
    graph = scene_graph(card.id, prompt, width, height, length, seed, prefix, names, first_frame, ref_images, track, track_start, idv, last_frame, audio, audio_from,
                        lora_lib.slow_speed(loras) if card.id == "ltx25" else 1.0)
    if h3 and KEPT and (k := graphs.te_key(graph)) in KEPT:
        graphs.use_kept(graph, k)   # its prompt was encoded ahead (encode_ahead): the TE isn't loaded for it
    try:
        files = output_files(await COMFY.run(graph, on_node, on_progress))
    except Interrupted:
        raise
    except EngineError as e:
        # out of video memory after several scenes (a 24 GB cloud card, 2026-11-01: the 5th scene of a run): the
        # memory is fragmented or a model stayed in - everything out and the same scene once more. The same for the
        # Windows guard of RAM + page file (h3worker.py). KEPT stays: a conditioning free() drops, the node encodes itself
        said = str(e).lower()
        if "out of memory" in said or "not enough memory (ram + page file)" in said:
            job.phase = "loading"
            await COMFY.free()
        # the local worker died (2026-11-04, four times in a night: an access violation in torch reading the LTX 2.3
        # text encoder into a worker that held 40+ GB of RAM): run() starts a fresh one, the same scene once more
        elif not _worker_died():
            raise
        else:
            job.phase = "starting"
        try:
            files = output_files(await COMFY.run(graph, on_node, on_progress))
        except EngineDown as again:
            again.twice = isinstance(e, EngineDown)   # two crashes in a row: a run of many scenes stops at it (render.run)
            raise
    mp4 = next((f for f in files if f.endswith(".mp4")), None)
    if not mp4:
        raise EngineError(i18n.L("ComfyUI закончил без mp4", "ComfyUI finished without an mp4"))
    COMFY.warm = True
    timings.record(videomodels.timing_key(card, quality, bool(ref_images) and h3), width, height, length, len(loras), time.time() - t0, cold)
    return mp4, next((f for f in files if f.endswith(".png")), None)


async def sound(job: Job, prompt: str, width: int, height: int, length: int, seed: int, loras: list[dict], video: str,
                prefix: str) -> Optional[str]:
    """LTX 2.5: the sound made again for a shot whose picture is there (`video`, a file in COMFY_INPUT; the graph:
    other_graphs.ltx25_sound) -> the FLAC in COMFY_OUTPUT, None when the graph saved none. The weights are the shot's,
    still in memory; job.phase / step follow it as a shot's first stage."""
    from .engine import other_graphs
    steps = len(other_graphs.LTX_SIGMAS_1.split(",")) - 1

    def on_node(node: str) -> None:
        if ph := other_graphs.phase_of(node):
            job.phase = ph

    def on_progress(value: int, maximum: int, node: str) -> None:
        if node in other_graphs.SAMPLERS:
            job.phase, job.step, job.steps = "sampling", value, steps

    names = await engine(job, "ltx25", loras)
    graph = other_graphs.ltx25_sound(prompt, width, height, length, seed, prefix, video, names)
    files = output_files(await COMFY.run(graph, on_node, on_progress))
    return next((f for f in files if f.endswith(".flac")), None)


async def encode_ahead(job: Job, scene_graphs: list[dict]) -> int:
    """The text-encoder pass ahead of a run's H3 scenes: the conditioning parts of their graphs (graphs.text_part) in
    one graph, so the 32B TE loads once for them all instead of once a scene (and H3 after it). The worker keeps their
    conditionings by a key of their inputs (graphs.te_key, h3nodes.STORE); shoot() gives a scene with such a key its
    kept one (graphs.use_kept). A scene whose inputs turn out other (a retake with another prompt) has another key and
    encodes as before, so nothing a scene makes depends on this pass. Plain H3 scenes only (Ref2VA's aren't kept).
    Best effort: an error here is only logged. -> the number of scenes encoded."""
    keys = list(dict.fromkeys(k for k in map(graphs.te_key, scene_graphs) if k))
    if not config.H3_TE_AHEAD or len(keys) < 2:
        return 0   # one scene: its own graph loads the TE the same once
    g: dict = {}
    for n, sg in enumerate(scene_graphs):
        if (k := graphs.te_key(sg)) in keys and not any(x.get("inputs", {}).get("key") == k for x in g.values()):
            g.update(graphs.text_part(sg, f"te{n}_", k))
    try:
        await engine(job, "h3", [])
        job.phase, job.step = "encoding", 0
        t0 = time.time()
        await COMFY.run(g, lambda node: None, lambda value, maximum, node: None)
        job.progress.setdefault("te_ahead", []).append({"scenes": len(keys), "seconds": round(time.time() - t0, 1)})
    except Interrupted:
        raise
    except Exception as e:  # noqa: BLE001 - the scenes encode their own prompts then, as without this pass
        console.trace(f"job {job.id} encode_ahead: {e}")
        return 0
    KEPT.update(keys)
    return len(keys)


# the conditionings the worker keeps (h3nodes.STORE) by graphs.te_key: a scene with one of these takes it from there
# (graphs.use_kept); one the worker has lost since (a restart, «free», more than it keeps) is encoded by the node itself
KEPT: set[str] = set()


def _said(e: Exception) -> bool:
    """An error written for the user (in their language): the engine's, the writer's, the cloud's, a download's."""
    from .cloud.providers import ProviderError
    from .downloads import DownloadError
    return isinstance(e, (EngineError, llm.LLMError, ProviderError, DownloadError))


def error_text(e: BaseException) -> str:
    """What a failed job shows: an error written for the user as it is; anything else («'p'», «[WinError 5] …») as an
    internal error that points to the log, in the UI's language."""
    detail = getattr(e, "detail", None)   # an HTTPException raised inside a task: its own text
    if isinstance(detail, str) and detail:
        return detail
    if isinstance(e, Exception) and _said(e) and str(e):
        return str(e)
    what = f"{type(e).__name__}: {e}" if str(e) else type(e).__name__
    return i18n.L(f"Внутренняя ошибка ({what}). Подробности — в data\\studio.log",
                  f"Internal error ({what}). Details in data\\studio.log")


KEEP_FULL, KEEP_ANY = 200, 1000   # finished jobs: this many keep their result and progress, this many are kept at all


def _prune() -> None:
    """JOBS does not grow for good (a night's runs are hundreds of jobs, each with its plan and the writer's thinking):
    finished jobs past the newest KEEP_FULL lose their result and progress, past KEEP_ANY they go."""
    done = sorted((j for j in JOBS.values() if j.status in ("done", "error", "cancelled")),
                  key=lambda j: j.finished or j.created, reverse=True)
    for j in done[KEEP_FULL:KEEP_ANY]:
        j.result, j.progress = None, {}
        _again.pop(j.id, None)
    for j in done[KEEP_ANY:]:
        JOBS.pop(j.id, None)
        _tasks.pop(j.id, None)
        _again.pop(j.id, None)


async def _stop_engine(job: Job) -> None:
    """A cancelled job's graph stopped (the worker's run() drains it itself; this covers a graph started elsewhere).
    Never raises: the queue goes on whatever the engine says."""
    try:
        await COMFY.interrupt()
    except Exception:  # noqa: BLE001 - a broken link must not keep the job from ending
        console.trace(f"job {job.id}: interrupt")


async def _run_scene(job: Job) -> None:
    p = job.params
    t0 = time.time()
    try:
        job.estimate += round(cold_extra(p["quality"], p.get("model", "h3")))
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        name = f"{stamp}_{p['seed']}_{job.id[:4]}"
        mp4, png = await shoot(job, p["prompt"], p["width"], p["height"], p["length"], p["seed"], p.get("loras", []),
                               p.get("first_frame"), f"h3studio/{name}", p["quality"], model=p.get("model", "h3"))
        shutil.move(mp4, config.OUTPUT_DIR / f"{name}.mp4")
        from . import render, videomodels
        if not videomodels.card(p.get("model")).sound:
            await asyncio.to_thread(render.add_silence, config.OUTPUT_DIR / f"{name}.mp4")
        if png:
            shutil.move(png, config.OUTPUT_DIR / f"{name}.png")
        meta = {"params": p, "created": datetime.now().isoformat(timespec="seconds"), "seconds": round(time.time() - t0, 1)}
        (config.OUTPUT_DIR / f"{name}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        job.file, job.status, job.phase = f"{name}.mp4", "done", "done"
    except asyncio.CancelledError:
        job.status, job.phase = "cancelled", "done"
        await _stop_engine(job)
    except Exception as e:  # noqa: BLE001 - shown in the UI
        console.trace(f"job {job.id} {job.kind}")   # the full traceback into data/studio.log; the console gets one line
        job.status, job.phase, job.error = "error", "done", error_text(e)
    finally:
        job.finished = time.time()


async def _run_task(job: Job) -> None:
    fn = _tasks.pop(job.id)
    llm.think_into(job.progress)   # its writer calls stream their thinking into job.progress["thinking"]
    try:
        job.phase = "starting" if job.kind in ("render", "graph", "take", "autopilot") else "llm"
        job.result = await fn(job)
        job.status, job.phase = "done", "done"
    except asyncio.CancelledError:
        job.status, job.phase = "cancelled", "done"
        if job.kind in ("render", "graph", "take", "autopilot"):
            await _stop_engine(job)
    except Exception as e:  # noqa: BLE001 - shown in the UI
        console.trace(f"job {job.id} {job.kind}")   # the full traceback into data/studio.log; the console gets one line
        job.status, job.phase, job.error = "error", "done", error_text(e)
    finally:
        job.finished = time.time()


async def _run(job: Job) -> None:
    """A job with its own scopes: the tools it started (ffmpeg, rtx_vsr, RIFE) are killed when it is cancelled or
    fails, and the files it put into ComfyUI's input are removed when it ends. The models' settings stay as they were
    when it began (settings.RUN_KEYS): what is saved under a key was made with that key's settings."""
    from . import settings
    with proc.scope(), comfy_inputs.scope(), config.frozen(settings.RUN_KEYS):
        await (_run_scene(job) if job.kind == "scene" else _run_task(job))


async def worker() -> None:
    """The queue. Nothing a job does may end this loop: an exception that got past the job's own handlers (one in
    the cancel handler, say) marks the job and the loop goes on - before, the queue died with it for good."""
    while True:
        job = JOBS.get(await _queue.get())
        if not job or job.status != "queued":
            continue
        job.status, job.started = "running", time.time()
        _current["id"] = job.id
        _current["task"] = asyncio.ensure_future(_run(job))
        try:
            await _current["task"]
        except asyncio.CancelledError:
            if not _current["task"].done():   # the queue itself is being cancelled (the studio stops)
                raise
        except Exception as e:  # noqa: BLE001 - see above
            console.trace(f"job {job.id} {job.kind}: queue")
            if job.status == "running":
                job.status, job.phase, job.error = "error", "done", error_text(e)
                job.finished = time.time()
        finally:
            if job.status == "running":   # cancelled before its own handlers ran
                job.status, job.phase, job.finished = "cancelled", "done", time.time()
            _current["id"] = _current["task"] = None
            journal.record(job)   # what happened, kept across restarts; never raises
            try:
                _prune()
            except Exception:  # noqa: BLE001 - housekeeping only
                pass
