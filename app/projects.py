"""Projects on disk: projects/<id>/project.json holds the settings (frame, quality, LoRA, the hero's photo) and the
storyboard (the writer's plan); the photo lies beside it. Shots of phase 4 will go to projects/<id>/scenes/.
The file is the truth: every job (writing, rewriting) reads it when it starts and writes it when it ends, so a closed
page loses nothing."""
from __future__ import annotations

import json
import os
import re
import shutil
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from . import config, fsio
from .planner import grid, prompts
from . import i18n

ROOT = config.ROOT / "projects"
ROOT.mkdir(exist_ok=True)
_ID = re.compile(r"^[a-z0-9-]{6,40}$")


class NotFound(Exception):
    pass


def folder(pid: str) -> Path:
    if not _ID.match(pid or ""):
        raise NotFound(pid)
    return ROOT / pid


def _new_folder() -> str:
    """A new project's id, its folder made. The id ends in four random digits: two projects of one second may draw the
    same ones, so a taken id is drawn again."""
    while True:
        pid = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
        try:
            folder(pid).mkdir(parents=True)
            return pid
        except FileExistsError:
            continue


def create(settings: dict) -> dict:
    pid = _new_folder()
    now = time.time()
    from . import i18n
    # lang: the language of its texts and spoken lines (i18n.plan_lang; a graph's prompt nodes read it here)
    proj = {"id": pid, "name": "", "created": now, "updated": now, "settings": settings, "plan": None, "lang": i18n.text()}
    save(proj)
    return proj


# What a branch does not take: the videos built from the shots (a branch builds its own), the exports
BRANCH_SKIP_DIRS = {"resolve", "_post"}
BRANCH_SKIP = re.compile(r"^video_.*\.mp4$")


def branch(src: dict, name: str = "") -> dict:
    """«Ветка»: a copy of a storyboard to try another take, model or edit without losing this
    one. Its shots are the source's, hard-linked (no space, nothing shot again; another disk - copied), its photos and
    track copied; the built videos are not taken. It remembers where it came from (`branch_of`) - the storyboard says what differs."""
    pid = _new_folder()
    s, d = folder(src["id"]), folder(pid)
    for f in s.rglob("*"):
        rel = f.relative_to(s)
        if f.is_dir() or rel.parts[0] in BRANCH_SKIP_DIRS or (len(rel.parts) == 1 and (f.name == "project.json" or BRANCH_SKIP.match(f.name))):
            continue
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        # hard links only to what is never written again: the shots and the files under a folder (each a new name). A
        # photo, the track, a cache file (_frames.json, _peaks) can be written over in place - through a link that would
        # change the source's too, so those are copied
        if len(rel.parts) > 1 and not any(p.startswith("_") for p in rel.parts):
            try:
                os.link(f, d / rel)
                continue
            except OSError:
                pass
        shutil.copy2(f, d / rel)
    proj = json.loads(json.dumps(src))
    proj.pop("renders", None)
    now = time.time()
    proj.update(id=pid, created=now, name=name or i18n.L(f"{src.get('name') or 'Ролик'} · ветка", f"{src.get('name') or 'Video'} · branch"),
                branch_of={"id": src["id"], "name": src.get("name") or "", "at": now})
    return save(proj)


def branch_diff(proj: dict) -> Optional[dict]:
    """A branch against its source: the scenes whose shot would differ (their prompt, seed, takes, model, start, own
    LoRA...), the ones only here or only there (by their id), the settings that differ. None - not a branch."""
    b = proj.get("branch_of")
    if not b:
        return None
    try:
        src = load(b["id"])
    except NotFound:
        return {"id": b["id"], "name": b.get("name", ""), "gone": True}
    mine = {s.get("id"): s for s in (proj.get("plan") or {}).get("scenes") or []}
    theirs = {s.get("id"): s for s in (src.get("plan") or {}).get("scenes") or []}
    keys = ("prompt", "seed", "takes", "model", "seconds", "kind", "from", "start_photo", "end_photo", "loras", "lora_extra", "facefix")
    changed = [s["index"] + 1 for i, s in mine.items() if i in theirs and any(s.get(k) != theirs[i].get(k) for k in keys)]
    st, st0 = proj.get("settings") or {}, src.get("settings") or {}
    return {"id": b["id"], "name": src.get("name") or b.get("name", ""), "gone": False, "changed": changed,
            "added": [s["index"] + 1 for i, s in mine.items() if i not in theirs],
            "removed": len([i for i in theirs if i not in mine]),
            "settings": sorted(k for k in set(st) | set(st0) if st.get(k) != st0.get(k)),
            "edit": proj.get("edit") != src.get("edit")}


def load(pid: str) -> dict:
    try:
        return json.loads(fsio.read_text(folder(pid) / "project.json"))
    except (OSError, ValueError) as e:
        raise NotFound(pid) from e


def fill_title(proj: dict, title: Optional[str], *auto: str) -> None:
    """The writer's title names the project only while the user has not: no name, or one the studio itself gave (`auto`:
    the idea it started with, the song's name). A name the user typed (PUT with `name` sets `named`) stays."""
    if title and not proj.get("named") and (proj.get("name") or "") in ("", *auto):
        proj["name"] = title


def save(proj: dict) -> dict:
    proj["updated"] = time.time()
    plan = proj.get("plan")
    if plan and not proj.get("name"):
        proj["name"] = plan.get("title_ru") or plan.get("idea", "")[:40]
    with lock(proj["id"]):
        fsio.write_json(folder(proj["id"]) / "project.json", proj)   # never a half-written project
    return proj


def lock(pid: str):
    """The project's lock: held around read -> change -> write (`update`), so a job's result and a page's edit
    landing at the same moment do not overwrite each other."""
    return fsio.lock("project:" + pid)


def update(pid: str, fn) -> dict:
    """Read the newest project.json, change it with fn(proj), save it - all under the project's lock."""
    with lock(pid):
        proj = load(pid)
        fn(proj)
        return save(proj)


LIBRARY_DIRS = ("actors", "series", "items")   # data/...: the only places outside a project a node's picture may come from


def node_file(base: Path, name: object, library: bool = False) -> Optional[Path]:
    """A file a node names (`file`, `photo`, a line's `audio` - they come from the page): a path inside the project
    folder `base` (no `..`), or - `library` - an absolute path inside the Library (data/actors, data/series/*/actors,
    data/items: an actor's or an item's picture). Anything else is None: a request cannot make the studio read (and
    copy into the Library, «В библиотеку») an arbitrary file of the disk."""
    if not isinstance(name, str) or not name.strip():
        return None
    p = Path(name)
    if not p.is_absolute() and not p.drive:
        if ".." in p.parts or p.anchor:
            return None
        return base / p
    try:
        r = p.resolve()
    except OSError:
        return None
    roots = [base] + ([config.DATA_DIR / d for d in LIBRARY_DIRS] if library else [])
    for root in roots:
        try:
            r.relative_to(root.resolve())
            return r
        except (ValueError, OSError):
            continue
    return None


def dependents(pid: str) -> list[dict]:
    """The projects that shoot from this one's cache (`settings.cache_from`: «Копия — проект-граф», «Открыть на холсте»
    read the storyboard's shots from its scenes/ instead of copying them)."""
    out = []
    for f in ROOT.iterdir() if ROOT.exists() else ():
        if f.name == pid or not (f / "project.json").exists():
            continue
        try:
            p = json.loads(fsio.read_text(f / "project.json"))
        except (OSError, ValueError):
            continue
        if pid in ((p.get("settings") or {}).get("cache_from") or []):
            out.append(p)
    return out


def hand_over_shots(pid: str) -> list[dict]:
    """Before a project goes: its shots are linked (hard links: no disk space; a copy where a link fails) into the
    scenes/ of every project that shoots from its cache, so their canvases keep what was shot. -> those projects."""
    src = folder(pid) / "scenes"
    deps = dependents(pid)
    if not deps or not src.exists():
        return deps
    for p in deps:
        dst = folder(p["id"]) / "scenes"
        dst.mkdir(exist_ok=True)
        for f in src.iterdir():
            if not f.is_file() or f.name.startswith("_") or (dst / f.name).exists():
                continue
            try:
                os.link(f, dst / f.name)
            except OSError:
                shutil.copy2(f, dst / f.name)
    return deps


def remove(pid: str) -> list[dict]:
    """The project into the Windows Recycle Bin, as everything the app removes (a mistaken delete can be undone); the
    projects that shoot from its cache get its shots first. -> those projects (the page may say so)."""
    d = folder(pid)
    deps = hand_over_shots(pid)
    if not d.exists():
        return deps
    if os.name == "nt":
        from .models_page import to_recycle_bin
        to_recycle_bin(d)   # OSError when Windows refuses (a file held open): the project stays whole, not half-deleted
    else:
        shutil.rmtree(d)
    return deps


def put_photo(pid: str, src: Path) -> str:
    """The hero's photo copied into the project (the input folder of ComfyUI is shared scratch)."""
    name = "hero" + src.suffix.lower()
    shutil.copyfile(src, folder(pid) / name)
    return name


def photo_path(proj: dict) -> Optional[Path]:
    name = (proj.get("settings") or {}).get("photo")
    return folder(proj["id"]) / name if name else None


def used_files(proj: dict) -> set[str]:
    """The project's own files its storyboard points at: the hero's photo, the cast's photos, tries and voices, the
    places' pictures, the scenes' first and last frames, the clip's singer. One file is often several of these (a
    drawn singer is character 1's photo, the clip's and every singing scene's start) - a file goes only when none is
    left."""
    plan, st = proj.get("plan") or {}, proj.get("settings") or {}
    cast = plan.get("cast") or []
    used = {st.get("photo"), (plan.get("clip") or {}).get("photo")}
    # `face`: a library actor's face panel beside their photo (actors.cast_member)
    used |= {c.get(k) for c in cast for k in ("photo", "face")} | {(c.get("voice") or {}).get("file") for c in cast}
    used |= {x.get("file") for c in cast for x in c.get("tries") or []}
    used |= {x.get("photo") for x in plan.get("places") or []}
    # `start_photo_src`: the user's photo a scene's extended start was painted from (photo_extend, «Вернуть исходное фото»)
    used |= {s.get(k) for s in plan.get("scenes") or [] for k in ("start_photo", "end_photo", "start_photo_src")}
    # «6 ракурсов» (angles.py): the pictures a scene offers until one is picked or the offer is cleared
    used |= {x.get("file") for s in plan.get("scenes") or [] for x in s.get("angles") or [] if isinstance(x, dict)}
    return used - {None, ""}


def drop_unused(proj: dict, name: Optional[str]) -> None:
    """A file the storyboard no longer points at (used_files), removed from the project's folder."""
    if name and Path(name).name == name and name not in used_files(proj):
        (folder(proj["id"]) / name).unlink(missing_ok=True)


def summary(proj: dict) -> dict:
    if proj.get("type") == "graph":
        return _graph_summary(proj)
    plan = proj.get("plan") or {}
    scenes = plan.get("scenes") or []
    s = proj.get("settings") or {}
    clip = plan.get("clip") or {}
    return {"id": proj["id"], "name": proj.get("name") or i18n.L("Без названия", "Untitled"), "created": proj.get("created"),
            "updated": proj.get("updated"), "scenes": len(scenes), "seconds": plan.get("seconds") or s.get("seconds"),
            "mode": plan.get("mode") or s.get("mode"), "aspect": s.get("aspect"), "quality": s.get("quality"),
            "checks": sum(1 for x in scenes if x.get("status") == "check"), "written": bool(scenes) and all(prompts.is_written(x) for x in scenes),
            "manual": bool(plan.get("manual")),
            "kind": "clip" if clip else "manual" if plan.get("manual") else "board",
            "source": "remiqora" if clip.get("imported") else None, "models": _models(plan, s),
            "photo": f"/api/projects/{proj['id']}/photo" if s.get("photo") else None, **_shot_info(proj),
            "looks": _looks(plan, s) if plan.get("scenes") else _looks({k: v for k, v in s.items() if k in ("delivery", "look", "look_own", "look_mine", "look_pick")}, s, True),
            "auto": _auto(proj), "video_url": _video_url(proj)}


def _looks(src: dict, settings: dict, form: bool = False) -> Optional[dict]:
    """«Подача · Вид» of the card: the ones in effect (the writer's pick for «Решит сценарист»), and whether the user
    chose them; a project from before the looks - its mood mapped; nothing chosen nor picked yet - None."""
    from . import looks
    p = dict(src)
    looks.migrate(p, settings.get("mood", ""))
    if not form and not looks.active(src):
        return None   # written before the looks: a mood mapped is a guess, an anime clip would read «Живое кино»
    chosen = p.get("delivery") != looks.AUTO or p.get("look") != looks.AUTO
    if not chosen and not p.get("look_pick"):
        return None   # «Решит сценарист» and the writer has not picked yet: nothing to say
    d, lk = looks.resolve(p)
    return {"delivery": d, "look": lk, "chosen": chosen}


def _auto(proj: dict) -> Optional[dict]:
    """«Сделать ролик» on the card: where it is, whether it failed, stopped or waits for the user."""
    from .autopilot import standing   # late: it imports this module
    a = standing(proj.get("autopilot"))
    if not a:
        return None
    return {"stage": a.get("stage"), "done": a.get("done") or [], "error": a.get("error"), "stopped": bool(a.get("stopped")),
            "paused": bool(a.get("paused")), "finished": bool(a.get("finished")), "ask": (a.get("ask") or {}).get("kind"), "what": (a.get("req") or {}).get("what")}


def _base_model(m: Optional[str]) -> str:
    """A model as the shelf names it: an imported one (rq_ltx23: shot in Remiqora) is its version of ours."""
    m = m or "h3"
    return m[3:] if m.startswith("rq_") else m


def _models(plan: dict, settings: dict) -> list[dict]:
    """Which models shoot the video and how many of its scenes each: [{id, n}], the most first. A scene's model is its
    chain's (the `model` of the new scene that opened it), else the video's (render.scene_card, without importing it).
    The chain is followed by the scenes' places in the list, not their `index`, so a half-written plan still counts."""
    count: dict[str, int] = {}
    scenes = plan.get("scenes") or []
    head_of: list[dict] = []
    for i, x in enumerate(scenes):
        head = x
        if x.get("kind") == "continue" and i:
            src = next((j for j in range(i) if x.get("from") and scenes[j].get("id") == x["from"]), i - 1)
            head = head_of[src]
        head_of.append(head)
        m = _base_model(head.get("model") or settings.get("video_model"))
        count[m] = count.get(m, 0) + 1
    if not count:
        count[_base_model(settings.get("video_model"))] = 0
    return [{"id": k, "n": v} for k, v in sorted(count.items(), key=lambda kv: -kv[1])]


def _graph_summary(proj: dict) -> dict:
    """A graph project's card: its scene nodes, a frame of its newest shot, whether an output was made."""
    f = folder(proj["id"])
    try:
        g = json.loads((f / "graph.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        g = {"nodes": []}
    s = proj.get("settings") or {}
    scenes = [x for x in g.get("nodes", []) if x.get("type") == "scene"]
    n = len(scenes)
    secs = 0
    for x in scenes:   # a scene's own length (graph.seconds_of: 3-15, 5 when it says nothing)
        try:
            secs += max(3, min(15, int((x.get("data") or {}).get("seconds") or grid.SCENE_SECONDS)))
        except (TypeError, ValueError):
            secs += grid.SCENE_SECONDS
    pngs = sorted((f / "scenes").glob("*.png"), key=lambda p: p.stat().st_mtime) if (f / "scenes").exists() else []
    outs = [p for p in (f / "out").glob("*.mp4") if not p.name.startswith(("join_", "music_"))] if (f / "out").exists() else []
    poster = f"/api/projects/{proj['id']}/files/scenes/{pngs[-1].name}" if pngs else None
    for src in ([] if poster else s.get("cache_from") or []):   # a copy of a storyboard shoots from its cache: its frame
        try:
            poster = _shot_info(json.loads((folder(src) / "project.json").read_text(encoding="utf-8")))["poster"]
        except (OSError, ValueError, KeyError):
            continue
        if poster:
            break
    return {"id": proj["id"], "type": "graph", "name": proj.get("name") or i18n.L("Граф", "Graph"), "created": proj.get("created"),
            "updated": proj.get("updated"), "scenes": n, "seconds": secs, "mode": None,
            "aspect": s.get("aspect"), "quality": s.get("quality"), "checks": 0, "written": True, "manual": False, "photo": None,
            "kind": "graph", "source": None, "models": [{"id": _base_model(s.get("video_model")), "n": n}],
            "poster": poster, "video": i18n.L("граф", "graph") if outs else None, "video_url": _graph_video(proj["id"], f),
            "looks": _looks({k: v for k, v in s.items() if k in ("delivery", "look", "look_own", "look_mine", "look_pick")}, s, True), "auto": None}


def _file_url(pid: str, name: str) -> str:
    return f"/api/projects/{pid}/files/{name}"


def _video_url(proj: dict) -> Optional[str]:
    """The newest finished whole video of a storyboard or a clip (what «Монтаж» plays), None when there is none."""
    for r in sorted((proj.get("renders") or {}).values(), key=lambda r: r.get("finished") or 0, reverse=True):
        name = r.get("video_up") or r.get("video")
        if name and fsio.ready(folder(proj["id"]) / name):
            return _file_url(proj["id"], name)
    return None


# out/ of a graph also holds what is only a step on the way: fixed faces, a node's own footage, the phone copy
_GRAPH_STEPS = ("facefix_", "footage_", "phone_")


def _graph_video(pid: str, f: Path) -> Optional[str]:
    """A graph's newest output: the latest written whole video in out/ is the end of its chain. A «Видео → видео» piece
    counts only when there is nothing else."""
    found = []
    for p in (f / "out").glob("*.mp4") if (f / "out").exists() else ():
        if p.name.startswith(_GRAPH_STEPS) or ".part-" in p.name or ".pre." in p.name or not fsio.ready(p):
            continue
        try:
            found.append((not p.name.startswith("v2v_"), p.stat().st_mtime, p.name))
        except OSError:
            continue
    return _file_url(pid, f"out/{max(found)[2]}") if found else None


def _shot_info(proj: dict) -> dict:
    """For the video's card: a frame of its newest render and whether the video is assembled (and in what size)."""
    renders = sorted((proj.get("renders") or {}).values(), key=lambda r: r.get("finished") or 0, reverse=True)
    if not renders:
        return {"poster": None, "video": None}
    r = renders[0]
    shot = r["shots"][len(r["shots"]) // 2] if r.get("shots") else None
    return {"poster": f"/api/projects/{proj['id']}/files/{shot['png']}" if shot else None,
            "video": _out_label(r) if r.get("video") else None}


def _out_label(r: dict) -> str:
    """video_draft_4k_hdr_48fps -> "4K · HDR10 · 48 fps"; a render without RTX -> its own width."""
    tag = r.get("out_tag") if "out_tag" in r else ("1080p" if r.get("video_up") else None)
    if not tag or not r.get("video_up"):
        return str(r.get("width"))
    names = {"1080p": "1080p", "4k": "4K", "hdr": "HDR10", "48fps": "48 fps"}
    return " · ".join(names.get(p, p) for p in tag.split("_"))


def all_projects() -> list[dict]:
    out = []
    for f in ROOT.glob("*/project.json"):
        try:
            out.append(summary(json.loads(f.read_text(encoding="utf-8"))))
        except (OSError, ValueError, KeyError):
            continue
    return sorted(out, key=lambda p: p["updated"] or 0, reverse=True)


def apply_grid(plan: dict) -> None:
    if plan.get("scene_seconds") and not plan.get("clip"):   # a 10 s grid: a scene added by hand is that long too
        for s in plan["scenes"]:
            if not s.get("seconds"):
                s["seconds"] = plan["scene_seconds"]
    plan["grid_warnings"] = grid.renumber(plan["scenes"], plan["mode"])
    secs = round(sum(grid.seconds_of(s) for s in plan["scenes"]), 3)
    plan["seconds"] = int(secs) if secs == int(secs) else secs
