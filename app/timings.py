"""How long a scene really takes on this machine: every fresh shot is recorded, estimates come from the recent ones.

A record: quality, the frame's pixels, the frame count, the number of LoRA, the seconds, and whether ComfyUI had to
start / load the model first (a cold shot also pays the model load, ~10-40 s). An estimate takes the median seconds
per megapixel-frame of the last warm shots of that quality and scales it to the asked size; the cold overhead is the
median difference between cold and warm shots. Until there are records, the 2026-10-21 measurements stand in.

Records belong to the card that made them ("e": "local", or the rented card's name - a RTX PRO 6000 does a warm scene
in 20 s, a 4090 in 100-115 s), and an estimate uses only its own card's records. Records from before the key are local.
"""
from __future__ import annotations

import json
import statistics
import threading
import time

from . import config, fsio
from .engine import graphs

FILE = config.DATA_DIR / "timings.json"
KEEP = 40    # of each card and each quality of each model: a night of H3 does not push out LTX's few records
# seconds per 5 s scene (124 frames), int8, warm, RTX 4080 - measured 2026-10-21
BASE = {"draft": (960 * 544, 95.0), "final": (1344 * 768, 271.0)}
COLD = 25.0
COLD_REMOTE = 120.0   # a rented card, none measured yet: the weights come from the network volume (206 s vs 20 s warm on a PRO 6000)
_lock = threading.Lock()


def engine_key() -> str:
    """The card the next scene runs on: "local", or the cloud server's GPU name (a server of one's own: "server")."""
    if config.ENGINE != "remote":
        return "local"
    try:
        from .cloud import state
        d = state.load()
        if d["mode"] == "cloud":
            return (d.get("pod") or {}).get("gpu_name") or "cloud"
    except Exception:
        pass
    return "server"


def _mine(quality: str) -> list[dict]:
    e = engine_key()
    return [r for r in _load() if r["q"] == quality and r.get("e", "local") == e]


def _load() -> list[dict]:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def record(quality: str, width: int, height: int, length: int, loras: int, seconds: float, cold: bool) -> None:
    with _lock:
        rows = _load()
        rows.append({"q": quality, "px": width * height, "frames": length, "loras": loras, "s": round(seconds, 1),
                     "cold": cold, "e": engine_key(), "t": int(time.time())})
        fsio.write_text(FILE, json.dumps(_newest(rows, KEEP, lambda r: (r.get("e", "local"), r["q"])), indent=0))


def _newest(rows: list[dict], n: int, key) -> list[dict]:
    """The last `n` rows of every key, in their order."""
    seen: dict = {}
    out = []
    for r in reversed(rows):
        k = key(r)
        seen[k] = seen.get(k, 0) + 1
        if seen[k] <= n:
            out.append(r)
    return out[::-1]


def _rate(rows: list[dict]) -> float:
    """Median seconds per (pixel * frame)."""
    return statistics.median(r["s"] / (r["px"] * r["frames"]) for r in rows)


def scene_seconds(quality: str, width: int, height: int, length: int = 124, base: float | None = None) -> float:
    """`quality` is a timings key (videomodels.timing_key: H3's draft / final / draft_ref, another model's
    "ltx25:draft"); `base` - that model's guess for this size until it is measured here."""
    rows = _mine(quality)
    warm = [r for r in rows if not r["cold"]][-12:]
    if warm:
        return _rate(warm) * width * height * length
    if base is not None:
        return base
    px, secs = BASE.get(quality.split("_")[0], BASE["draft"])
    if quality.endswith("_ref"):
        secs *= 0.7   # Ref2VA: 4 turbo steps instead of 8, but the photo's tokens ride along every step
        if quality.startswith("final") and graphs.ref_lora_768_here():
            secs *= 2   # the final one runs the 768p LoRA's 8 steps (GPU 2026-11-10: 255-300 s against 157 s for 4)
    return secs * (width * height / px) * (length / 124)


def cold_seconds(quality: str) -> float:
    rows = _mine(quality)
    cold, warm = [r for r in rows if r["cold"]][-6:], [r for r in rows if not r["cold"]][-12:]
    if cold and warm:
        return max(0.0, statistics.median(r["s"] / (r["px"] * r["frames"]) for r in cold) * statistics.median(r["px"] * r["frames"] for r in cold)
                   - _rate(warm) * statistics.median(r["px"] * r["frames"] for r in cold))
    return COLD if engine_key() == "local" else COLD_REMOTE


def samples(quality: str) -> int:
    return sum(1 for r in _mine(quality) if not r["cold"])


# What a shoot costs on top of its scenes: the checks and the automatic retakes (shotcheck.run), and «Сделать ролик»'s
# rounds of reshooting the faces unlike the hero's (autopilot._faces). A record is one shoot of one model: `n` scenes
# shot anew, `base` - the seconds of their first takes, `extra` - the checks and the retakes, at the budget `b`; or
# `faces` - the seconds of the face rounds. The estimate's «с запасом на дубли» is these against the base.
SHOOTS_FILE = config.DATA_DIR / "shoot_timings.json"
SHOOTS_KEEP = 40                         # shoots of each card and model
RETAKES_GUESS, FACES_GUESS = 0.12, 0.05  # until they are measured: 7 % of the scenes had a second take (2026-12-31), and the checks
GUESS_SCENES = 10                        # the guess weighs as much as this many measured scenes
BUDGETS = {0: 0.0, 1: 1.0, 2: 1.5}       # how much of one retake's share a budget of 0 / 1 / 2 retakes takes: few scenes need the second
ENOUGH = 5                               # fewer warm shots or shot scenes than this: the time is said as «примерно»


def _load_shoots() -> list[dict]:
    try:
        return json.loads(SHOOTS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def record_shoot(model: str, scenes: int, base: float, extra: float = 0.0, budget: int = 1, faces: float | None = None) -> None:
    """A shoot of `model` ended: `extra` seconds of checks and retakes over `base` - or, `faces` given, its face rounds."""
    if scenes < 1 or base <= 0:
        return
    row = {"m": model, "e": engine_key(), "n": scenes, "base": round(base, 1), "t": int(time.time()),
           **({"faces": round(faces, 1)} if faces is not None else {"extra": round(extra, 1), "b": budget})}
    with _lock:
        rows = _load_shoots() + [row]
        fsio.write_text(SHOOTS_FILE, json.dumps(_newest(rows, SHOOTS_KEEP, lambda r: (r.get("e"), r["m"], "faces" in r)), indent=0))


def spare(model: str, budget: int = 1, faces: bool = False) -> tuple[float, int]:
    """(the share of a shoot's time to add for retakes - and the face rounds with `faces` -, the scenes it was measured
    on) for `model` on this card: 0.15 is 15 % on top."""
    e = engine_key()
    rows = [r for r in _load_shoots() if r.get("m") == model and r.get("e") == e]

    def share(mine: list[dict], took, guess: float) -> float:
        n, base = sum(r["n"] for r in mine), sum(r["base"] for r in mine)
        w = GUESS_SCENES * base / n if n else 1.0
        return (sum(map(took, mine)) + guess * w) / (base + w)
    shot = [r for r in rows if "extra" in r and BUDGETS.get(r.get("b", 1))]
    out = share(shot, lambda r: r["extra"] / BUDGETS[r.get("b", 1)], RETAKES_GUESS) * BUDGETS.get(budget, 1.0)
    if faces:
        out += share([r for r in rows if "faces" in r], lambda r: r["faces"], FACES_GUESS)
    return round(out, 4), sum(r["n"] for r in shot)


# The writer's new storyboard: seconds a scene, the model's start among them, from this machine's last ones. A fixed
# 4 s a scene was a 12B model's; a 24B one that spills out of the video memory wrote a 10-scene clip in 198 s, and the
# job's bar stood at 99 % for minutes (2026-10-29).
WRITER_FILE = config.DATA_DIR / "writer_timings.json"
WRITER_KEEP = 40


def _load_writer() -> list[dict]:
    try:
        return json.loads(WRITER_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def record_writer(writer: dict, scenes: int) -> None:
    """A storyboard written (the plan's `writer`: model, seconds, cached calls) - not one taken from the LLM cache."""
    if not scenes or writer.get("cached") or not writer.get("seconds"):
        return
    with _lock:
        rows = _load_writer()
        rows.append({"model": writer.get("model"), "scenes": scenes, "s": round(float(writer["seconds"]), 1), "t": int(time.time())})
        fsio.write_text(WRITER_FILE, json.dumps(rows[-WRITER_KEEP:], indent=0))


def writer_seconds(model: str, scenes: int, base: float) -> float:
    """A new storyboard of `scenes` by `model` (its name): this model's last ones, else any model's, else `base`."""
    rows = _load_writer()
    mine = [r for r in rows if r["model"] == model][-8:] or rows[-8:]
    if not mine:
        return base
    return statistics.median(r["s"] / r["scenes"] for r in mine) * scenes
