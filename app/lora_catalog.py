"""The LoRA catalogue (the creation flow's stage 4): a LoRA is a thing with a purpose,
not only a file in a folder.

One record per file, in data/lora_catalog.json, keyed the way lora_prefs keys a LoRA's strength (the model and the path
under its folder - not the id, whose d0/ d1/ moves with the folders):

  name            what the user calls it
  type            style | character | motion | other - where it is offered (a look, an actor, a scene)
  trigger         the words the LoRA was trained on (read from the file when it has them: its metadata, a sidecar
                  .json / .civitai.info, the most frequent training tag); the user may correct them
  insert_trigger  the studio adds the trigger to the prompt itself (with_triggers) - only for a LoRA with a record:
                  a LoRA without one shoots exactly as before (no words added), so old projects never change silently

The model family is not stored: it is the folder the file lies in, as loras.py / krea_loras.py always decided it (with
their verdict when the layers look like another model's). The recommended strength is lora_prefs' (the «LoRA» tab of
a model's card sets the same value): one number, one scale. What a LoRA is attached to is kept on the look («Мой
вид», looks.my_looks) or the actor (actor.json) as `loras: [{model, id, strength}]` - one per model family - and
read back here. Files are never moved, renamed or deleted: the studio only reads their headers.

The video's LoRA (video_rows / applied): those that came with the look and the actors when the video's model
matches, those added by hand (settings.loras), the scene's own additions (scene.lora_extra); `settings.lora_off`
holds the catalogue keys of the ones taken out of this video by hand.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import config, i18n, lora_prefs

router = APIRouter()

TYPES = ("style", "character", "motion", "other")
VIDEO = ("h3", "ltx23", "ltx25", "wan5b")
PICTURE = ("krea", "moss", "flux2")
FAMILIES = VIDEO + PICTURE
NAMES = {"h3": "MiniMax H3", "ltx23": "LTX 2.3", "ltx25": "LTX 2.5", "wan5b": "WAN 2.2 5B", "krea": "Krea 2", "moss": "MOSS Image", "flux2": "FLUX.2 Klein"}
# the one strength scale (LoraChip, the catalogue, a look, an actor, a scene) = lora_prefs': slider LoRAs (anatomy,
# body shape…) take a minus or more than 1.5 - the old 0-1.5 showed them as 0 and cut them on save
LO, HI = -5.0, 5.0
_lock = threading.Lock()


def _file():
    return config.DATA_DIR / "lora_catalog.json"


def _read() -> dict[str, dict]:
    try:
        got = json.loads(_file().read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): v for k, v in got.items() if isinstance(v, dict)} if isinstance(got, dict) else {}


def _write(data: dict) -> None:
    f = _file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True), "utf-8")
    tmp.replace(f)


def family(model: str) -> str:
    """A video card's id or a library's model -> the catalogue's family (rq_ imports and FastWan shoot as theirs)."""
    m = (model or "h3").removeprefix("rq_")
    return "wan5b" if m.startswith("wan5b") else m


def key(model: str, lid: str) -> str:
    return lora_prefs.key_of(lid, family(model))


def record(model: str, lid: str) -> Optional[dict]:
    return _read().get(key(model, lid))


def clamp(v) -> float:
    try:
        return round(min(HI, max(LO, float(v))), 2)
    except (TypeError, ValueError):
        return lora_prefs.DEFAULT


def pretty(stem: str) -> str:
    s = re.sub(r"[_]+", " ", stem).strip()
    return (s[:1].upper() + s[1:]) if s else stem


# ---------------------------------------------------------------------------------------------------------------
# the files
# ---------------------------------------------------------------------------------------------------------------
def _files() -> list[tuple[str, object]]:
    """(family, info) of every LoRA file a scene, a look or an actor can take: the video models' and the pictures'.
    Never a side file (scan leaves those out), full weights, or a LoRA that reads a clip («Видео → видео» picks those)."""
    from . import krea_loras, loras
    out: list[tuple[str, object]] = []
    for m, lib in loras.LIBRARIES.items():
        out += [(m, i) for i in lib.scan() if not i.v2v and i.verdict != "blocked"]
    out += [("krea", i) for i in krea_loras.LIBRARY.scan() if i.verdict != "blocked"]
    return out


def find(model: str, lid: str):
    """The file's info (loras.LoraInfo / krea_loras.KreaLora) or None."""
    from . import krea_loras, loras
    fam = family(model)
    if fam == "krea":
        return krea_loras.LIBRARY.get(lid)
    i = loras.get(lid)
    return i if i and i.model == fam else None


def _attachments() -> dict[str, list[dict]]:
    """catalogue key -> [{kind: look|actor, id, name, strength}] from «Мои виды» and the shared actors."""
    from . import actors, looks
    out: dict[str, list[dict]] = {}
    for lk in looks.my_looks():
        for a in clean_attached(lk.get("loras")):
            out.setdefault(key(a["model"], a["id"]), []).append({"kind": "look", "id": lk["id"], "name": lk["name"], "strength": a["strength"]})
    for ac in actors.list_all():
        for a in clean_attached(ac.get("loras")):
            out.setdefault(key(a["model"], a["id"]), []).append({"kind": "actor", "id": ac["id"], "name": ac.get("name") or "", "strength": a["strength"]})
    return out


def entry(fam: str, info, rec: Optional[dict], att: Optional[list] = None) -> dict:
    """A file as the catalogue shows it. Not parsed (no record): its file name, the model, what the file says."""
    trig_file = getattr(info, "trigger", "") or ""
    k = key(fam, info.id)
    prev = (f"/api/krea/loras/preview?id={info.id}&v={int(info.mtime)}" if fam == "krea" else
            f"/api/loras/preview?id={info.id}&v={int(info.mtime)}") if getattr(info, "preview", None) else None
    return {
        "key": k, "id": info.id, "model": fam, "model_name": NAMES.get(fam, fam), "kind": "picture" if fam in PICTURE else "video",
        "file": info.path.name, "folder": info.folder, "parsed": rec is not None,
        "name": (rec or {}).get("name") or pretty(info.name), "type": (rec or {}).get("type") or "",
        "trigger": (rec["trigger"] if rec and "trigger" in rec else trig_file), "trigger_file": trig_file,
        # a record's own flag; a file without a record inserts nothing - its dialog proposes ON when a trigger is known
        "insert_trigger": bool(rec.get("insert_trigger")) if rec else False, "insert_default": bool(trig_file),
        "strength": clamp(lora_prefs.strength(info.id, fam)), "verdict": info.verdict, "note": info.note,
        "preview": prev, "attached": att or [],
    }


def catalogue() -> list[dict]:
    recs, att = _read(), _attachments()
    out = [entry(f, i, recs.get(key(f, i.id)), att.get(key(f, i.id))) for f, i in _files()]
    return sorted(out, key=lambda e: (not e["parsed"], FAMILIES.index(e["model"]) if e["model"] in FAMILIES else 9, e["name"].lower()))


def clean_attached(items) -> list[dict]:
    """A look's or an actor's `loras`: [{model, id, strength}], one per family, nothing else kept."""
    out, seen = [], set()
    for x in items if isinstance(items, list) else []:
        if not isinstance(x, dict) or not isinstance(x.get("id"), str) or not x["id"]:
            continue
        fam = family(str(x.get("model") or ""))
        if fam not in FAMILIES or fam in seen:
            continue
        seen.add(fam)
        out.append({"model": fam, "id": x["id"][:300], "strength": clamp(x.get("strength", lora_prefs.DEFAULT))})
    return out


# ---------------------------------------------------------------------------------------------------------------
# trigger words
# ---------------------------------------------------------------------------------------------------------------
def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def trigger_of(tr: str) -> str:
    """A trigger as it goes into a prompt: one line, without the comma or the full stop its author left at the end."""
    return re.sub(r"\s+", " ", tr or "").strip().strip(",.; ").strip()


def triggers(items: list[dict], model: str) -> list[str]:
    """The triggers the studio adds for these LoRA (all of `model`'s family): only a catalogued LoRA with
    insert_trigger and a trigger - a LoRA without a record adds nothing, as before the catalogue."""
    recs, fam, out = _read(), family(model), []
    for x in items or []:
        if not isinstance(x, dict) or not x.get("id"):
            continue
        rec = recs.get(key(fam, x["id"]))
        if rec and rec.get("insert_trigger") and (t := trigger_of(rec.get("trigger", ""))) and t not in out:
            out.append(t)
    return out


_VISUAL = re.compile(r"^\s*\[VISUAL\]:\s*")


def with_triggers(prompt: str, items: list[dict], model: str) -> str:
    """The prompt with the triggers it lacks, once, as its first sentence (the look first: H3's formula and LTX's guide
    both begin with the look, a picture prompt with its subject's look); ID-LoRA's three parts get them right after
    their [VISUAL] label. A trigger already in the prompt (any case) is not added again; no trigger - the same prompt."""
    have = _norm(prompt or "")
    add = [t for t in triggers(items, model) if _norm(t) not in have]
    if not add:
        return prompt
    lead = ", ".join(add) + ". "
    if (m := _VISUAL.match(prompt or "")):
        return prompt[:m.end()] + lead + prompt[m.end():]
    return lead + (prompt or "").lstrip()


# ---------------------------------------------------------------------------------------------------------------
# a video's LoRA: from the look, from the actors, by hand, the scenes' own
# ---------------------------------------------------------------------------------------------------------------
def _look_loras(plan: dict) -> tuple[str, list[dict]]:
    lk = str(plan.get("look") or "")
    if not lk.startswith("my_"):
        return "", []
    m = plan.get("look_mine") or {}
    return m.get("name") or "", clean_attached(m.get("loras"))


def _auto(proj: dict) -> list[dict]:
    """What came with the look and the heroes: [{model, id, strength, origin}]."""
    plan = proj.get("plan") or {}
    out = []
    name, items = _look_loras(plan)
    out += [{**a, "origin": {"kind": "look", "name": name}} for a in items]
    for i, c in enumerate(plan.get("cast") or []):
        out += [{**a, "origin": {"kind": "actor", "name": c.get("name") or "", "i": i}} for a in clean_attached(c.get("loras"))]
    return out


def video_family(settings: dict) -> str:
    from . import videomodels
    return family(videomodels.shooter(videomodels.of(settings)).id)


def _off(settings: dict) -> set:
    return {str(x) for x in settings.get("lora_off") or []}


def applied(proj: dict, model: Optional[str] = None) -> list[dict]:
    """The video's LoRA ([{id, strength}]): the ones added by hand (settings.loras, their strength winning) and those
    the look and the heroes brought - for `model`'s family, or (None) for every video model: a scene's own model takes
    its own through loras.for_model, as before - minus the ones taken out of this video. A video with no look's or
    actor's LoRA -> settings.loras exactly as before."""
    st = proj.get("settings") or {}
    manual = [x for x in st.get("loras") or [] if isinstance(x, dict) and x.get("id")]
    fams = (family(model),) if model else VIDEO
    off, ids = _off(st), {x["id"] for x in manual}
    extra = [{"id": a["id"], "strength": a["strength"]} for a in _auto(proj)
             if a["model"] in fams and a["id"] not in ids and key(a["model"], a["id"]) not in off]
    for a in extra:
        ids.add(a["id"])
    return manual + list({a["id"]: a for a in extra}.values())


def pictures(proj: dict, model: str) -> list[dict]:
    """A picture model's LoRA in this video (picture.project_loras): «LoRA картинок» by hand plus what the look and the
    heroes brought for this model."""
    st = proj.get("settings") or {}
    manual = [x for x in ((st.get("pic_loras") or {}).get(model) or []) if isinstance(x, dict) and x.get("id")]
    off, ids = _off(st), {x["id"] for x in manual}
    out = list(manual)
    for a in _auto(proj):
        if a["model"] == model and a["id"] not in ids and key(model, a["id"]) not in off:
            ids.add(a["id"])
            out.append({"id": a["id"], "strength": a["strength"]})
    return out


def _label(fam: str, lid: str, recs: dict) -> tuple[str, str, str]:
    """(name, type, trigger) of a LoRA for a row: the record's, else the file's."""
    rec = recs.get(key(fam, lid))
    info = find(fam, lid)
    name = (rec or {}).get("name") or (pretty(info.name) if info else lid.rsplit("/", 1)[-1].removesuffix(".safetensors"))
    trig = (rec or {}).get("trigger", getattr(info, "trigger", "") if info else "")
    return name, (rec or {}).get("type") or "", trig or ""


def video_rows(proj: dict) -> dict:
    """«LoRA в этом ролике» (step «Съёмка»): every LoRA with where it came from, the one strength, whether this video's
    model takes it. {model, model_name, video: [...], pictures: [...], scenes: [...]}."""
    from . import loras as lora_lib, videomodels
    st = proj.get("settings") or {}
    plan = proj.get("plan") or {}
    fam = video_family(st)
    recs, off = _read(), _off(st)
    manual = {x["id"]: x for x in st.get("loras") or [] if isinstance(x, dict) and x.get("id")}

    def row(m: str, lid: str, strength, origin: dict, extra: Optional[dict] = None) -> dict:
        name, typ, trig = _label(m, lid, recs)
        rec = recs.get(key(m, lid))
        return {"key": key(m, lid), "id": lid, "model": m, "model_name": NAMES.get(m, m), "name": name, "type": typ,
                "trigger": trig, "insert": bool(rec and rec.get("insert_trigger") and trigger_of(trig)),
                "strength": clamp(strength), "origin": origin, **(extra or {})}

    video, seen = [], set()
    for a in _auto(proj):
        if a["model"] not in VIDEO:
            continue
        on = a["model"] == fam
        k = key(a["model"], a["id"])
        if k in seen:
            continue
        seen.add(k)
        mine = manual.get(a["id"]) if on else None
        video.append(row(a["model"], a["id"], (mine or a)["strength"], a["origin"],
                         {"applies": on and k not in off, "off": k in off, "foreign": not on}))
    for lid, x in manual.items():
        m = family(lora_lib.model_of(lid))
        k = key(m, lid)
        if k in seen:
            continue
        seen.add(k)
        video.append(row(m, lid, x.get("strength", lora_prefs.DEFAULT), {"kind": "manual"},
                         {"applies": m == fam, "off": False, "foreign": m != fam}))
    pics = []
    for m in PICTURE:
        pman = {x["id"]: x for x in ((st.get("pic_loras") or {}).get(m) or []) if isinstance(x, dict) and x.get("id")}
        for a in _auto(proj):
            if a["model"] == m:
                k = key(m, a["id"])
                pics.append(row(m, a["id"], (pman.get(a["id"]) or a)["strength"], a["origin"], {"applies": k not in off, "off": k in off}))
        for lid, x in pman.items():
            if not any(p["id"] == lid and p["model"] == m for p in pics):
                pics.append(row(m, lid, x.get("strength", lora_prefs.DEFAULT), {"kind": "manual"}, {"applies": True, "off": False}))
    scenes = []
    for s in plan.get("scenes") or []:
        sm = family(videomodels.shooter(videomodels.card(s["model"])).id) if s.get("model") else fam
        for x in s.get("lora_extra") or []:
            if isinstance(x, dict) and x.get("id"):
                m = family(lora_lib.model_of(x["id"]))
                scenes.append(row(m, x["id"], x.get("strength", lora_prefs.DEFAULT), {"kind": "scene", "n": s["index"] + 1},
                                  {"applies": m == sm, "foreign": m != sm}))
        if isinstance(s.get("loras"), list):   # an older scene's own set instead of the video's
            for x in s["loras"]:
                if isinstance(x, dict) and x.get("id"):
                    m = family(lora_lib.model_of(x["id"]))
                    scenes.append(row(m, x["id"], x.get("strength", lora_prefs.DEFAULT), {"kind": "scene_own", "n": s["index"] + 1},
                                      {"applies": m == sm, "foreign": m != sm}))
    return {"model": fam, "model_name": NAMES.get(fam, fam), "video": video, "pictures": pics, "scenes": scenes}


# ---------------------------------------------------------------------------------------------------------------
# attaching: a look's style LoRA, an actor's character LoRA
# ---------------------------------------------------------------------------------------------------------------
def _put_on(items, model: str, lid: str, strength: float) -> list[dict]:
    rest = [a for a in clean_attached(items) if a["model"] != family(model)]
    return rest + [{"model": family(model), "id": lid, "strength": clamp(strength)}]


def _take_off(items, model: str, lid: str) -> list[dict]:
    k = key(model, lid)
    return [a for a in clean_attached(items) if key(a["model"], a["id"]) != k]


def attach(model: str, lid: str, kind: str, target: str, strength: float) -> None:
    """The LoRA attached to one look or one actor only (`kind` "none": to nothing): taken off every other one first."""
    from . import actors, looks
    for lk in looks.my_looks():
        if any(key(a["model"], a["id"]) == key(model, lid) for a in clean_attached(lk.get("loras"))) and not (kind == "look" and lk["id"] == target):
            looks.set_mine_loras(lk["id"], _take_off(lk.get("loras"), model, lid))
    for ac in actors.list_all():
        if any(key(a["model"], a["id"]) == key(model, lid) for a in clean_attached(ac.get("loras"))) and not (kind == "actor" and ac["id"] == target):
            actors.save({"id": ac["id"], "loras": _take_off(ac.get("loras"), model, lid)})
    if kind == "look":
        lk = looks.mine_of(target)
        if not lk:
            raise KeyError(target)
        looks.set_mine_loras(target, _put_on(lk.get("loras"), model, lid, strength))
    elif kind == "actor":
        if not actors.exists(target):
            raise KeyError(target)
        actors.save({"id": target, "loras": _put_on(actors.get(target).get("loras"), model, lid, strength)})


# ---------------------------------------------------------------------------------------------------------------
# the API
# ---------------------------------------------------------------------------------------------------------------
@router.get("/api/lora-catalog")
def list_catalogue():
    """Every LoRA file of this PC's folders a video or a picture can take, parsed or not, with what it is attached to."""
    return {"loras": catalogue(), "families": [{"id": f, "name": NAMES[f], "kind": "picture" if f in PICTURE else "video"} for f in FAMILIES],
            "types": list(TYPES), "scale": [LO, HI], "default": lora_prefs.DEFAULT}


class Attach(BaseModel):
    kind: str = Field("none", pattern="^(none|look|actor)$")
    id: str = Field("", max_length=64)


class RecordBody(BaseModel):
    model: str = Field(..., max_length=16)
    id: str = Field(..., max_length=400)
    name: str = Field("", max_length=120)
    type: str = Field("other", max_length=16)
    trigger: str = Field("", max_length=600)
    insert_trigger: bool = False
    strength: Optional[float] = Field(None, ge=LO, le=HI)
    attach: Optional[Attach] = None


def _known(model: str, lid: str):
    fam = family(model)
    if fam not in FAMILIES:
        raise HTTPException(400, i18n.L("Неизвестная модель", "Unknown model"))
    info = find(fam, lid)
    if not info:
        raise HTTPException(404, i18n.L("Такой LoRA нет в папках", "No such LoRA in the folders"))
    return fam, info


@router.put("/api/lora-catalog")
def save_record(body: RecordBody):
    """«Сохранить в каталог»: the record (name, type, trigger, insert or not), the strength it takes when added, and
    what it is attached to. -> the entry."""
    fam, info = _known(body.model, body.id)
    if body.type not in TYPES:
        raise HTTPException(400, i18n.L("Неизвестный тип LoRA", "Unknown LoRA type"))
    # checked before anything is written: a refused pair must not leave the record changed
    if body.attach is not None and (body.attach.kind == "actor" and body.type != "character" or body.attach.kind == "look" and body.type != "style"):
        raise HTTPException(400, i18n.L("К виду прикрепляется LoRA стиля, к актёру — LoRA персонажа",
                                        "A look takes a style LoRA, an actor a character LoRA"))
    with _lock:
        data = _read()
        data[key(fam, body.id)] = {"name": body.name.strip()[:120] or pretty(info.name), "type": body.type,
                                   "trigger": re.sub(r"\s+", " ", body.trigger).strip(), "insert_trigger": bool(body.insert_trigger),
                                   "file": info.path.name, "model": fam, "updated": int(time.time())}
        _write(data)
    if body.strength is not None:
        lora_prefs.set_(body.id, fam, clamp(body.strength))
    if body.attach is not None:
        try:
            attach(fam, body.id, body.attach.kind, body.attach.id, body.strength if body.strength is not None else lora_prefs.strength(body.id, fam))
        except KeyError as e:
            raise HTTPException(404, i18n.L("Нет такого вида или актёра", "No such look or actor")) from e
    recs, att = _read(), _attachments()
    return entry(fam, info, recs.get(key(fam, body.id)), att.get(key(fam, body.id)))


class Forget(BaseModel):
    model: str = Field(..., max_length=16)
    id: str = Field(..., max_length=400)


@router.post("/api/lora-catalog/forget")
def forget_record(body: Forget):
    """«Убрать из каталога»: the record goes (the file stays where it is) - the LoRA is «не разобрана» again and inserts
    no trigger."""
    fam = family(body.model)
    with _lock:
        data = _read()
        data.pop(key(fam, body.id), None)
        _write(data)
    return {"ok": True}


@router.post("/api/lora-catalog/rescan")
def rescan():
    """«Перечитать папки»: a file put into a folder by hand shows up (the libraries re-read changed files only)."""
    return list_catalogue()


@router.post("/api/lora-catalog/open/{model}")
def open_folder(model: str):
    """«Открыть папку»: the model's first LoRA folder in Explorer (made when it is not there yet). The studio has no
    upload of LoRA files: the user puts them there, then «Перечитать»."""
    fam = family(model)
    dirs = {"h3": config.LORA_DIRS, "ltx23": config.LTX23_LORA_DIRS, "ltx25": config.LTX25_LORA_DIRS,
            "wan5b": config.WAN_LORA_DIRS, "krea": config.KREA_LORA_DIRS, "moss": config.MOSS_LORA_DIRS, "flux2": config.FLUX2_LORA_DIRS}.get(fam)
    if not dirs:
        raise HTTPException(404)
    path = next((d for d in dirs if d.exists()), dirs[0])
    path.mkdir(parents=True, exist_ok=True)
    os.startfile(path)  # Windows: the Explorer window on the machine the server runs on
    return {"ok": True, "path": str(path)}


@router.get("/api/projects/{pid}/loras")
def project_loras(pid: str):
    """«LoRA в этом ролике»: the video's, the pictures' and the scenes' own LoRA with their origins."""
    from . import projects
    try:
        proj = projects.load(pid)
    except projects.NotFound as e:
        raise HTTPException(404, i18n.L("Проект не найден", "Project not found")) from e
    return video_rows(proj)
