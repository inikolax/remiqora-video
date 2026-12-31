"""«6 ракурсов»: the same moment of a picture drawn again from other camera positions by FLUX.2 Klein, the picture as
its reference. A scene's start frame («Начало» of the scene's
panel) or a canvas «Картинка»: 2-6 pictures, one job, the model loaded once; GPU only on the button. The user picks one -
the scene's new start frame or a new scene after it; on the canvas a «Фото» node of it (NodeInspector.vue).

The pictures go into the project's folder as `angle_<scene or node id>_<key>_<seed>.png`. A scene keeps the ones it offers
in `angles` (projects.used_files keeps them on disk) until one is picked or the offer is cleared; a new offer takes the
old one's place. A canvas node keeps them in its data (the page saves it).
"""
from __future__ import annotations

import random
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import i18n, jobs, picture, projects, render
from .engine.comfy import EngineError
from .planner import check, prompts

router = APIRouter()

PREFIX = "angle_"
SEED_STEP = 7919
# the camera positions, in the order the panel offers them; each the words of where the camera is now
ANGLES = {
    "side": "seen from the side, in profile, the camera at a right angle to the subject",
    "behind": "seen from behind and a little to one side, over the shoulder, the camera behind the subject",
    "high": "a high angle, the camera above the subject looking down",
    "low": "a low angle, the camera close to the ground looking up at the subject",
    "close": "a close-up, the camera much nearer, the face large in the frame",
    "wide": "a wide shot, the camera far back, the whole figure small in the place",
}
# the size a picked angle gives a new scene (prompts.FRAMING); the others keep the scene's
FRAMING_OF = {"close": "close", "wide": "wide"}
MIN_N, MAX_N = 2, 6


COUNT = {1: "one single person, alone", 2: "two persons", 3: "three persons", 4: "four persons"}


def prompt_of(key: str, n: Optional[int] = None) -> str:
    """FLUX.2 Klein's words for one angle: the moment of the first image, the camera moved, nothing else changed.
    `n` - how many are in the picture when known: said as a plain count (GPU test 2026-12-11: a high / low angle
    drew the heroine two to four times; words like "nobody doubled" made it worse)."""
    who = f"In the frame: {COUNT[n]}, the same as in the first image. " if n in COUNT else ""
    return (f"The same moment as in the first image, photographed again from another camera position: {ANGLES[key]}. "
            f"{who}The same face, hair and clothes, the same pose and action; the same place, "
            "light, colours and style as in the first image. Only the camera has moved. No text, no watermark.")


def keys_of(want: Optional[list[str]]) -> list[str]:
    """The angles asked for, known ones, in the panel's order; none asked - all six. Fewer than two: a 400."""
    keys = [k for k in ANGLES if want is None or k in want]
    if len(keys) < MIN_N:
        raise HTTPException(400, i18n.L("Выберите хотя бы два ракурса", "Pick at least two angles"))
    return keys[:MAX_N]


def estimate(n: int) -> float:
    """Seconds for n pictures: the model's start and ~5 s a picture (frames.estimate)."""
    return 20 + 5 * n


def _size_of(src: Path) -> tuple[int, int]:
    """The source picture's shape at about a megapixel, a multiple of 16 (the canvas: no project frame to follow)."""
    try:
        from PIL import Image
        with Image.open(src) as im:
            w, h = im.size
    except Exception:  # noqa: BLE001 - an unreadable size: a 16:9 megapixel
        return 1344, 768
    k = (1_048_576 / max(1, w * h)) ** 0.5
    return max(256, round(w * k / 16) * 16), max(256, round(h * k / 16) * 16)


async def draw(job: jobs.Job, src: Path, folder: Path, tag: str, keys: list[str], w: int, h: int, seed: Optional[int] = None,
               loras: Optional[list[dict]] = None, scene: Optional[int] = None, n: Optional[int] = None) -> list[dict]:
    """One picture per angle into `folder` (`angle_<tag>_<key>_<seed>.png`), FLUX.2 Klein from `src`. -> [{key, file}]"""
    seed = seed if seed is not None else random.randrange(1, 2**31 - 1)
    job.progress.update(total=len(keys), done=0, scene=scene, angles=[])
    out = []
    for n, key in enumerate(keys):
        sd = seed + n * SEED_STEP
        dest = folder / f"{PREFIX}{tag}_{key}_{sd}.png"
        await picture.edit(job, prompt_of(key, n), [src], sd, w, h, dest, list(loras or []))
        out.append({"key": key, "file": dest.name})
        job.progress.update(done=n + 1)
        job.progress["angles"].append(out[-1])
    return out


# ---------- a storyboard scene: its start frame ----------
class AnglesReq(BaseModel):
    angles: Optional[list[str]] = None   # the keys of ANGLES (None: all six)
    seed: Optional[int] = None


class PickReq(BaseModel):
    file: str
    to: str = "start"                    # start: the scene's new start frame; scene: a new scene after it from the picture


def _project(pid: str) -> dict:
    try:
        proj = projects.load(pid)
    except projects.NotFound as e:
        raise HTTPException(404, i18n.L("Проект не найден", "Project not found")) from e
    if proj.get("type") == "graph":
        raise HTTPException(400, i18n.L("Это граф, а не раскадровка", "This is a graph, not a storyboard"))
    return proj


def _scene(proj: dict, i: int) -> dict:
    scenes = (proj.get("plan") or {}).get("scenes") or []
    if not 0 <= i < len(scenes):
        raise HTTPException(404, i18n.L("Нет такой сцены", "No such scene"))
    return scenes[i]


def _count(plan: dict, s: dict) -> Optional[int]:
    """How many are in the scene's picture: its cast, none when nobody / not a person (then no count is said)."""
    if prompts.no_cast(plan, s):
        return None
    return len(prompts.scene_cast(plan, s)) or None


def _drop_offer(proj: dict, s: dict, keep: str = "") -> None:
    """The scene's offered pictures out of the plan, and off the disk unless something else still uses them."""
    old = [x.get("file") for x in s.pop("angles", None) or [] if isinstance(x, dict)]
    for f in old:
        if f and f != keep:
            projects.drop_unused(proj, f)


@router.post("/api/projects/{pid}/scenes/{i}/angles")
def scene_angles(pid: str, i: int, req: AnglesReq = AnglesReq()):
    """«6 ракурсов» of the scene's start frame: a GPU job of FLUX.2 Klein (kind «frame»: the status bar reads it as the
    frames of a scene). The pictures go on the scene as `angles` when it ends."""
    proj = _project(pid)
    s = _scene(proj, i)
    src = projects.folder(pid) / s["start_photo"] if s.get("start_photo") else None
    if not src or not src.exists():
        raise HTTPException(400, i18n.L("У сцены нет первого кадра: нарисуйте его или загрузите фото",
                                         "The scene has no first frame: draw one or upload a photo"))
    if why := picture.edit_problem():
        raise HTTPException(400, why)
    keys = keys_of(req.angles)
    sid = s.get("id")

    async def run(job: jobs.Job) -> dict:
        p = projects.load(pid)
        sc = next((x for x in p["plan"]["scenes"] if x.get("id") == sid), None)
        if sc is None:
            raise EngineError(i18n.L("Сцену удалили", "The scene was removed"))
        w, h = render.picture_size(p["settings"], render.scene_card(p["plan"], p["settings"], sc))
        got = await draw(job, src, projects.folder(pid), str(sid or i), keys, w, h, req.seed,
                         picture.project_loras(p, "flux2"), sc.get("index", i), _count(p["plan"], sc))
        cur = projects.load(pid)   # the user may have edited meanwhile: only the offer goes in
        sc = next((x for x in cur["plan"]["scenes"] if x.get("id") == sid), None)
        if sc is None:
            for x in got:
                (projects.folder(pid) / x["file"]).unlink(missing_ok=True)
            return {"angles": []}
        _drop_offer(cur, sc)
        sc["angles"] = got
        cur["plan"] = check.plan(cur["plan"])
        projects.save(cur)
        return {"angles": got, "scene": sc.get("index", i)}

    return jobs.submit_task("frame", {"project": pid, "scene": i, "scenes": len(keys), "angles": len(keys)}, run,
                            estimate=estimate(len(keys))).public()


@router.post("/api/projects/{pid}/scenes/{i}/angles/pick")
def scene_angle_pick(pid: str, i: int, req: PickReq):
    """One of the offered angles: the scene's new start frame (`to` start), or a new scene after it that starts from it
    (`to` scene: the scene's words and picks copied, the writer may rewrite it for the picture). The rest of the offer stays."""
    proj = _project(pid)
    s = _scene(proj, i)
    pick = next((x for x in s.get("angles") or [] if x.get("file") == req.file), None)
    if pick is None or not (projects.folder(pid) / req.file).exists():
        raise HTTPException(404, i18n.L("Такого ракурса нет", "No such angle"))
    if req.to == "start":
        old = s.get("start_photo")
        s.pop("start_en", None)
        s.pop("start_photo_src", None)
        s.pop("start_ext", None)
        s.pop("frame", None)   # not a drawn frame of its own: «Перерисовать кадр» draws a new one
        s.update(start_photo=req.file, kind="new")
        projects.drop_unused(proj, old)
        proj["plan"] = check.plan(proj["plan"])
        return projects.save(proj)
    if req.to != "scene":
        raise HTTPException(400, i18n.L("Куда поставить ракурс: start или scene", "Where the angle goes: start or scene"))
    from . import main   # «+ Сцена»'s own way (a clip's time split on a bar), then the scene filled
    proj = main.insert_scene(pid, i, main.InsertScene(kind="new"))
    new = proj["plan"]["scenes"][i + 1]
    src = proj["plan"]["scenes"][i]
    for k in ("ru", "beats_en", "place_en", "sound_en", "who", "camera", "framing", "lens", "aperture", "emotion", "place", "model"):
        if k in src:
            new[k] = src[k]
    if pick.get("key") in FRAMING_OF:
        new["framing"] = FRAMING_OF[pick["key"]]
    new.update(start_photo=req.file, kind="new", source=src.get("source") or "")
    proj["plan"] = check.plan(proj["plan"])
    return projects.save(proj)


@router.delete("/api/projects/{pid}/scenes/{i}/angles")
def scene_angles_clear(pid: str, i: int):
    """The offer put away: its pictures leave the disk, unless a scene starts from one."""
    proj = _project(pid)
    _drop_offer(proj, _scene(proj, i))
    proj["plan"] = check.plan(proj["plan"])
    return projects.save(proj)


# ---------- a canvas «Картинка» (or any picture node with a file) ----------
class NodeAnglesReq(BaseModel):
    node: str
    file: str                            # the node's picture, as the canvas state gives it (a path inside the project)
    angles: Optional[list[str]] = None
    seed: Optional[int] = None


@router.post("/api/projects/{pid}/nodes/angles")
def node_angles(pid: str, req: NodeAnglesReq):
    """«6 ракурсов» of a canvas picture: the pictures into the project's folder, their names in the job's result - the
    page puts them on the node and makes a «Фото» of the one picked."""
    try:
        proj = projects.load(pid)
    except projects.NotFound as e:
        raise HTTPException(404, i18n.L("Проект не найден", "Project not found")) from e
    folder = projects.folder(pid)
    src = projects.node_file(folder, req.file)
    if not src or not src.exists() or src.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(400, i18n.L("Нет картинки: сначала нарисуйте её", "No picture: draw it first"))
    if why := picture.edit_problem():
        raise HTTPException(400, why)
    keys = keys_of(req.angles)
    tag = "".join(ch for ch in req.node if ch.isalnum() or ch in "-_")[:40] or "node"

    async def run(job: jobs.Job) -> dict:
        w, h = _size_of(src)
        return {"angles": await draw(job, src, folder, tag, keys, w, h, req.seed), "node": req.node}

    return jobs.submit_task("frame", {"project": pid, "node": req.node, "scenes": len(keys), "angles": len(keys)}, run,
                            estimate=estimate(len(keys))).public()
