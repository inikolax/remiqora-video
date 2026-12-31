"""Krea 2 pictures: the graph's «Картинка» node (phase 9) and whatever else needs a still. Drawn on the video models'
worker (other_graphs.krea2: the official ComfyUI template's pipeline, Turbo, 8 steps, no guidance), its weights from
«Настройки» → Krea 2 (KREA_UNET / KREA_CLIP / KREA_VAE in the worker's folders), its LoRA from KREA_LORA_DIRS.
Until 2026-10-23 sd.cpp drew them; an A/B test found the worker 2-4 times faster with the same look and
every LoRA working (LoKr, txtfusion), so sd.cpp is gone.

The picture is made at the video's size (multiples of 16), so a scene started from it gets exactly its frame. One
model in the worker at a time: a video model in memory is put out first (as jobs.shoot does between models), the
writer's llama-server too; Krea stays in memory until another model is needed - the next pictures take ~3.5 s.
"""
from __future__ import annotations

import shutil
import time
import uuid
from pathlib import Path
from typing import Optional

from . import config, jobs, krea_loras, timings
from .engine import other_graphs
from .engine.comfy import COMFY, EngineError, output_files
from .llm import client as llm
from . import i18n

MODEL = "krea2"   # what COMFY.model says while Krea is in the worker
EDIT_NAMES = {"flux2": "FLUX.2 Klein", "flux3": "FLUX.3 Klein"}   # the pictures by reference (edit); COMFY.model says the key
TEXT_NAMES = {"krea2": "Krea 2", "moss": "MOSS Image", **EDIT_NAMES}   # the pictures from words (generate): FLUX draws them too, without references
TEXT_FAMILY = {"krea2": "krea", "moss": "moss", "flux2": "flux2", "flux3": ""}   # whose LoRA they take; FLUX.3 takes none


def text_model(pick: Optional[str] = None) -> str:
    """Which model draws from words: "krea2", "moss", "flux2" or "flux3" - `pick` (a «Картинка» node's own choice) or the general one
    (config.PIC_TEXT_MODEL, «Настройки» → «Общие»)."""
    if pick in TEXT_NAMES:
        return pick
    return config.PIC_TEXT_MODEL if config.PIC_TEXT_MODEL in TEXT_NAMES else MODEL


def text_name(pick: Optional[str] = None) -> str:
    return TEXT_NAMES[text_model(pick)]


def lora_family(lid: str) -> str:
    """Whose picture LoRA an id is: "flux2" and "moss" say it in front (loras.py), Krea's has nothing there (krea_loras.py)."""
    return next((f for f in ("flux2", "moss") if str(lid).startswith(f + ":")), "krea")


def text_family(pick: Optional[str] = None) -> str:
    """Whose LoRA the pictures from words take: "krea", "moss", "flux2" or "" (none: FLUX.3)."""
    return TEXT_FAMILY[text_model(pick)]


def text_key(pick: Optional[str] = None) -> list:
    """What of the model from words goes into a cached picture's key. Krea's keys stay as they were before MOSS."""
    if text_model(pick) in EDIT_NAMES:
        return edit_key(text_model(pick))
    if text_model(pick) == "moss":
        return [config.MOSS_UNET, "steps", config.MOSS_STEPS, "cfg", config.MOSS_CFG]
    return [config.KREA_UNET, *(["steps", config.KREA_STEPS] if config.KREA_STEPS != 8 else [])]


def edit_model(pick: Optional[str] = None) -> str:
    """Which model draws by reference: "flux2" or "flux3" - `pick` (a node's own choice) or the general one
    (config.PIC_REF_MODEL, «Настройки» → FLUX.3 Klein)."""
    if pick in EDIT_NAMES:
        return pick
    return config.PIC_REF_MODEL if config.PIC_REF_MODEL in EDIT_NAMES else "flux2"


def edit_name(pick: Optional[str] = None) -> str:
    return EDIT_NAMES[edit_model(pick)]


def edit_key(pick: Optional[str] = None) -> list:
    """What of the model by reference goes into a cached picture's key. FLUX.2's keys stay as they were before FLUX.3."""
    if edit_model(pick) == "flux3":
        return [config.FLUX3_UNET, "steps", config.FLUX3_STEPS]
    return [config.FLUX2_UNET, *(["steps", config.FLUX2_STEPS] if config.FLUX2_STEPS != 4 else [])]


def problem(model: Optional[str] = None) -> Optional[str]:
    """Why a picture can't be made from words (by the chosen model, or by `model`), or None."""
    from .models_page import has_file
    m = model or text_model()
    if m in EDIT_NAMES:
        return edit_problem(m)
    name, pre = TEXT_NAMES[m], "MOSS" if m == "moss" else "KREA"
    if m == "moss":
        if config.ENGINE == "remote":
            return i18n.L("MOSS Image пока рисует только на этом компьютере: выберите Krea 2 («Настройки» → MOSS Image → «Параметры»)",
                          "MOSS Image draws on this computer only so far: choose Krea 2 («Settings» → MOSS Image → «Parameters»)")
        if not (config.COMFY_DIR / "ComfyUI" / "comfy" / "text_encoders" / "moss_image.py").exists():
            return i18n.L("MOSS Image: ядро ComfyUI её не знает, нужна версия 0.47 или новее", "MOSS Image: the ComfyUI core doesn't know it, version 0.47 or newer is needed")
    missing = [getattr(config, k) for k in (f"{pre}_UNET", f"{pre}_CLIP", f"{pre}_VAE") if not has_file(k)]
    return i18n.L(f"{name}: нет файлов " + ", ".join(missing) + f" («Настройки» → {name})", f"{name}: missing files " + ", ".join(missing) + f" («Settings» → {name})") if missing else None


def project_loras(settings: dict, model: str) -> list[dict]:
    """«LoRA картинок» of a project (settings.pic_loras): "krea" - the model's from words (the heroes' portraits and tries,
    the places, a frame from words): the ones of the model chosen for them (text_family), none with FLUX.3; "flux2" - FLUX.2 Klein's (the scenes' start frames, a portrait's adjusted features). Given the
    whole project, also the ones its look and its heroes brought for that model (lora_catalog.pictures)."""
    if model == "krea":
        model = text_family()
        if not model:
            return []
    if isinstance(settings, dict) and "settings" in settings and "id" in settings:
        from . import lora_catalog
        return lora_catalog.pictures(settings, model)
    return [x for x in ((settings or {}).get("pic_loras") or {}).get(model) or [] if isinstance(x, dict) and x.get("id")]


def pick_loras(items) -> list[dict]:
    """LoRA picks as a form sends them: [{id, name, strength}], nothing else kept."""
    out = []
    for x in items or []:
        if isinstance(x, dict) and str(x.get("id") or "").strip():
            try:
                k = max(-5.0, min(5.0, float(x.get("strength", 0.8))))
            except (TypeError, ValueError):
                k = 0.8
            out.append({"id": str(x["id"]), "name": str(x.get("name") or "")[:200], "strength": k})
    return out[:8]


def pick_pic_loras(d) -> dict:
    """«LoRA картинок» as a form sends them: Krea 2's, MOSS Image's and FLUX.2 Klein's picks (project_loras)."""
    d = d if isinstance(d, dict) else {}
    return {k: v for k in ("krea", "moss", "flux2") if (v := pick_loras(d.get(k)))}


async def _lora_names(items: list[dict]) -> list[tuple[str, float]]:
    """The Krea LoRA as the worker lists them (a path under one of its LoRA folders) with their strengths."""
    use = krea_loras.resolve(items)
    if not use:
        return []
    names = await COMFY.lora_names()
    out = []
    for info, s in use:
        rel = next((n for n in names if Path(n.replace("\\", "/")).name == info.path.name
                    and str(info.path).replace("\\", "/").endswith(n.replace("\\", "/"))), None)
        if not rel:
            raise EngineError(i18n.L(f"Воркер не видит LoRA «{info.name}» ({info.path.parent}): папка LoRA Krea появится у него после перезапуска", f"The worker can't see LoRA «{info.name}» ({info.path.parent}): it will see the Krea LoRA folder after a restart"))
        out.append((rel, s))
    return out


async def ready(job: jobs.Job, model: str = MODEL) -> None:
    """The worker up with `model` as its own: the writer's server down, another model in memory out first (a picture here;
    facefix.py's anchor frames, always Krea's)."""
    if why := problem(model):
        raise EngineError(why)
    job.phase, job.step, job.steps = "starting", 0, config.MOSS_STEPS if model == "moss" else config.KREA_STEPS
    await llm.SERVER.stop()
    await COMFY.ensure()
    from .engine.worker import model_folders
    if getattr(COMFY, "folders", None) is not None and COMFY.folders != model_folders():
        job.phase = "starting"   # a weights or LoRA folder appeared since the worker started: it must know it
        await COMFY.stop()
        await COMFY.ensure()
    if getattr(COMFY, "model", "h3") != model:
        if COMFY.warm:
            job.phase = "loading"
            await COMFY.free()   # a video model is in memory: out with it first
        COMFY.model = model


def _out_prefix(dest: Path) -> str:
    """The worker's file name for a picture: unique per call. The same text, seed and size in another project gave
    ComfyUI's cached result - the file the first project had already moved away (2026-12-10: «[WinError 2]» on the
    second picture); a new name makes only the save run again, the cached sampling is reused."""
    return f"h3studio/pictures/{dest.stem}_{uuid.uuid4().hex[:6]}"


async def generate(job: jobs.Job, prompt: str, seed: int, w: int, h: int, dest: Path, loras: list[dict] = (),
                   pick: Optional[str] = None) -> list[str]:
    """One picture into `dest` from words by Krea 2, MOSS Image or FLUX (`pick`, else text_model()). `loras`: [{id, strength}] from that model's
    library; another model's are left out and said. -> notes about the LoRA (a key the worker could not put on the model)."""
    from . import lora_catalog
    model = text_model(pick)   # read once: the setting may change while the picture is drawn
    fam = TEXT_FAMILY[model]
    job.progress["drawer"] = TEXT_NAMES[model]   # the status bar's name
    notes = []
    own = [x for x in loras if lora_family(x["id"]) == fam]
    if len(own) < len(loras):
        notes = [i18n.L(f"LoRA от другой модели не подходят к {TEXT_NAMES[model]} — картинка нарисована без них",
                        f"Another model's LoRA don't fit {TEXT_NAMES[model]} - the picture is drawn without them")]
    if model in EDIT_NAMES:   # FLUX from the words alone: edit() without references
        await edit(job, prompt, [], seed, w, h, dest, own, model)
        return notes
    prompt = lora_catalog.with_triggers(prompt, own, fam)   # a catalogued LoRA's trigger, when it asks
    await ready(job, model)
    names = await (jobs.comfy_loras(job, own) if model == "moss" else _lora_names(own))

    def on_node(node: str) -> None:
        if ph := other_graphs.phase_of(node):
            job.phase = ph

    def on_progress(value: int, maximum: int, node: str) -> None:
        if node == "ksample":
            job.phase, job.step, job.steps = "sampling", value, maximum

    log = config.WORKER_LOG
    before = log.stat().st_size if log.exists() else 0
    t0, cold = time.time(), not COMFY.warm
    if model == "moss":
        graph = other_graphs.moss(prompt, w, h, seed, _out_prefix(dest), config.MOSS_UNET, config.MOSS_CLIP, config.MOSS_VAE, names)
    else:
        graph = other_graphs.krea2(prompt, w, h, seed, _out_prefix(dest), names,
                                   config.KREA_UNET, config.KREA_CLIP, config.KREA_VAE)
    files = output_files(await COMFY.run(graph, on_node, on_progress))
    png = next((f for f in files if f.endswith(".png")), None)
    if not png:
        raise EngineError(i18n.L(f"{TEXT_NAMES[model]} не сделала картинку", f"{TEXT_NAMES[model]} made no picture"))
    COMFY.warm = True
    timings.record(f"{model}:{w}x{h}", w, h, 1, len(names), time.time() - t0, cold)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(png, dest)
    text = log.read_bytes()[before:].decode("utf-8", "replace") if log.exists() else ""
    lost = text.count("lora key not loaded")
    return notes + ([i18n.L(f"LoRA: {lost} ключей не подошли к модели — часть LoRA не применилась", f"LoRA: {lost} keys didn't fit the model - part of the LoRA was not applied")] if lost else [])


def edit_problem(model: Optional[str] = None) -> Optional[str]:
    """Why a picture by reference can't be made (the files of the chosen model, or of `model`), or None."""
    from .models_page import has_file
    m = model or edit_model()
    missing = [getattr(config, k) for k in (f"{m.upper()}_{x}" for x in ("UNET", "CLIP", "VAE")) if not has_file(k)]
    return i18n.L(f"{EDIT_NAMES[m]}: нет файлов " + ", ".join(missing), f"{EDIT_NAMES[m]}: missing files " + ", ".join(missing)) if missing else None


async def edit(job: jobs.Job, prompt: str, refs: list[Path], seed: int, w: int, h: int, dest: Path, loras: list[dict] = (),
               pick: Optional[str] = None) -> None:
    """One picture into `dest` by FLUX.2 Klein or FLUX.3 Klein (`pick`, else edit_model()) from the reference pictures `refs` (the prompt calls them "the first
    image", "the second image"...): a scene's start frame with the hero's face from their photo. `loras`: [{id, strength}]
    from its library (loras.py, flux2:…); FLUX.3 draws without them and says so. The same worker rules as generate(): one model in memory, the writer's server down."""
    from . import lora_catalog
    model = edit_model(pick)   # read once: the setting may change while the picture is drawn
    if why := edit_problem(model):
        raise EngineError(why)
    job.progress["drawer"] = EDIT_NAMES[model]   # the status bar's name
    if model == "flux3" and loras:
        note = i18n.L("LoRA для FLUX.2 не подходят к FLUX.3 Klein — картинки нарисованы без них", "FLUX.2 LoRA don't fit FLUX.3 Klein - the pictures are drawn without them")
        if note not in job.progress.setdefault("notes", []):
            job.progress["notes"].append(note)
        loras = []
    prompt = lora_catalog.with_triggers(prompt, list(loras), "flux2")   # a catalogued LoRA's trigger, when it asks
    job.phase, job.step, job.steps = "starting", 0, config.FLUX3_STEPS if model == "flux3" else config.FLUX2_STEPS
    await llm.SERVER.stop()
    await COMFY.ensure()
    lora_names = await jobs.comfy_loras(job, list(loras))
    if getattr(COMFY, "model", "h3") != model:
        if COMFY.warm:
            job.phase = "loading"
            await COMFY.free()
        COMFY.model = model
    names = []
    for i, p in enumerate(refs[:config.FLUX2_MAX_REFS]):   # a scene's cast and its place, or two people and their outfits
        name = f"h3s_ref_{dest.stem}_{i}{p.suffix.lower()}"
        shutil.copyfile(p, config.COMFY_INPUT / name)
        names.append(name)

    def on_node(node: str) -> None:
        if ph := other_graphs.phase_of(node):
            job.phase = ph

    def on_progress(value: int, maximum: int, node: str) -> None:
        if node == "fsample":
            job.phase, job.step, job.steps = "sampling", value, maximum

    t0, cold = time.time(), not COMFY.warm
    if model == "flux3":
        graph = other_graphs.flux3_edit(prompt, names, w, h, seed, _out_prefix(dest), config.FLUX3_UNET, config.FLUX3_CLIP, config.FLUX3_VAE)
    else:
        graph = other_graphs.flux2_edit(prompt, names, w, h, seed, _out_prefix(dest), config.FLUX2_UNET, config.FLUX2_CLIP, config.FLUX2_VAE,
                                        lora_names)
    try:
        files = output_files(await COMFY.run(graph, on_node, on_progress))
    finally:
        for name in names:
            (config.COMFY_INPUT / name).unlink(missing_ok=True)
    png = next((f for f in files if f.endswith(".png")), None)
    if not png:
        raise EngineError(i18n.L(f"{EDIT_NAMES[model]} не сделала картинку", f"{EDIT_NAMES[model]} made no picture"))
    COMFY.warm = True
    timings.record(f"{model}:{w}x{h}", w, h, 1, len(lora_names), time.time() - t0, cold)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(png, dest)


def drawers() -> dict:
    """The graph's «Кто рисует»: every picture model -> why it can't draw now, or None."""
    return {**{m: problem(m) for m in TEXT_NAMES}, **{m: edit_problem(m) for m in EDIT_NAMES}}
