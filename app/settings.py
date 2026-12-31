"""The settings of the «Модели» and «Настройки» pages: data/settings.json on top of .env (phase 6).

Only these keys, each applied to the config module at once - everything reads config at call time, so no restart:
the H3 weights by role, the writer's default model and context, the folders and the tools' paths, two speed switches (H3_TE_AHEAD, COMFY_ATTENTION). A folder or an
engine path reaches the H3 worker at its next start (main.py stops an idle one). An empty path or folder list
takes the key back to its .env value (or the built-in default).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from . import config, fsio
from . import i18n

FILE = config.DATA_DIR / "settings.json"
NAMES = ("H3_UNET", "H3_TURBO_LORA", "H3_CLIP", "H3_VAE", "H3_AUDIO_VAE", "H3_REF_UNET", "H3_REF_LORA", "LLM_MODEL",
         # phase 10: the other video models' weights (videomodels.py)
         "WAN_UNET", "WAN_CLIP", "WAN_VAE", "LTX25_UNET", "LTX25_CLIP", "LTX25_VAE", "LTX25_AUDIO_VAE", "LTX25_UPSCALER",
         "LTX23_CKPT", "LTX23_CLIP", "LTX23_LORA", "LTX23_UPSCALER",
         "KREA_UNET", "KREA_CLIP", "KREA_VAE", "MOSS_UNET", "MOSS_CLIP", "MOSS_VAE",   # Krea 2, the pictures (picture.py)
         "FLUX2_UNET", "FLUX2_CLIP", "FLUX2_VAE", "FLUX3_UNET", "FLUX3_CLIP", "FLUX3_VAE")   # FLUX.2 Klein, the pictures by reference (frames.py)
FOLDERS = ("H3_MODEL_ROOTS", "LORA_DIRS", "LLM_DIRS", "KREA_LORA_DIRS", "LTX23_LORA_DIRS", "LTX25_LORA_DIRS", "WAN_LORA_DIRS", "MOSS_LORA_DIRS", "FLUX2_LORA_DIRS")
PATHS = ("H3_REF_DIR", "COMFY_DIR", "COMFY_PYTHON", "LLAMA_SERVER_BIN", "RIFE_BIN", "RTX_VSR")   # one folder or file
COMMANDS = ("FFMPEG", "FFPROBE")   # a path or a name on PATH
CONTEXTS = (8192, 16384, 32768)
# the models' parameters (the page's «Параметры»): key -> (type, min, max)
NUMBERS: dict[str, tuple[type, float, float]] = {"KREA_STEPS": (int, 1, 30), "MOSS_STEPS": (int, 1, 60), "MOSS_CFG": (float, 1.0, 8.0), "FLUX2_STEPS": (int, 1, 20), "FLUX3_STEPS": (int, 1, 50),
                                                 "FRAME_FACE_MIN": (float, 0.0, 1.0), "FRAME_TRIES": (int, 1, 6)}
# two switches (H3_TE_AHEAD on the H3 card's «Параметры», COMFY_ATTENTION on the «Настройки» page): key -> (off, on) as config holds them. H3_TE_AHEAD is a bool, COMFY_ATTENTION
# "sdpa" | "ck" (the page shows it as a switch: on = "ck"); the saved value wins over .env, which wins over the default
SWITCHES: dict[str, tuple[Any, Any]] = {"H3_TE_AHEAD": (False, True), "COMFY_ATTENTION": ("sdpa", "ck"),
                                        "PIC_REF_MODEL": ("flux2", "flux3")}   # who draws the pictures by reference (picture.edit)
# one of several: key -> its values as config holds them. PIC_TEXT_MODEL - who draws the pictures from words (picture.generate)
CHOICES: dict[str, tuple[str, ...]] = {"PIC_TEXT_MODEL": ("krea2", "moss", "flux2", "flux3")}
KEYS = (*NAMES, *FOLDERS, *PATHS, *COMMANDS, "LLM_CTX", *NUMBERS, *SWITCHES, *CHOICES)
ENGINE_KEYS = {"H3_MODEL_ROOTS", "LORA_DIRS", "KREA_LORA_DIRS", "LTX23_LORA_DIRS", "LTX25_LORA_DIRS", "WAN_LORA_DIRS", "MOSS_LORA_DIRS", "FLUX2_LORA_DIRS", "H3_REF_DIR", "COMFY_DIR", "COMFY_PYTHON", "COMFY_ATTENTION"}   # the worker reads them at start
# who shoots and draws, with which files, steps and CFG: a job keeps them from its start to its end (jobs._run, config.frozen)
RUN_KEYS = (*(k for k in NAMES if k != "LLM_MODEL"), *NUMBERS, *CHOICES, "PIC_REF_MODEL")
DEFAULTS = {k: getattr(config, k) for k in KEYS}   # .env or built-in, before settings.json


def _value(key: str, v: Any) -> Any:
    if key in FOLDERS:
        dirs = [Path(str(p).strip().strip('"')) for p in (v if isinstance(v, list) else str(v).splitlines()) if str(p).strip()]
        if not dirs:
            raise ValueError(i18n.L("Нужна хотя бы одна папка", "At least one folder is needed"))
        return dirs
    if key in PATHS or key in COMMANDS:
        s = str(v or "").strip().strip('"')
        if not s:
            raise ValueError(i18n.L("Нужен путь", "A path is needed"))
        if key == "FFMPEG":   # the montage needs ffmpeg 7+ (-/filter_complex): an older one is refused here, in words
            from .edit import ffmpeg_problem
            if problem := ffmpeg_problem(s):
                raise ValueError(problem)
        return Path(s) if key in PATHS else s
    if key in SWITCHES:
        off, on = SWITCHES[key]
        if isinstance(v, bool):
            return on if v else off
        if isinstance(v, str) and v.strip().lower() in (str(off).lower(), str(on).lower()):
            return on if v.strip().lower() == str(on).lower() else off
        raise ValueError(i18n.L(f"{key}: включено или выключено", f"{key}: on or off"))
    if key in CHOICES:
        if isinstance(v, str) and v.strip().lower() in CHOICES[key]:
            return v.strip().lower()
        raise ValueError(f"{key}: " + ", ".join(CHOICES[key]))
    if key == "LLM_CTX":
        if int(v) not in CONTEXTS:
            raise ValueError(i18n.L("Контекст: ", "Context: ") + ", ".join(map(str, CONTEXTS)))
        return int(v)
    if key in NUMBERS:
        kind, lo, hi = NUMBERS[key]
        x = kind(float(v))
        if not lo <= x <= hi:
            raise ValueError(i18n.L(f"{key}: от {lo:g} до {hi:g}", f"{key}: {lo:g} to {hi:g}"))
        return x
    if not isinstance(v, str) or not v.strip() or "/" in v or "\\" in v:
        raise ValueError(i18n.L("Нужно имя файла", "A file name is needed"))
    if key != "LLM_MODEL" and v.strip().lower().endswith(".gguf"):   # the worker has no ComfyUI-GGUF: a saved one falls back to .env
        raise ValueError(i18n.L("Воркер не грузит GGUF: нужен .safetensors", "The worker doesn't load GGUF: a .safetensors is needed"))
    return v.strip()


# «По умолчанию» (Settings -> «Общие», like Krea's own defaults): what a new video and a new canvas start from. Kept in
# settings.json under "defaults", apart from KEYS (they are not config values); "" / 0 - the studio decides as before
# (the first installed video model, Krea 2 for a picture from words, 16:9, 30 s, «Финал» on the home, «Черновик» on a canvas).
DEFAULT_LENGTHS = (15, 30, 45, 60, 300, 600)   # the home's story lengths (frontend lib/consts.ts LENGTHS)
DEFAULT_KEYS = ("video_model", "picture_model", "aspect", "seconds", "quality")


def _default_value(key: str, v: Any) -> Any:
    from . import videomodels
    if key == "seconds":
        x = int(v or 0)
        if x and x not in DEFAULT_LENGTHS:
            raise ValueError(i18n.L("Длина: ", "Length: ") + ", ".join(map(str, DEFAULT_LENGTHS)))
        return x
    v = str(v or "").strip()
    ok = {"video_model": lambda x: videomodels.offered(x), "picture_model": lambda x: x in ("krea2", "flux2"),
          "aspect": lambda x: x in ("16:9", "9:16", "1:1"), "quality": lambda x: x in ("draft", "final")}[key]
    if v and not ok(v):
        raise ValueError(i18n.L(f"Неизвестное значение: {v}", f"Unknown value: {v}"))
    return v


def defaults() -> dict:
    """The own defaults, each checked: a broken or gone value (a model no longer offered) reads as "" - the studio decides."""
    # the test scripts (tools/test_*.py) expect the studio's own choice, not this machine's saved defaults
    raw = {} if Path(sys.argv[0]).name.startswith("test_") else (saved().get("defaults") or {})
    out = {}
    for k in DEFAULT_KEYS:
        try:
            out[k] = _default_value(k, raw.get(k))
        except (ValueError, TypeError):
            out[k] = 0 if k == "seconds" else ""
    return out


def set_defaults(patch: dict) -> dict:
    """Check and save some of the own defaults; the whole set back. Raises ValueError with words for the page."""
    clean = {}
    for k, v in patch.items():
        if k not in DEFAULT_KEYS:
            raise ValueError(i18n.L(f"Неизвестная настройка: {k}", f"Unknown setting: {k}"))
        clean[k] = _default_value(k, v)
    data = saved()
    data["defaults"] = {**defaults(), **clean}
    fsio.write_text(FILE, json.dumps(data, ensure_ascii=False, indent=1))
    return defaults()


def _empty(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, list) and not any(str(x).strip() for x in v))


def _python_follows_dir() -> None:
    """COMFY_PYTHON set nowhere: it is COMFY_DIR's own, as config derives it (engine/.venv, or Desktop's inside its
    ComfyUI)."""
    if "COMFY_PYTHON" not in os.environ and "COMFY_PYTHON" not in saved():
        config.COMFY_PYTHON = config.engine_python(config.COMFY_DIR)


def saved() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def apply(values: dict) -> None:
    for k, v in values.items():
        if k in KEYS:
            try:
                setattr(config, k, _value(k, v))
            except (ValueError, TypeError):
                continue   # a broken entry in the file: the .env value stays
    _python_follows_dir()


def update(patch: dict) -> list[str]:
    """Check, apply and save; the keys that changed. An empty path or folder list = back to .env.
    Raises ValueError with a Russian message."""
    clean, reset = {}, []
    for k, v in patch.items():
        if k not in KEYS:
            raise ValueError(i18n.L(f"Неизвестная настройка: {k}", f"Unknown setting: {k}"))
        if (k in FOLDERS or k in PATHS or k in COMMANDS or k in NUMBERS or k in SWITCHES or k in CHOICES) and _empty(v):   # empty: back to .env or the default
            reset.append(k)
        else:
            clean[k] = _value(k, v)
            if k in NAMES and k != "LLM_MODEL":   # only what the page's list offers; .env stays free
                from .models_page import refuse
                if why := refuse(k, clean[k]):
                    raise ValueError(why)
    before = {k: getattr(config, k) for k in KEYS}
    data = saved()
    for k in reset:
        data.pop(k, None)
        setattr(config, k, DEFAULTS[k])
    data.update({k: [str(p) for p in v] if k in FOLDERS else str(v) if k in PATHS else v for k, v in clean.items()})
    fsio.write_text(FILE, json.dumps(data, ensure_ascii=False, indent=1))
    apply(clean)
    if "COMFY_PYTHON" in reset:
        _python_follows_dir()
    return [k for k in KEYS if getattr(config, k) != before[k]]


def _public(k: str, v: Any) -> Any:
    return [str(p) for p in v] if k in FOLDERS else str(v) if k in PATHS else v


def current() -> dict:
    return {k: _public(k, getattr(config, k)) for k in KEYS}


def own() -> list[str]:
    """The keys set on the page (the rest come from .env or the defaults)."""
    return [k for k in saved() if k in KEYS]


apply(saved())
