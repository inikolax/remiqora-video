"""«Выпуск»: a finished video's files and words, ready to post. Any video: a
storyboard's or a clip's newest render, a canvas's newest output (or one «Выход», ?node=). The studio uploads nothing.

What is made lives in projects/<id>/release/ (release.json + cover.png, phone.mp4, loud.mp4) and remembers the source
video it was made from (name, size, time): when the video changes it is shown as stale, with the reason. Opening the
screen writes nothing. Not in out/: a canvas takes the newest mp4 there as its video.

The cover, the phone copy and the loudness are the beat clip's own tools (post.py), the word filter is looks.clean_text.
ffmpeg works on the CPU in a thread of its own, not in the GPU queue (a shoot there would hold a 20 s job for an hour);
the writer's «Предложить» is a queue job like every LLM call."""
from __future__ import annotations

import json
import random
import re
import threading
import time
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from . import children, config, fsio, graph, i18n, jobs, looks, post, projects, song
from .engine.comfy import EngineError
from .llm import client as llm

router = APIRouter()

MAX_SECONDS = 20 * 60          # ffmpeg work is refused for a longer video (the phone copy is two passes of x264 slow)
PHONE_MB = 30.0                # the default size of the phone copy (a messenger's usual comfort)
PHONE_S, LOUD_S = 0.6, 0.06    # seconds of work per second of video, for the price on the button
WRITER_S = 40                  # the writer: model load and one short answer
LIMITS = {"title": 150, "description": 2000, "hashtags": 500}
FIELDS = tuple(LIMITS)

_running: dict[tuple[str, str], float] = {}   # (project, "phone" | "loud") -> started
_errors: dict[tuple[str, str], str] = {}
_probes: dict[tuple[str, str], dict] = {}     # (path, sig) -> ffprobe's answer
_loudness: dict[tuple[str, str], dict] = {}   # (path, sig) -> the measured sound
_guard = threading.Lock()


# ---------- the project and its finished video ----------
def _project(pid: str) -> dict:
    try:
        return projects.load(pid)
    except projects.NotFound as e:
        raise HTTPException(404, i18n.L("Проект не найден", "Project not found")) from e


def sig_of(p: Path) -> str:
    st = p.stat()
    return f"{st.st_size}-{st.st_mtime_ns}"


def _url_path(url: str) -> Optional[tuple[str, str]]:
    m = re.match(r"^/api/projects/([a-z0-9-]+)/files/(.+)$", url or "")
    return (m.group(1), m.group(2)) if m else None


def source_of(proj: dict, node: Optional[str] = None) -> Optional[dict]:
    """The finished video this screen releases: {path, file (its name inside the project), url, sig} or None.
    A canvas with ?node= - that «Выход»'s video when it is ready."""
    pid = proj["id"]
    folder = projects.folder(pid)
    owner, name = pid, None
    if proj.get("type") == "graph":
        if node:
            g = graph.load(pid)
            n = graph.node(g, node)
            if not n or n["type"] != "output":
                raise HTTPException(404, i18n.L("Нет такого узла «Выход»", "No such «Output» node"))
            c = graph.Ctx(proj, g)
            a = graph.evaluate_node(c, node)
            if a.path and a.state in ("ready", "todo") and fsio.ready(a.path):   # todo: only its phone copy or cover is missing
                rel = graph.rel_path(folder, a.path) or ""
                if rel.startswith("@"):   # a shot in the cache of the storyboard the canvas came from
                    owner, _, name = rel[1:].partition("/")
                elif rel and not rel.startswith("/"):
                    name = rel
        elif (u := _url_path(projects._graph_video(pid, folder) or "")):
            owner, name = u
    elif (u := _url_path(projects._video_url(proj) or "")):
        owner, name = u
    if not name:
        return None
    path = projects.folder(owner) / name
    if not fsio.ready(path):
        return None
    return {"path": path, "file": name, "url": f"/api/projects/{owner}/files/{name}", "sig": sig_of(path)}


def probe(src: dict) -> dict:
    """{width, height, fps, seconds, hdr, audio} of the source, asked once per version of the file."""
    key = (str(src["path"]), src["sig"])
    if key in _probes:
        return _probes[key]
    out = {"width": 0, "height": 0, "fps": 0, "seconds": 0.0, "hdr": False, "audio": False, "codec": ""}
    try:
        r = children.run([config.FFPROBE, "-v", "error", "-show_entries",
                          "stream=codec_type,codec_name,width,height,r_frame_rate,color_transfer:format=duration", "-of", "json", str(src["path"])],
                         capture_output=True, text=True, creationflags=post.NO_WINDOW, timeout=60)
        d = json.loads(r.stdout or "{}")
        out["seconds"] = round(float((d.get("format") or {}).get("duration") or 0), 2)
        for s in d.get("streams") or []:
            if s.get("codec_type") == "audio":
                out["audio"] = True
            elif s.get("codec_type") == "video" and not out["width"]:
                num, _, den = str(s.get("r_frame_rate") or "0").partition("/")
                out.update(codec=s.get("codec_name") or "", width=int(s.get("width") or 0), height=int(s.get("height") or 0),
                           fps=round(float(num) / float(den or 1), 2), hdr=s.get("color_transfer") in ("smpte2084", "arib-std-b67"))
    except Exception:   # an unreadable file: zeros, and the actions say why when pressed
        return out
    _probes[key] = out
    return out


def _require(proj: dict, node: Optional[str], heavy: bool = False) -> dict:
    src = source_of(proj, node)
    if not src:
        raise HTTPException(400, i18n.L("Готового ролика ещё нет", "There is no finished video yet"))
    if heavy and probe(src)["seconds"] > MAX_SECONDS:
        raise HTTPException(400, i18n.L("Ролик длиннее 20 минут: для него это не делается", "The video is longer than 20 minutes: this is not made for it"))
    return src


# ---------- what was made ----------
def release_dir(pid: str) -> Path:
    return projects.folder(pid) / "release"


def stored(pid: str) -> dict:
    try:
        d = json.loads(fsio.read_text(release_dir(pid) / "release.json"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def keep(pid: str, fn) -> dict:
    """Read release.json, change it with fn(data), save it, under the project's release lock."""
    with fsio.lock("release:" + pid):
        d = stored(pid)
        fn(d)
        release_dir(pid).mkdir(exist_ok=True)
        fsio.write_json(release_dir(pid) / "release.json", d)
        return d


def _stale(item: dict, src: Optional[dict]) -> Optional[dict]:
    """Why a made thing no longer belongs to the video: gone, another file is the finished one now, or the same file
    was made again. None - it is fresh."""
    if src is None:
        return {"reason": "gone", "file": item.get("source_file")}
    if item.get("source") == src["sig"] and item.get("source_file") == src["file"]:
        return None
    return {"reason": "other" if item.get("source_file") != src["file"] else "remade", "file": item.get("source_file")}


def _stamp(src: Optional[dict]) -> dict:
    return {"source": src["sig"] if src else None, "source_file": src["file"] if src else None, "made": time.time()}


def _made(pid: str, item: Optional[dict], name: str, src: Optional[dict]) -> Optional[dict]:
    f = release_dir(pid) / name
    if not item or not fsio.ready(f):
        return None
    return {**{k: v for k, v in item.items() if k not in ("source", "source_file")}, "stale": _stale(item, src),
            "url": f"/api/projects/{pid}/files/release/{name}?v={sig_of(f)}", "size_mb": round(f.stat().st_size / 1e6, 2)}


# ---------- the canvas's own publication panel and the beats ----------
def _outputs(proj: dict, node: Optional[str]) -> list[dict]:
    if proj.get("type") != "graph":
        return []
    ns = graph.load(proj["id"])["nodes"]
    return [n for n in ns if n["type"] == "output" and (not node or n["id"] == node)]


def _node_text(proj: dict, node: Optional[str]) -> str:
    """The text an «Выход» already keeps for the post (the beat clip's panel): the screen starts from it."""
    return next((t for n in _outputs(proj, node) if (t := str(n["data"].get("publish") or "").strip())), "")


def marks(proj: dict, src: dict) -> list[dict]:
    """Moments worth a cover, when the video's beats are known: [{at, kind}] in the video's seconds. A beat montage's
    drop and the shots after it; a clip's song parts (drop, chorus-like «groove») inside the clip's piece."""
    out: list[dict] = []
    dur = probe(src)["seconds"]
    try:
        if proj.get("type") == "graph":
            c = graph.Ctx(proj, graph.load(proj["id"]))
            for nid, n in c.by.items():
                if n["type"] != "beat_montage":
                    continue
                a = graph.evaluate_node(c, nid)
                if not a.path:
                    continue
                meta = json.loads(a.path.with_suffix(".json").read_text(encoding="utf-8"))
                drop = float(meta["drop"])
                out.append({"at": drop + 0.1, "kind": "drop"})
                out += [{"at": float(s["t0"]) + 0.15, "kind": "beat"} for s in meta.get("edl") or [] if float(s["t0"]) > drop + 0.5][:3]
                break
        else:
            clip = (proj.get("plan") or {}).get("clip") or {}
            if clip.get("song"):
                a = json.loads((song.folder(clip["song"]) / "analysis.json").read_text(encoding="utf-8"))
                t0, t1 = float(clip.get("from") or 0), float(clip.get("to") or 0) or 1e9
                for s in a.get("sections") or []:
                    at = float(s["start"]) - t0
                    if t0 <= float(s["start"]) < t1 and s.get("kind") in ("drop", "groove"):
                        out.append({"at": at + 0.15, "kind": "drop" if s["kind"] == "drop" else "part"})
    except Exception:   # a sidecar or an analysis that is gone or unreadable: no hints, the slider still works
        return []
    return [{"at": round(m["at"], 2), "kind": m["kind"]} for m in out if 0 <= m["at"] < dur][:4]


def _even(dur: float, have: list[dict]) -> list[dict]:
    """The hints filled up to six with moments spread over the video."""
    out = list(have)
    for k in (0.08, 0.25, 0.42, 0.58, 0.75, 0.92):
        at = round(dur * k, 2)
        if len(out) < 6 and all(abs(at - m["at"]) > max(0.4, dur * 0.05) for m in out):
            out.append({"at": at, "kind": "even"})
    return sorted(out, key=lambda m: m["at"])


# ---------- the view ----------
def view(pid: str, node: Optional[str] = None) -> dict:
    proj = _project(pid)
    src = source_of(proj, node)
    d = stored(pid)
    info = probe(src) if src else None
    video = None
    if src:
        video = {"url": f"{src['url']}?v={src['sig']}", "file": src["file"], "sig": src["sig"], **info,
                 "size_mb": round(src["path"].stat().st_size / 1e6, 2)}

    c = d.get("copy") or {}
    copy = {k: str(c.get(k) or "") for k in FIELDS}
    from_node = False
    if not c and (t := _node_text(proj, node)):
        copy["description"], from_node = t, True
    filled = any(copy.values())
    copy.update(from_node=from_node, stale=_stale(c, src) if c and filled and c.get("source") else None, suggestion=d.get("suggestion"))

    loud = _made(pid, d.get("loud"), "loud.mp4", src)
    phone = _made(pid, d.get("phone"), "phone.mp4", src)
    if phone and not phone["stale"] and phone.get("from") == "original" and loud and not loud["stale"]:
        phone["stale"] = {"reason": "loud", "file": None}   # made before the loudness was evened

    busy: dict = {k: {"since": t} for (p, k), t in list(_running.items()) if p == pid}
    errors: dict = {k: e for (p, k), e in list(_errors.items()) if p == pid}
    mine = [j for j in list(jobs.JOBS.values()) if j.kind == "release" and j.params.get("project") == pid]
    if mine:
        last = max(mine, key=lambda j: j.created)
        if last.status in ("queued", "running"):
            busy["suggest"] = {"since": last.started or last.created, "job": last.id, "queued": last.status == "queued"}
        elif last.status == "error":
            errors["suggest"] = last.error or ""

    dur = info["seconds"] if info else 0
    at_node = None
    for n in _outputs(proj, node):
        if n["data"].get("cover_at") not in (None, ""):
            at_node = n["data"]["cover_at"]
            break
    hints = _even(dur, marks(proj, src)) if src and dur else []
    best = next((m["at"] for m in hints if m["kind"] == "drop"), round(dur / 3, 2))
    return {"id": pid, "kind": "graph" if proj.get("type") == "graph" else "board", "node": node,
            "name": proj.get("name") or i18n.L("Без названия", "Untitled"), "video": video, "copy": copy,
            "cover": _made(pid, d.get("cover"), "cover.png", src), "cover_default": min(float(at_node), dur) if at_node is not None else best,
            "marks": hints, "phone": phone, "loud": loud, "busy": busy, "errors": errors,
            "phone_mb": PHONE_MB, "lufs": post.TRACK_LUFS, "lufs_slack": post.LOUD_SKIP_LU,
            "cost": {"phone": round(dur * PHONE_S + 3), "loud": round(dur * LOUD_S + 2), "suggest": WRITER_S}}


NODE = Query(None, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")


@router.get("/api/projects/{pid}/release")
def get_release(pid: str, node: Optional[str] = NODE):
    return view(pid, node)


# ---------- the words ----------
class Copy(BaseModel):
    title: str = Field("", max_length=LIMITS["title"])
    description: str = Field("", max_length=LIMITS["description"])
    hashtags: str = Field("", max_length=LIMITS["hashtags"])


@router.put("/api/projects/{pid}/release/copy")
def put_copy(pid: str, body: Copy, node: Optional[str] = NODE):
    """The words as typed (the drug-hint filter of the beat clip), stamped with the video they were written for."""
    proj = _project(pid)
    src = source_of(proj, node)
    text = {k: getattr(body, k) for k in FIELDS}
    clean = {k: looks.clean_text(v) for k, v in text.items()}
    removed = clean != text
    keep(pid, lambda d: d.__setitem__("copy", {**clean, **_stamp(src)}))
    return {**view(pid, node), "removed": removed}


@router.delete("/api/projects/{pid}/release/suggestion")
def drop_suggestion(pid: str, node: Optional[str] = NODE):
    _project(pid)
    keep(pid, lambda d: d.pop("suggestion", None))
    return view(pid, node)


SYSTEM = """You write the words for publishing one short video: a title, a description and hashtags. You get a list of facts about the video.

Rules:
- Use ONLY the facts listed. Never invent anything: no names of people or places, no dates, numbers, brands, song titles, artists, awards, links, prices, or claims about how or where it was made that are not in the facts.
- If the facts are few, keep the words short and general rather than adding details.
- "title": up to 70 characters, concrete, about what is seen. No clickbait, no promises, no all-caps.
- "description": one to three short sentences.
- "hashtags": 3 to 8 tags, each one word without spaces, about what the facts say.
- Write everything in Russian."""

SCHEMA = {"type": "object", "properties": {"title": {"type": "string"}, "description": {"type": "string"},
                                           "hashtags": {"type": "array", "items": {"type": "string"}}},
          "required": ["title", "description", "hashtags"], "additionalProperties": False}


def facts(proj: dict) -> str:
    """What the studio really knows about the video, as lines for the writer: never anything of another project."""
    lines: list[str] = []

    def add(label: str, v: object, limit: int = 300) -> None:
        v = " ".join(str(v or "").split())
        if v:
            lines.append(f"{label}: {v[:limit]}")

    plan = proj.get("plan") or {}
    add("Project name", proj.get("name"), 120)
    add("The idea", plan.get("idea") or (proj.get("settings") or {}).get("idea"), 600)
    add("Script title", plan.get("title_ru"), 120)
    clip = plan.get("clip") or {}
    if clip:
        add("A music video for the song", clip.get("name"), 120)
    for s in (plan.get("scenes") or [])[:12]:
        add("Scene", s.get("ru"), 220)
    if proj.get("type") == "graph":
        for n in graph.load(proj["id"])["nodes"]:
            if n["type"] in ("idea", "prompt", "scene"):
                add("Scene" if n["type"] != "idea" else "The idea", n["data"].get("ru") or n["data"].get("text"), 220)
    return "\n".join(lines)[:4000]


def tidy(d: dict) -> dict:
    """The writer's answer within the fields' limits, the hashtags as «#a #b», the drug hints cut."""
    tags: list[str] = []
    for t in d.get("hashtags") or []:
        t = re.sub(r"[^\w]", "", str(t))
        if t and "#" + t not in tags:
            tags.append("#" + t)
    out = {"title": str(d.get("title") or "").strip(), "description": str(d.get("description") or "").strip(), "hashtags": " ".join(tags[:8])}
    return {k: looks.clean_text(v)[:LIMITS[k]] for k, v in out.items()}


def offer(pid: str, words: dict, src: Optional[dict]) -> None:
    """The writer's words: into the fields only when all of them are empty, else beside them for the user to take."""
    def put(d: dict) -> None:
        cur = d.get("copy") or {}
        if not any(cur.get(k) for k in FIELDS) and not _node_text(_project(pid), None):
            d["copy"] = {**words, **_stamp(src)}
            d.pop("suggestion", None)
        else:
            d["suggestion"] = words
    keep(pid, put)


class Suggest(BaseModel):
    model: Optional[str] = None


@router.post("/api/projects/{pid}/release/suggest")
def post_suggest(pid: str, body: Suggest, node: Optional[str] = NODE):
    """«Предложить»: the local writer, only from the button."""
    proj = _project(pid)
    if any(j.kind == "release" and j.params.get("project") == pid and j.status in ("queued", "running") for j in jobs.JOBS.values()):
        raise HTTPException(409, i18n.L("Сценарист уже пишет для этого ролика", "The writer is already writing for this video"))
    said = facts(proj)
    if not said:
        raise HTTPException(400, i18n.L("О ролике пока нечего рассказать: дайте ему название", "There is nothing to tell about the video yet: give it a name"))
    try:
        m = llm.find(body.model)
    except llm.LLMError as e:
        raise HTTPException(400, str(e)) from e

    async def run(job) -> dict:
        llm.use_lang(i18n.text_name())
        async with llm.session(m.id) as client:
            d = await client.chat_json(SYSTEM, said, SCHEMA, temperature=0.8, seed=random.randrange(1, 2**31),
                                       max_tokens=1500, use_cache=False, step="script")
        words = tidy(d)
        if not (words["title"] or words["description"]):
            raise llm.LLMError(i18n.L("Сценарист не вернул ответа", "The writer returned nothing"))
        offer(pid, words, source_of(_project(pid), node))
        return words

    jobs.submit_task("release", {"project": pid, "canvas": proj.get("type") == "graph", "model": m.id, "model_name": m.name}, run, estimate=WRITER_S)
    return view(pid, node)


# ---------- the files ----------
class CoverAt(BaseModel):
    at: float = Field(ge=0, le=MAX_SECONDS * 12)


@router.post("/api/projects/{pid}/release/cover")
def post_cover(pid: str, body: CoverAt, node: Optional[str] = NODE):
    proj = _project(pid)
    src = _require(proj, node)
    dur = probe(src)["seconds"]
    at = round(min(body.at, max(0.0, dur - 0.08)), 2) if dur else round(body.at, 2)   # the very end has no frame
    release_dir(pid).mkdir(exist_ok=True)
    try:
        post.cover_frame(src["path"], release_dir(pid) / "cover.png", at)
    except (EngineError, OSError) as e:
        raise HTTPException(400, str(e)) from e
    keep(pid, lambda d: d.__setitem__("cover", {"at": at, **_stamp(src)}))
    return view(pid, node)


def _start(pid: str, what: str, work) -> None:
    """Run work() in a thread; one ffmpeg job of a project at a time."""
    with _guard:
        if any(p == pid for p, _ in _running):
            raise HTTPException(409, i18n.L("Для этого ролика уже делается файл: дождитесь его", "A file is already being made for this video: wait for it"))
        _running[pid, what] = time.time()
        _errors.pop((pid, what), None)

    def go() -> None:
        try:
            work()
        except Exception as e:   # whatever ffmpeg or the disk said goes to the screen, with a button to try again
            _errors[pid, what] = str(e)[-600:] or type(e).__name__
        finally:
            _running.pop((pid, what), None)

    threading.Thread(target=go, name=f"release-{what}", daemon=True).start()


class Phone(BaseModel):
    max_mb: float = Field(PHONE_MB, ge=5, le=200)


@router.post("/api/projects/{pid}/release/phone")
def post_phone(pid: str, body: Phone, node: Optional[str] = NODE):
    """The phone copy, from the evened file when there is a fresh one."""
    proj = _project(pid)
    src = _require(proj, node, heavy=True)
    loud = stored(pid).get("loud")
    use_loud = bool(loud) and not _stale(loud, src) and fsio.ready(release_dir(pid) / "loud.mp4")
    path = release_dir(pid) / "loud.mp4" if use_loud else src["path"]
    stamp = _stamp(src)

    def work() -> None:
        release_dir(pid).mkdir(exist_ok=True)
        r = post.phone_copy(path, release_dir(pid) / "phone.mp4", body.max_mb)
        keep(pid, lambda d: d.__setitem__("phone", {"max_mb": body.max_mb, "from": "loud" if use_loud else "original",
                                                    "width": r["width"], "height": r["height"], **stamp}))

    _start(pid, "phone", work)
    return view(pid, node)


def measure(src: dict) -> dict:
    """{has_sound, lufs, peak} of a video's sound, measured once per version of the file."""
    key = (str(src["path"]), src["sig"])
    if key not in _loudness:
        m = post._loud_measure(src["path"])   # None: no sound, or silence
        _loudness[key] = ({"has_sound": True, "lufs": round(float(m["input_i"]), 1), "peak": round(float(m["input_tp"]), 1)}
                          if m else {"has_sound": False, "lufs": None, "peak": None})
    return _loudness[key]


@router.get("/api/projects/{pid}/release/loudness")
def get_loudness(pid: str, node: Optional[str] = NODE):
    """Measures only; nothing is written."""
    proj = _project(pid)
    src = _require(proj, node, heavy=True)
    return {**measure(src), "sig": src["sig"]}


@router.post("/api/projects/{pid}/release/loudness")
def post_loudness(pid: str, node: Optional[str] = NODE):
    """A new file with the sound at about -14 LUFS; the video itself is not touched."""
    proj = _project(pid)
    src = _require(proj, node, heavy=True)
    stamp = _stamp(src)

    def work() -> None:
        release_dir(pid).mkdir(exist_ok=True)
        r = post.loudnorm(src["path"], release_dir(pid) / "loud.mp4")
        if r is None:
            raise EngineError(i18n.L("Выравнивать нечего: в ролике тишина или громкость уже подходит",
                                     "Nothing to even out: the video is silent or its loudness is already right"))
        f = release_dir(pid) / "loud.mp4"
        got = post._loud_measure(f)
        to = round(float(got["input_i"]), 1) if got else r["to"]
        keep(pid, lambda d: d.__setitem__("loud", {"from": r["from"], "to": to, **stamp}))

    _start(pid, "loud", work)
    return view(pid, node)
