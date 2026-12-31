"""«Сделать ролик» of the canvas: one press takes the whole graph to the finished video - the writers' LLM nodes, their
«Развернуть в сцены», the pictures the scenes start from, the scenes and the outputs - in one job of the queue ("graph").

What is left is never remembered, it is read from the graph and the caches every time (left): a restart, an edit by
hand, a node run by hand between two presses change nothing here. The project keeps only (`graph_make`): `stops` -
where to stop for the user to look ("script" - after the writers, "frames" - after the pictures; both on), `stopped` -
where the last press ended (for the words beside the button), `kept` - the outdated plans the user chose to shoot as
they are, `errors` - what the writers failed on. A stop ENDS the job, so it does not hold the queue.

What is the user's stays: a writer whose scenes are laid out is written or expanded again only by an answer
(`plan` = "redo"), and then «keep»: the nodes changed by hand are left as they are."""
from __future__ import annotations

import asyncio
import time
from typing import Optional

from . import graph, graph_beat, i18n, jobs, projects, timings
from .engine.comfy import EngineError

STOPS = ("script", "frames")
WRITERS = ("writer", "clip_writer", "pool_writer", "screenplay")


def memory(proj: dict) -> dict:
    m = proj.get("graph_make")
    return m if isinstance(m, dict) else {}


def stops_of(proj: dict) -> dict[str, bool]:
    own = memory(proj).get("stops") or {}
    return {k: own.get(k) is not False for k in STOPS}


def _note(pid: str, **kv) -> None:
    def put(proj: dict) -> None:
        proj["graph_make"] = {**memory(proj), **kv}
    projects.update(pid, put)


def set_stops(pid: str, values: dict) -> None:
    _note(pid, stops={**stops_of(projects.load(pid)), **{k: bool(v) for k, v in values.items() if k in STOPS and v is not None}})


def name_of(n: dict) -> str:
    return str(n["data"].get("title") or "").strip() or graph.type_title(n["type"])


# ---------------------------------------------------------------------------------------------------------------
# what is left
# ---------------------------------------------------------------------------------------------------------------
def llm_sig(c: graph.Ctx, n: dict) -> str:
    """What a writer or a hero node is made from: an error of it is shown while this is the same."""
    if n["type"] == "writer":
        return graph.writer_sig(c, n)
    if n["type"] == "clip_writer":
        return graph.clip_writer_sig(c, n)
    if n["type"] == "pool_writer":
        return graph_beat.sig(c, n)
    if n["type"] == "screenplay":
        idea, heroes, _, bible = graph.screenplay_inputs(c, n)
        return graph._sha(idea, bible, [[h["data"].get(k) for k in ("title", "en", "actor")] for h in heroes])
    return graph._sha([n["data"].get(k) for k in ("photo", "ru", "en", "kind")])


def _choice(c: graph.Ctx, w: dict) -> str:
    """The outdated plan the user chose to shoot as it is: another idea or another plan since - asked again."""
    return f"{llm_sig(c, w)}:{graph.plan_sig(w)}"


def _has_input(c: graph.Ctx, w: dict) -> bool:
    """A writer nobody started yet has something to write from (an empty one put aside on a canvas is not a step)."""
    t, d = w["type"], w["data"]
    if d.get("plan") or d.get("pool") or (t == "screenplay" and (d.get("text") or "").strip()):
        return True
    if t == "writer":
        return bool(graph.writer_inputs(c, w)[0])
    if t == "screenplay":
        return bool(graph.screenplay_inputs(c, w)[0])
    s = next((c.by[x]["data"].get("song") for x, _ in c.inputs(w["id"], "song") if x in c.by), None)
    return bool(s)


def _apart(c: graph.Ctx, w: dict, state: str, scenes: list[dict]) -> str:
    """A writer with no scenes of its own on a canvas whose outputs have scenes (`scenes`) already: "skip" - it is no step,
    "write" - a new writer beside the others, "ask" - it is not known whose scenes these are, so nothing is written or
    laid out before the user says so.
    skip: nothing to write from, or laid out and not changed since - the user took its scenes out, or a template brought
    them without their `from`. write: never written, and every scene here is another writer's. ask: all the rest - a
    template's writer without its plan, an older project (no `laid`), a copied writer with another idea."""
    d = w["data"]
    if not _has_input(c, w) or (d.get("laid") == graph.plan_sig(w) and state == "ready"):
        return "skip"
    ids = {n["id"] for n in c.g["nodes"] if n["type"] in WRITERS}
    written = d.get("laid") or d.get("plan") or d.get("pool") or (w["type"] == "screenplay" and (d.get("text") or "").strip())
    return "write" if not written and all(s["data"].get("from") in ids and not s["data"].get("detached") for s in scenes) else "ask"


def left(proj: dict, g: dict, quality: Optional[str] = None) -> dict:
    return look(proj, g, quality)[1]


def look(proj: dict, g: dict, quality: Optional[str] = None) -> tuple[graph.Ctx, dict]:
    """What «Сделать ролик» has to do here:
    pics - the pictures a writer's hero waits for; words - heroes in Russian words to put into English; describe -
    heroes to describe by their photo; write - the writers; expand - the writers to lay out (the written ones too);
    ask - what the user decides: the laid-out writers whose plan is older than the idea ("stale") or newer than the scenes
    ("newer"), and those whose scenes are not on this canvas while it has others ("apart", _apart): [{id, title, why,
    write: the answer «заново» writes it first}]; frames - the pictures to draw before any scene, cams - the scenes whose first frame is drawn by
    their camera; next - script | frames | shoot | done | none (no output and no writer)."""
    c = graph.Ctx(proj, g, quality)
    arts = graph.evaluate(c)
    outs = graph.outputs_of(g)
    need = graph.ancestors(c, outs)
    kept = memory(proj).get("kept") or {}
    r: dict = {"pics": [], "words": [], "describe": [], "write": [], "expand": [], "ask": [], "frames": [], "cams": []}
    own: dict[str, list[dict]] = {}
    for n in g["nodes"]:
        if n["data"].get("from") and not n["data"].get("detached"):
            own.setdefault(n["data"]["from"], []).append(n)
    scenes = [c.by[x] for x in need if c.by[x]["type"] == "scene"]

    def ask(w: dict, why: str, write: bool) -> None:
        if kept.get(w["id"]) != _choice(c, w):
            r["ask"].append({"id": w["id"], "title": name_of(w), "why": why, "write": write})
    for w in (n for n in g["nodes"] if n["type"] in WRITERS):
        wid, mine, state = w["id"], own.get(w["id"], []), arts[w["id"]].state
        mark, now = w["data"].get("laid"), graph.plan_sig(w)
        fed = any(n["id"] in need for n in mine)
        if any(n["type"] in ("scene", "prompt") for n in mine):   # laid out
            if not fed:
                continue   # its scenes go into no output
            why = "stale" if state == "stale" else "newer" if mark and mark != now and state != "empty" else None
            if why:
                ask(w, why, why == "stale")
            continue
        if scenes and (what := _apart(c, w, state, scenes)) != "write":
            if what == "ask":
                ask(w, "apart", state != "ready")
            continue
        if state == "stale" and w["type"] == "pool_writer":   # a pool may be edited by hand in its panel: never rewritten unasked
            if kept.get(wid) != _choice(c, w):
                ask(w, "stale", True)
                continue
        elif state in ("empty", "stale"):
            r["write"].append(wid)
        r["expand"].append(wid)
    _heroes(c, g, r)
    unmade = {x for x in need if c.by[x]["type"] in graph.MAKES and c.by[x]["type"] != "picture" and arts[x].state != "ready"}
    for x in (n["id"] for n in g["nodes"] if n["id"] in need):
        a, t = arts[x], c.by[x]["type"]
        if t == "picture" and a.state in ("todo", "wait") and not graph.ancestors(c, [x]) & unmade:
            r["frames"].append(x)
        elif t == "scene" and a.state == "todo" and a.cam and not a.cam["path"].exists() and not (graph.ancestors(c, [x]) - {x}) & unmade:
            r["cams"].append(x)
    if r["write"] or r["expand"]:
        r["next"] = "script"
    elif not outs:
        r["next"] = "ask" if r["ask"] else "none"
    elif r["frames"] or r["cams"]:
        r["next"] = "frames"
    else:
        r["next"] = "done" if all(arts[x].state == "ready" for x in outs) else "shoot"
    return c, r


def _heroes(c: graph.Ctx, g: dict, r: dict) -> None:
    """The heroes the writers to run wait for: a dressed picture to draw, a photo to describe, Russian words to translate.
    A clip writer reads the hero's photo itself and a pool writer's hero is a preset: neither needs a description."""
    for k in ("pics", "words", "describe"):
        r[k] = []
    from . import graph_build
    words = set(graph_build.words_of(g))
    for wid in dict.fromkeys(r["write"] + r["expand"]):
        w = c.by[wid]
        for h in (c.by[s] for s, _ in c.inputs(wid, "cast") if s in c.by):
            src = h["data"].get("wired")
            if src and w["type"] != "pool_writer" and src not in r["pics"] and c.by.get(src, {}).get("type") == "picture" \
                    and graph.evaluate_node(c, src).state in ("todo", "wait"):
                r["pics"].append(src)
            if wid not in r["write"] or w["type"] == "pool_writer" or (h["data"].get("en") or "").strip():
                continue
            if h["id"] in words:
                if h["id"] not in r["words"]:
                    r["words"].append(h["id"])
            elif w["type"] != "clip_writer" and (src or h["data"].get("photo")) and h["id"] not in r["describe"]:
                r["describe"].append(h["id"])


def redo(c: graph.Ctx, r: dict) -> None:
    """The answer «заново» to what `left` asked: an outdated or missing plan is written and laid out, a good one only laid out."""
    for a in r["ask"]:
        if a["write"]:
            r["write"].append(a["id"])
        r["expand"].append(a["id"])
    if r["ask"]:
        r["ask"], r["next"] = [], "script"
        _heroes(c, c.g, r)


def llm_nodes(r: dict) -> list[str]:
    """The nodes the writer model works on, in the order of the work."""
    return r["words"] + r["describe"] + r["write"]


def llm_seconds(c: graph.Ctx, nodes: list[dict], model: str) -> float:
    """How long «Написать» of these LLM nodes takes: one model load for all. `model` - its name (timings.py)."""
    n_writers = sum(1 for n in nodes if n["type"] in ("writer", "screenplay"))
    # a clip writer writes every scene of the piece (~ one per 4 s of it), as the button's «сценарий» stage
    clip_s, n_clip = 0.0, 0
    for n in nodes:
        if n["type"] == "clip_writer":
            s = graph.clip_writer_inputs(c, n)[0]
            k = max(1, round(((graph.evaluate_node(c, s["id"]).seconds if s else 0) or 60) / 4))
            clip_s, n_clip = clip_s + timings.writer_seconds(model, k, 10 + 4 * k), n_clip + 1
    return 15 + 25 * (len(nodes) - n_writers - n_clip) + 40 * n_writers + clip_s


def ahead(c: graph.Ctx, r: dict, stops: dict, shoot_seconds: float, model: str = "") -> Optional[int]:
    """Seconds up to where the next press ends (a stop or the video); None - not known: the scenes are not written yet."""
    from . import frames
    if r["next"] == "script":
        if not stops["script"]:
            return None
        ids = llm_nodes(r)
        return round((llm_seconds(c, [c.by[i] for i in ids], model) if ids else 0) + 30 * len(r["pics"]))
    if r["next"] == "frames" and stops["frames"]:
        return round(30 * len(r["frames"]) + (frames.estimate(len(r["cams"])) if r["cams"] else 0))
    return round(shoot_seconds) if r["next"] in ("frames", "shoot") else 0


def status(proj: dict, g: dict, quality: Optional[str], shoot_seconds: float) -> dict:
    """For the button: {next, stops, stopped, ask, seconds, write, expand, frames}."""
    c, r = look(proj, g, quality)
    model = ""
    if any(n["type"] == "clip_writer" and n["id"] in r["write"] for n in g["nodes"]):   # its time is this model's own
        from .llm import client as llm
        try:
            model = llm.find(None).name
        except llm.LLMError:
            pass
    stops = stops_of(proj)
    return {"next": r["next"], "stops": stops, "stopped": memory(proj).get("stopped"), "ask": r["ask"],
            "seconds": ahead(c, r, stops, shoot_seconds, model), "write": len(r["write"]), "expand": len(r["expand"]),
            "frames": len(r["frames"]) + len(r["cams"])}


def put_errors(proj: dict, g: dict, nodes: dict) -> None:
    """What the writers failed on in the last press, on their nodes in the canvas' state until something they are made from changes."""
    errs = memory(proj).get("errors") or {}
    if not errs:
        return
    c = graph.Ctx(proj, g)
    for nid, e in errs.items():
        if nid in nodes and nodes[nid]["state"] in ("empty", "stale", "ready") and e.get("sig") == llm_sig(c, c.by[nid]):
            if nodes[nid]["state"] != "ready" or e.get("expand"):
                nodes[nid].update(state="error", error=e.get("error"))


def ask_text(ask: list[dict]) -> str:
    out = []
    for why in ("stale", "newer", "apart"):
        if not (names := ", ".join(f"«{a['title']}»" for a in ask if a["why"] == why)):
            continue
        out.append({"stale": lambda: i18n.L(f"Сценарий написан по прежним данным: {names}. Перепишите его или снимайте как есть",
                                            f"The script was written from the earlier inputs: {names}. Rewrite it or shoot it as it is"),
                    "newer": lambda: i18n.L(f"Сценарий новее сцен на холсте: {names}. Разверните его заново или снимайте как есть",
                                            f"The script is newer than the scenes on the canvas: {names}. Expand it again or shoot it as it is"),
                    "apart": lambda: i18n.L(f"На холсте уже есть сцены, но не от этого сценариста: {names}. Добавьте его сцены или снимайте как есть",
                                            f"The canvas has scenes already, but not this writer's: {names}. Add its scenes or shoot it as it is")}[why]())
    return ". ".join(out)


# ---------------------------------------------------------------------------------------------------------------
# the job
# ---------------------------------------------------------------------------------------------------------------
async def make(job: jobs.Job, pid: str, quality: Optional[str], model: Optional[str], plan: str = "ask") -> dict:
    """The queue's job of «Сделать ролик» / «Продолжить». `plan` - the answer about the outdated plans: "ask" - none was
    given (the job ends with the question if one appeared meanwhile), "redo", "keep"."""
    prog, t0 = job.progress, time.time()

    def step(name: str) -> None:
        prog["make"], prog["spent"] = name, round(time.time() - t0)

    def now() -> tuple[graph.Ctx, dict]:
        return look(projects.load(pid), graph.load(pid), quality)

    def stop(where: str) -> dict:
        _note(pid, stopped=where)
        prog["stage"] = "stopped"
        return {"stopped": where, "seconds": round(time.time() - t0, 1)}
    _note(pid, stopped=None, errors={})
    try:
        c, r = now()
        if r["ask"] and plan == "keep":
            kept = {**(memory(c.proj).get("kept") or {}), **{a["id"]: _choice(c, c.by[a["id"]]) for a in r["ask"]}}
            _note(pid, kept=kept)
            c, r = now()
        elif r["ask"] and plan == "redo":
            redo(c, r)
        if r["ask"]:
            raise EngineError(ask_text(r["ask"]))
        if r["next"] == "script":
            step("script")
            await _script(job, pid, quality, model, r)
            prog["rev"] = graph.load(pid).get("rev", 0)   # the page reads the new nodes while the job goes on
            c, r = now()
            if job.stop_after:
                return stop("hand")
            if stops_of(projects.load(pid))["script"] and r["next"] != "done":
                return stop("script")
        if (r["frames"] or r["cams"]) and stops_of(projects.load(pid))["frames"]:
            step("frames")
            await _frames(job, pid, quality, r["frames"])
            c, r = now()
            if job.stop_after:
                return stop("hand")
            if r["next"] != "done" and stops_of(projects.load(pid))["frames"]:
                return stop("frames")
        step("shoot")
        res = await graph.run(job, pid, None, quality)
        return stop("hand") if job.stop_after else res
    except asyncio.CancelledError:
        _note(pid, stopped="cancel")
        raise
    except Exception:
        _note(pid, stopped="error")
        raise


async def _script(job: jobs.Job, pid: str, quality: Optional[str], model: Optional[str], r: dict) -> None:
    """The writers' part: the pictures their heroes wait for, the heroes, the writers (one model load, down again after:
    llm.session), then every written one laid out. A writer that failed does not hold the others; the job then ends."""
    from . import graph_build
    failed: dict[str, dict] = {}
    if r["pics"]:
        await graph.run(job, pid, r["pics"], quality)

    def collect() -> None:
        for k, v in (job.progress.get("nodes") or {}).items():
            if v.get("status") == "error":
                failed.setdefault(k, {"error": v.get("error") or ""})

    async def ask_llm(ids: list[str], action: str) -> None:
        job.phase = "llm"
        await graph.run_llm(job, pid, ids, _model(model), action, "keep")
        collect()

    async def texts() -> None:
        if r["words"]:
            job.phase = "llm"
            await graph_build.translate_heroes(job, pid, r["words"], _model(model))
            collect()
        if r["describe"] or r["write"]:
            await ask_llm(r["describe"] + r["write"], "write")
    try:
        if r["words"] and not any(n["type"] == "clip_writer" and n["id"] in r["write"] for n in graph.load(pid)["nodes"]):
            from .llm import client as llm
            async with llm.session(_model(model)):   # the translation and the script: one model load
                await texts()
        else:   # a clip writer reads the song's words first (Demucs, Whisper): not beside the writer model
            await texts()
        for wid in r["expand"]:
            if wid in failed:
                continue
            if (graph.node(graph.load(pid), wid) or {}).get("type") == "screenplay" and graph.screenplay_missing(pid, wid) and _can_write(model):
                await ask_llm([wid], "expand")   # Russian places and actions: translated, then laid out
                continue
            try:
                kept = graph.expand(pid, wid, "keep").get("kept") or []
            except ValueError as e:   # nothing to lay out, a hero's picture is missing: said on the writer
                failed[wid] = {"error": str(e), "expand": True}
                continue
            if kept:
                job.progress.setdefault("notes", []).append(i18n.L("Ваши правки оставлены: ", "Your edits are kept: ") + ", ".join(kept))
    finally:
        if failed:
            c = graph.Ctx(projects.load(pid), graph.load(pid))
            _note(pid, errors={k: {**v, "sig": llm_sig(c, c.by[k])} for k, v in failed.items() if k in c.by})
    if failed:
        g = graph.load(pid)
        raise EngineError(i18n.L("Сценарий не готов: ", "The script is not ready: ") + "; ".join(
            f"«{name_of(n)}»: {v['error']}" for k, v in failed.items() if (n := graph.node(g, k))))


def _model(model: Optional[str]) -> str:
    from .llm import client as llm
    return model or llm.find(None).id


def _can_write(model: Optional[str]) -> bool:
    from .llm import client as llm
    try:
        return bool(_model(model))
    except llm.LLMError:
        return False


async def _frames(job: jobs.Job, pid: str, quality: Optional[str], pics: list[str]) -> None:
    """The pictures every scene starts from, then the first frames drawn by the scenes' cameras (else drawn right before
    each shot: too late to look at)."""
    if pics:
        await graph.run(job, pid, pics, quality)
    if job.stop_after:
        return
    proj, g = projects.load(pid), graph.load(pid)
    cams = left(proj, g, quality)["cams"]
    if not cams:
        return
    bad = []
    rows = job.progress["nodes"] = {x: {"status": "queued", "type": "scene"} for x in cams}
    job.progress["stage"] = "running"
    for x in cams:
        c = graph.Ctx(proj, g, quality)
        a = graph.evaluate_node(c, x)
        if not a.cam or a.cam["path"].exists():   # two scenes of one frame
            continue
        rows[x]["status"] = "running"
        try:
            await graph._draw_cam(job, c, a.cam, name_of(c.by[x]))
            rows[x]["status"] = "queued"   # its frame is there, the scene is still to shoot
        except Exception as e:  # noqa: BLE001 - said on the scene; the other frames go on
            rows[x].update(status="error", error=str(e))
            bad.append((x, a.key, str(e)))
        if job.stop_after:
            break
    job.progress.pop("message", None)
    if bad:
        def put(p: dict) -> None:
            last = p.get("graph_last") or {}
            p["graph_last"] = {**last, "errors": {**(last.get("errors") or {}), **{x: {"key": k, "error": e} for x, k, e in bad}}}
        projects.update(pid, put)
        raise EngineError(i18n.L("Кадры не нарисованы: ", "The frames were not drawn: ") + "; ".join(
            f"«{name_of(n)}»: {e}" for x, _, e in bad if (n := graph.node(g, x))))
