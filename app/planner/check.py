"""A storyboard after any edit: the grid, the prompts and the validator again (code only, no LLM).
Every place that changes a plan - the writer's job, a hand edit, a photo, a start frame - and the graph (phase 9),
whose Сценарист node holds a plan of its own, goes through plan()."""
from __future__ import annotations

import random
from pathlib import Path

from .. import projects
from ..llm import writer
from . import prompts


def _bare(x: dict, key: str) -> None:
    """A file name the project keeps (a photo, a frame): a bare name inside the project's folder, else dropped."""
    v = x.get(key)
    if v is not None and (not isinstance(v, str) or not v or Path(v).name != v or v in (".", "..")):
        x.pop(key)


def plan(p: dict) -> dict:
    from .. import edit, places, videomodels
    for c in p.get("cast") or []:   # the files the plan points at, before anything deletes or reads them
        _bare(c, "photo")
        c["tries"] = [t for t in c.get("tries") or [] if isinstance(t, dict) and isinstance(t.get("file"), str) and Path(t["file"]).name == t["file"]]
        if not c["tries"]:
            c.pop("tries")
    for x in p.get("places") or []:
        _bare(x, "photo")
    for x in p.get("items") or []:   # the Library items' photos (items.items_for): files in the project too
        if isinstance(x, dict):
            _bare(x, "photo")
    for s in p.get("scenes") or []:
        _bare(s, "start_photo")
        _bare(s, "end_photo")
    if isinstance(p.get("clip"), dict):
        _bare(p["clip"], "photo")
    edit.ensure_ids(p)   # the montage points at scenes by id (phase 8)
    from .. import looks
    looks.migrate(p)     # an older plan's mood -> «Подача» / «Вид» (its brief stays the old one: looks.active)
    places.tidy(p)       # «Места»: a scene points at a place that is there
    for s in p.get("scenes") or []:   # a scene's own model (phase 11): a known one, on the scene that opens a chain
        if s.get("model") not in videomodels.CARDS or s.get("kind") == "continue":
            s.pop("model", None)
    projects.apply_grid(p)
    if p["mode"] != "none":
        prompts.fix_cast(p)   # an age edited by hand goes into "a 35-year-old ..." (a no-op on looks already fixed)
    writer.check(p)
    for s in p["scenes"]:
        s["status"] = "check" if s["problems"] else "ok"
        if not s.get("seed"):   # a scene keeps its seed: the final is shot with the draft's seeds
            s["seed"] = random.randrange(1, 2**31)
        if s.get("takes"):   # the takes («Ещё дубль»): seeds, the chosen one (`seed`) among them
            s["takes"] = list(dict.fromkeys(int(x) for x in s["takes"] if str(x).lstrip("-").isdigit()))
            if s["seed"] not in s["takes"]:
                s["takes"].append(s["seed"])
            if len(s["takes"]) < 2:
                s.pop("takes")
        if s.get("loras") is not None and not isinstance(s["loras"], list):
            s.pop("loras")   # a scene's own LoRA: a list ([] = none); anything else - the video's
        if "lora_extra" in s:   # «Только для этой сцены»: additions over the video's LoRA [{id, strength}]
            x = [{"id": str(v["id"]), "strength": v.get("strength", 0.8), **({"name": v["name"]} if v.get("name") else {})}
                 for v in s["lora_extra"] or [] if isinstance(v, dict) and v.get("id")] if isinstance(s["lora_extra"], list) else []
            if x:
                s["lora_extra"] = x
            else:
                s.pop("lora_extra")
        # «План» picked by hand (`framing_set`, prompts.camera_asked) and «Рисовать первый кадр по камере» switched off
        # (`cam_frame` false, frames.cam_wanted): true / false or nothing
        if "framing_set" in s and s["framing_set"] is not True:
            s.pop("framing_set")
        if "cam_frame" in s and s["cam_frame"] is not False:
            s.pop("cam_frame")
        if s.get("cam_frame") is False and str(s.get("start_photo") or "").startswith("frame_") and (s.get("frame") or {}).get("auto"):
            for k in ("start_photo", "start_en", "frame"):   # switched off: the frame «Снять ролик» drew goes, the words shoot it
                s.pop(k, None)
        for k, known in (("lens", prompts.LENSES), ("aperture", prompts.APERTURES), ("emotion", prompts.EMOTIONS)):
            if k in s and s[k] not in known:   # «Объектив», «Диафрагма», «Эмоция»: a known pick or nothing («не задано»)
                s.pop(k)
        if "angles" in s:   # «6 ракурсов» (angles.py): the pictures offered, bare file names in the project
            s["angles"] = [{"key": str(x.get("key") or ""), "file": x["file"]} for x in s["angles"] or [] if isinstance(x, dict)
                           and isinstance(x.get("file"), str) and Path(x["file"]).name == x["file"] and x["file"] not in (".", "..")] \
                if isinstance(s["angles"], list) else []
            if not s["angles"]:
                s.pop("angles")
        if "facefix" in s:   # «Починить лица» (facefix.py): {mode, strength} or nothing
            ff = s["facefix"]
            from .. import facefix
            if not isinstance(ff, dict) or ff.get("mode", "far") not in facefix.MODES:
                s.pop("facefix")
            else:
                s["facefix"] = {"mode": ff.get("mode", "far"), "strength": round(min(1.0, max(0.0, float(ff.get("strength", 1.0)))), 2)}
    return p
