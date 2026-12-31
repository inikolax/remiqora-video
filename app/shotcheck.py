"""One shot's checks and retakes: shoot -> check -> retake -> pick, shared by the storyboard's «Снять ролик»
(render.run) and the canvas's «Сцена» (graph._make).

A new shot is measured by every check in CHECKS (checks.check_clip today: black frames, frozen, a jump inside, a
smear, the face against the start frame or the hero's portrait, an almost still shot with people). A severe problem,
a singer whose lips do not move (checks.mute) or a singer almost still (`still`) gets another take - a new seed
(SEED_STEP apart), or for the still singer the caller's own take (render.run: the same seed with a handheld camera) -
up to `budget` takes more; the better take is kept (checks.better, the livelier lips). The caller shoots a take (its
seed's shot) and records what was picked: render.run on the storyboard (`takes`, `seed`, `camera`), the canvas on the
scene node (`takes`, `take`) and next to the shots (RECORD).

New detectors (hands and fingers, extra or missing people, text and watermarks) register here (register): a function
(shot, Judge) -> [checks.Problem], the codes that ask for a retake, their names. A code not registered as severe is a
badge on the scene only.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

from . import checks, i18n

SEED_STEP = 7919            # a retake's seed: this far from the take before (remiqora-video's rule)
MAX_RETAKES = 3             # the canvas's «Пересъёмок» at most
PROJECT_RETAKES = 2         # the storyboard's «Запас на дубли» at most
RECORD = ".takes.json"      # next to a judged shot: what its run checked, why it was shot again, which take won


@dataclass
class Judge:
    """What a shot is judged against. `reference`: the face it should keep (a start frame, a Ref2VA photo);
    `hero`: the portrait of the one hero in it (judged instead, `framing` close or medium only); `people`: someone is
    in it (`still` counts); `stylized`: a drawn look (a quieter `still`); `cut_ok`: cuts inside are asked for;
    `singing`: set by the loop - a singer whose lips move is never `frozen`."""
    reference: Optional[Path] = None
    hero: Optional[Path] = None
    framing: Optional[str] = None
    people: bool = False
    stylized: bool = False
    cut_ok: bool = False
    singing: bool = False
    sings: bool = False   # a sung scene (its lips measured): the face must stay in it (`lost` counts)


def retake_budget(settings: dict) -> int:
    """«Запас на дубли»: how many more takes of a scene the storyboard's shooting may make by itself when a check says no
    (the project's settings.retake_budget: 0, 1 or 2; one unless it was chosen)."""
    try:
        return max(0, min(PROJECT_RETAKES, int(settings.get("retake_budget", 1))))
    except (TypeError, ValueError, OverflowError):
        return 1


@dataclass
class Check:
    """A detector of the loop: `run(shot, judge)` -> its problems (checks.Problem), on a worker thread."""
    name: str
    run: Callable[[Path, Judge], list]


CHECKS: list[Check] = []


def register(check: Check, severe: tuple[str, ...] = (), names: Optional[dict[str, tuple[str, str]]] = None) -> None:
    """A detector into the loop. `severe`: its codes that ask for a retake; `names`: code -> (ru, en) for the badge."""
    CHECKS[:] = [c for c in CHECKS if c.name != check.name] + [check]
    checks.SEVERE.update(severe)
    checks._NAMES.update(names or {})


def _clip(mp4: Path, j: Judge) -> list:
    """checks.check_clip as the storyboard has it: `still` by the framing and the style, no `frozen` on a singer, no
    `cut` where cuts are asked for."""
    found = checks.check_clip(mp4, j.reference, j.hero, j.framing, j.people)
    found = checks.calm(found, j.framing, j.stylized)
    return [p for p in found if not (j.singing and p.code == "frozen") and not (j.cut_ok and p.code == "cut")
            and not (p.code == "lost" and not (j.sings or j.framing in LOST_ALWAYS))]


# `lost` (the face gone by the end): a sung scene always; any other scene only as a close-up, where the face is the shot
# (night trial 2026-12-12: a story's waist-up shots cut the boy's head off at the top) - a medium shot may turn away
LOST_ALWAYS = ("close", "medium_close")


register(Check("clip", _clip))


async def problems(mp4: Path, j: Judge) -> list:
    """Every registered check of a shot; a check that fails is no problem (a check is a bonus, never a blocker)."""
    found: list = []
    for c in CHECKS:
        try:
            found += await asyncio.to_thread(c.run, mp4, j)
        except Exception:  # noqa: BLE001
            continue
    return found


@dataclass
class Outcome:
    """The loop's answer: the shot that goes into the video, its seed, its problems (None: a cached shot, not checked
    now), its lips; `seeds` - the seeds shot (the first, then the retakes' new seeds); `cam` - "handheld" when the
    caller's still take won; `log` - each retake: why, its seed, whether it was kept; `takes` - every take judged
    (seed, shot, problems); `seen` - the board's badge of the chosen take."""
    shot: dict
    seed: int
    found: Optional[list]
    lips: Optional[float]
    seeds: list[int]
    cam: Optional[str] = None
    log: list[dict] = field(default_factory=list)
    takes: list[dict] = field(default_factory=list)
    seen: Optional[list] = None


def _codes(found: Optional[list], severe_only: bool = False) -> list[str]:
    return list(dict.fromkeys(p.code for p in found or [] if p.severe or not severe_only))


async def run(shot: dict, seed: int, judge: Judge, retake: Callable[[int], Awaitable[dict]], budget: int = 1,
              lips: Optional[Callable[[Path], Awaitable[Optional[float]]]] = None, still: bool = False,
              still_take: Optional[Callable[[int], Awaitable[dict]]] = None, hopeless: bool = False,
              note: Callable[[Optional[str], Optional[str]], Any] = lambda text, key: None) -> Outcome:
    """The checks and retakes of a shot just made (`shot`: render.shoot_scene's answer, `seed` its seed).
    `retake(seed)` shoots another take; `budget` - how many more takes at most (0: checks only, a badge); `lips` - a
    singer's lips measure; `still` - an almost still shot is shot again (a clip's singer); `still_take(seed)` - that
    take made the caller's way (render.run: handheld, the same seed) instead of a new seed; `hopeless` - the start frame
    already misses the hero: a `hero` miss alone is not shot again (another seed starts from the same face).
    `note(text, key)`: the progress row (text None: done, the key of the take kept). A cached shot is not judged
    again: what was found when it was shot (checks.saved) is its badge."""
    first = seed
    out = Outcome(shot=shot, seed=seed, found=None, lips=None, seeds=[seed])
    if shot.get("cached"):
        out.seen = _seen(None, shot, judge)
        return out
    left = max(0, int(budget))

    def next_seed() -> int:
        return first + len(out.seeds) * SEED_STEP

    def merged(again: dict) -> dict:
        return {**again, "seconds": out.shot.get("seconds", 0) + again.get("seconds", 0)}

    # «не поёт»: a singer's lips that do not move on the voice - another seed, the livelier lips go into the video
    out.lips = await lips(shot["mp4"]) if lips else None
    out.takes.append({"seed": seed, "shot": shot, "lips": out.lips})
    while out.lips is not None and checks.mute(out.lips) and left:
        note(i18n.L("губы не двигаются — переснимаю", "the lips don't move, shooting again"), None)
        s2 = next_seed()
        again = await retake(s2)
        lips2 = await lips(again["mp4"]) if lips else None
        left -= 1
        out.seeds.append(s2)
        out.takes.append({"seed": s2, "shot": again, "lips": lips2})
        kept = (lips2 or 0) > out.lips
        out.log.append({"why": ["mute"], "seed": s2, "kept": kept})
        if kept:
            out.shot, out.seed, out.lips = merged(again), s2, lips2
        note(None, out.shot["key"])

    judge.singing = out.lips is not None and not checks.mute(out.lips)
    judge.sings = out.lips is not None
    out.found = await problems(out.shot["mp4"], judge)
    for t in out.takes:   # the takes judged so far: the one kept has its problems now
        if t["shot"] is out.shot or t["seed"] == out.seed:
            t["found"] = out.found

    # a severe problem: another seed, the take with fewer and lighter problems goes into the video
    while out.found and checks.severe(out.found) and left and not (hopeless and all(p.code == "hero" for p in out.found if p.severe)):
        note(", ".join(dict.fromkeys(checks.name(p.code) for p in out.found if p.severe)) + i18n.L(" — переснимаю", ", shooting again"), None)
        s2 = next_seed()
        why = _codes(out.found, True)
        again = await retake(s2)
        found2 = await problems(again["mp4"], judge)
        left -= 1
        out.seeds.append(s2)
        out.takes.append({"seed": s2, "shot": again, "found": found2})
        kept = checks.better(found2, out.found)
        out.log.append({"why": why, "seed": s2, "kept": kept, "found": _codes(found2)})
        if kept:
            out.shot, out.seed, out.found = merged(again), s2, found2
        note(None, out.shot["key"])

    # formula 3, a clip's singer almost still: one more take, the livelier one goes into the video
    if out.found and left and still and any(p.code == "still" for p in out.found):
        hand = still_take is not None
        note(i18n.L("почти не движется — переснимаю", "almost still, shooting again") + (i18n.L(" с камерой с рук", " handheld") if hand else ""), None)
        s2 = out.seed if hand else next_seed()
        again = await (still_take(s2) if hand else retake(s2))
        found2 = await problems(again["mp4"], judge)
        left -= 1
        if not hand:
            out.seeds.append(s2)
        out.takes.append({"seed": s2, "shot": again, "found": found2, **({"cam": "handheld"} if hand else {})})
        kept = checks.better(found2, out.found)
        out.log.append({"why": ["still"], "seed": s2, "kept": kept, "found": _codes(found2), **({"cam": "handheld"} if hand else {})})
        if kept:
            if hand:
                out.cam = "handheld"
            out.shot, out.seed, out.found = merged(again), s2, found2
            if lips:
                out.lips = await lips(out.shot["mp4"])
        note(None, out.shot["key"])
    out.seen = _seen(out.found, out.shot, judge)
    return out


def _seen(found: Optional[list], shot: dict, judge: Judge) -> Optional[list]:
    """The board's badge of a shot: its problems (public form), `still` by its line, no `cut` where cuts are asked for."""
    seen = checks.calm(checks.public(found) if found is not None else checks.saved(shot["mp4"]), judge.framing, judge.stylized)
    if seen and judge.cut_ok:
        seen = [p for p in seen if p.get("code") != "cut"]
    return seen or None


def record(out: Outcome, budget: int) -> None:
    """What the run of a scene found, next to each take it judged (<key>.takes.json): the take's own badge and the
    run's story (the checks run, the retakes and why, the take kept) - the canvas's scene card reads it."""
    log = [{**x, "names": [checks.name(c) for c in x["why"]]} for x in out.log]   # the board says why in the interface's language
    run_ = {"checks": [c.name for c in CHECKS], "budget": budget, "chosen": out.seed, "log": log,
            **({"cam": out.cam} if out.cam else {})}
    for t in out.takes:
        mp4 = Path(t["shot"]["mp4"])
        found = t.get("found")
        seen = checks.public(found) if found is not None else None
        if found is not None and t["shot"] is out.shot:
            seen = out.seen
        try:
            mp4.with_suffix(RECORD).write_text(json.dumps({"seed": t["seed"], "seen": seen, **({"lips": round(t["lips"], 4)} if t.get("lips") is not None else {}),
                                                           "run": run_}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass


def recorded(mp4: Optional[Path]) -> Optional[dict]:
    """The record next to a shot (record), None when its scene was never judged by the loop."""
    if not mp4:
        return None
    try:
        return json.loads(Path(mp4).with_suffix(RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
