"""The studio's journal: every job that ran, kept across restarts, so a person back in the morning sees what happened.

data/journal.jsonl, one JSON line per ended job, appended by the queue (jobs.worker: one call, `record`). Past
MAX_BYTES it becomes journal.1.jsonl (the one before it goes), so the two files are all there ever is. A line holds
ids, the project's name, the kind, times, counts and the error - no prompts and no other words of the user's.

data/journal_state.json is «since the last visit»: `present` - the user's last input in the page (lib/journal.ts, at
most once a minute), `seen` - up to when they know what happened. While they are here `seen` follows them; when they
come back after AWAY and something happened meanwhile it stays where it was (`held`) until they open the journal or
hide the home's card."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter

from . import config, console, fsio, projects, shelf

MAX_BYTES = 400_000   # about 1500 jobs a file
AWAY = 20 * 60        # no input for this long: the next one is a return
LIMIT = 500           # events the panel gets
QUIET = ("translate", "describe", "graph-llm", "lyrics")   # small helpers: no news unless they failed
STOPS_THAT_WAIT = ("script", "frames")   # «Сделать ролик» on the canvas waits for the user at these (graph_make)


def _file(old: bool = False) -> Path:
    return config.DATA_DIR / ("journal.1.jsonl" if old else "journal.jsonl")


def _state_file() -> Path:
    return config.DATA_DIR / "journal_state.json"


# ---------- writing ----------

def _name_of(pid: str) -> str:
    try:
        return str(projects.load(pid).get("name") or "")[:120]
    except Exception:  # noqa: BLE001 - deleted meanwhile: the line says it without a name
        return ""


def entry(job: Any) -> Optional[dict]:
    """A job as a journal line; None for one that never ran."""
    if job.status not in ("done", "error", "cancelled") or not job.started:
        return None
    p, pr = job.params or {}, job.progress or {}
    r = job.result if isinstance(job.result, dict) else {}
    pid = r.get("project") or p.get("project") or ""
    status = "stopped" if job.status == "cancelled" else job.status
    error, waits, scenes, videos = job.error or "", "", 0, 0
    if job.kind in ("render", "autopilot"):
        scenes = sum(1 for x in pr.get("scenes") or [] if x.get("status") == "done")
        if r.get("paused"):
            waits = "paused"
        elif status == "done" and (r.get("complete") or r.get("failed")):   # a video without the scenes that could not be shot is a video
            videos = 1
        elif status == "done" and r.get("complete") is False:
            status = "stopped"   # «Остановить после текущей сцены»
    elif job.kind == "take":
        scenes = 1 if status == "done" and r.get("cached") is False else 0
    elif job.kind == "graph":
        rows = [x for x in (pr.get("nodes") or {}).values() if isinstance(x, dict)]
        scenes = sum(1 for x in rows if x.get("type") == "scene" and x.get("status") == "done")
        videos = int(status == "done" and any(x.get("type") == "output" and x.get("status") == "done" for x in rows))
        if (where := r.get("stopped")) in STOPS_THAT_WAIT:
            waits = where
        elif where:
            status = "stopped"
    elif job.kind == "scene":
        scenes = int(status == "done")
    if status == "done" and job.kind in ("graph", "graph-llm"):   # a branch that failed stops only itself
        failed = [str(x.get("error") or "") for x in (pr.get("nodes") or {}).values() if isinstance(x, dict) and x.get("status") == "error"]
        if failed:
            status, error = "error", failed[0]
    node = p.get("node") or next(iter(p.get("targets") or p.get("ids") or []), "")
    out = {"id": job.id, "t": round(job.finished or time.time(), 1), "kind": job.kind, "status": status,
           "took": max(0, round((job.finished or time.time()) - job.started, 1)),
           "pid": pid, "name": _name_of(pid) if pid else "", "scenes": scenes, "videos": videos, "waits": waits,
           "error": str(error)[:500], "node": node, "actor": p.get("actor") or "", "item": p.get("item") or "",
           "scene": p["scene"] if isinstance(p.get("scene"), int) else None}
    return {k: v for k, v in out.items() if v not in ("", None) and not (k in ("scenes", "videos") and not v)}


def record(job: Any) -> None:
    """The queue's one call: a job ended. Never raises - a journal that cannot be written must not cost a shoot."""
    try:
        if not (e := entry(job)):
            return
        line = json.dumps(e, ensure_ascii=False) + "\n"
        with fsio.lock("journal"):
            f = _file()
            if f.exists() and f.stat().st_size + len(line.encode("utf-8")) > MAX_BYTES:
                fsio.replace(f, _file(old=True))
            with open(f, "a", encoding="utf-8", newline="\n") as out:
                out.write(line)
    except Exception:  # noqa: BLE001
        try:
            console.trace("journal")
        except Exception:  # noqa: BLE001
            pass


# ---------- reading ----------

def events(after: float = 0.0) -> list[dict]:
    """The lines of both files, newest first. A torn or foreign line (a power cut mid-write) is skipped."""
    out: list[dict] = []
    for f in (_file(old=True), _file()):
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            try:
                e = json.loads(line)
                if isinstance(e, dict) and float(e["t"]) > after and e.get("status") in ("done", "error", "stopped"):
                    out.append(e)
            except (ValueError, KeyError, TypeError):
                continue
    out.sort(key=lambda e: e["t"], reverse=True)
    return out


def _decorate(xs: list[dict]) -> list[dict]:
    """Each with its project's present name and whether it is still there to open (a trashed one is)."""
    seen: dict[str, tuple[bool, str]] = {}
    out = []
    for e in xs:
        pid = e.get("pid")
        if pid and pid not in seen:
            try:
                seen[pid] = (True, str(projects.load(pid).get("name") or ""))
            except projects.NotFound:
                seen[pid] = (False, "")
        here, name = seen.get(pid, (False, ""))
        out.append({**e, "exists": here, "name": name or e.get("name", "")} if pid else e)
    return out


def _news(xs: list[dict]) -> list[dict]:
    return [e for e in xs if e["status"] == "error" or e.get("waits") or e.get("scenes") or e.get("videos")
            or (e["status"] == "done" and e.get("kind") not in QUIET)]


def _waiting(news: list[dict]) -> list[dict]:
    """What waits for the user now: an autopilot's question in a running job, and the stops since the last visit
    that are still where the job left them."""
    from . import jobs   # not at the top: jobs imports this module
    out, taken = [], set()
    for j in list(jobs.JOBS.values()):
        ask = j.progress.get("ask") if j.status == "running" else None
        pid = j.params.get("project")
        if ask and pid:
            out.append({"pid": pid, "name": _name_of(pid), "why": "ask", "kind": j.kind})
            taken.add(pid)
    for e in news:
        pid = e.get("pid")
        if not (e.get("waits") and pid) or pid in taken:
            continue
        taken.add(pid)   # the newest line of a project says where it stands
        try:
            proj = projects.load(pid)
        except projects.NotFound:
            continue
        if e["waits"] == "paused":
            still = bool((proj.get("autopilot") or {}).get("paused"))
        else:
            still = (proj.get("graph_make") or {}).get("stopped") == e["waits"]
        if still and shelf.decorate([{"id": pid}]):
            out.append({"pid": pid, "name": e.get("name") or "", "why": e["waits"], "kind": e["kind"]})
    return out


def _state() -> dict:
    try:
        x = json.loads(fsio.read_text(_state_file()))
        return {"present": float(x.get("present") or 0), "seen": float(x.get("seen") or 0), "held": bool(x.get("held"))}
    except (OSError, ValueError, TypeError, AttributeError):
        return {"present": 0.0, "seen": 0.0, "held": False}


def here(now: Optional[float] = None) -> None:
    """The user is at the page (an input). See the module's words on `seen` and `held`."""
    now = now or time.time()
    with fsio.lock("journal-state"):
        st = _state()
        if not st["seen"]:
            st.update(seen=now, held=False)
        elif not st["held"]:
            if now - st["present"] >= AWAY and _news(events(st["seen"])):
                st["held"] = True
            else:
                st["seen"] = now
        st["present"] = now
        fsio.write_json(_state_file(), st)


def mark_seen(now: Optional[float] = None) -> None:
    now = now or time.time()
    with fsio.lock("journal-state"):
        fsio.write_json(_state_file(), {"present": now, "seen": now, "held": False})


def since(now: Optional[float] = None) -> dict:
    """«Пока вас не было»: {show, since, videos, scenes, failed, other, busy (seconds the card worked), events, waiting}.
    Nothing to say (the user was here all along, or nothing happened) - show is False."""
    now = now or time.time()
    st = _state()
    away = st["seen"] and (st["held"] or now - st["present"] >= AWAY)
    xs = events(st["seen"]) if away else []
    news = _news(xs)
    waiting = _waiting(news)
    failed = [e for e in news if e["status"] == "error"]
    videos = len({e.get("pid") or e["id"] for e in news if e.get("videos")})
    scenes = sum(e.get("scenes", 0) for e in news)
    # the pictures, voices and texts that were made, beside the videos and scenes
    other = sum(1 for e in news if e["status"] == "done" and not (e.get("videos") or e.get("scenes") or e.get("waits")))
    return {"show": bool(away and (news or waiting)), "since": st["seen"] if away else 0, "videos": videos, "scenes": scenes,
            "other": other, "failed": len(failed), "busy": round(sum(e.get("took", 0) for e in xs)),
            "events": _decorate((failed + [e for e in news if e["status"] != "error" and (e.get("videos") or e.get("scenes"))])[:5]),
            "waiting": waiting if away else []}


# ---------- the page's endpoints ----------

router = APIRouter()


@router.get("/api/journal")
def journal_list():
    return {"events": _decorate(events()[:LIMIT])}


@router.get("/api/journal/since")
def journal_since():
    return since()


@router.post("/api/journal/here")
def journal_here():
    here()
    return {"ok": True}


@router.post("/api/journal/seen")
def journal_seen():
    mark_seen()
    return {"ok": True}
