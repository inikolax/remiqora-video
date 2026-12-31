"""A project's storyboard -> the video: the scenes shot as a chain, cached, assembled with sound, upscaled by RTX.

Chain: a "new" scene is text-to-video; a "continue" scene is image-to-video from the previous scene's last frame -
the PNG the graph saves straight from the decoder (no mp4 round trip).
Cache: every shot is projects/<id>/scenes/<key>.mp4 (+ .png, its last frame), the key a hash of everything that makes
it: the prompt, seed, size, length, the model, the LoRA and the start frame. Edit scene k and only k changes key - and
the continuations after it, because their start frame (k's last frame) is new. A second run without edits takes all
from the cache.
Assembly (ffmpeg, as in make_h3_long.py): a continuation's first frame repeats the previous last one, so it is cut;
the sound joins with a 0.15 s crossfade, then `apad` + `-shortest` so the crossfades don't cut the tail.
Music (music.py): the user's own track over the assembled video, before the upscale.
Upscale: NVIDIA RTX Video Super Resolution (rtx_vsr.exe: raw RGBA frames on stdin -> stdout) to 1080p.
Phase 10: the project's video model (videomodels.py, settings.video_model) - H3, WAN 2.2 5B, LTX 2.5, LTX 2.3. Its card
gives the size, the frames, the timing; its graph shoots; the prompt is rewritten for it (videomodels.adapt) and that is
what the key hashes. A model without sound gets a silent track, so the assembly and the montage need no other way. LTX
2.3 with «Снимать под трек» (settings.track_sync) makes every scene to its own piece of the project's track: the piece
that plays where the scene stands in the video; the video's sound is then the track itself.
"""
from __future__ import annotations

import asyncio
import functools
import hashlib
import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Callable, Optional

from . import checks, comfy_inputs, config, console, fsio, i18n, jobs, lora_catalog, music, post, proc, projects, shotcheck, timings, videomodels
from . import loras as lora_lib
from .engine import graphs
from .engine.comfy import EngineDown, EngineError, Interrupted
from .planner import model_prompts, prompts

EDGE = 0.03   # the sound's fade at a join of the graph's «Склейка», against clicks (edit.EDGE)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def size(settings: dict, c: Optional[videomodels.Card] = None) -> tuple[int, int]:
    """The frame of the video (the project's model), or of a scene shot with another model `c`."""
    c = c or videomodels.of(settings)
    return videomodels.own_size(settings, c) or videomodels.size(c, graphs.ASPECTS[settings.get("aspect", "16:9")], settings.get("quality", "draft"))


PICTURE_MP = 0.85   # a picture is never smaller than this (megapixels of 1024 * 1024): an own frame set small by hand


def picture_size(settings: dict, c: Optional[videomodels.Card] = None) -> tuple[int, int]:
    """The size a picture is drawn at - a scene's start frame, the hero's portrait, a place: the final frame of the
    project's model (or of the scene's, `c`) whatever the quality, as the graph's «Картинка» (2e75e55). At the draft's
    960×544 the face of a medium shot was a few dozen pixels and the final scene started from a picture blown up 1.4
    times; fit_frame brings it to any scene's frame. An own frame under PICTURE_MP keeps its
    shape, drawn bigger."""
    w, h = size({**settings, "quality": "final"}, c)
    if w * h >= PICTURE_MP * 1024 * 1024:
        return w, h
    return videomodels.canvas(w / h, PICTURE_MP, 64)


def scene_length(settings: dict, seconds: float = 5, c: Optional[videomodels.Card] = None) -> int:
    """A storyboard scene's frames for the project's model or `c` (5 s: H3 124, LTX / WAN 121)."""
    return videomodels.frames(c or videomodels.of(settings), seconds)


def one_scene(settings: dict, quality: str, w: int, h: int, length: int, ref: bool = False,
              c: Optional[videomodels.Card] = None) -> float:
    """Seconds of one warm scene of the project's model (or `c`) at this size (measured here, or the card's guess)."""
    c = c or videomodels.of(settings)
    if c.id == "h3":
        return timings.scene_seconds(quality + ("_ref" if ref else ""), w, h, length)
    cw, ch = videomodels.size(c, 16 / 9, quality)
    base = c.base.get(quality, c.base["draft"]) * (w * h) / (cw * ch) * length / videomodels.frames(c, 5)
    return timings.scene_seconds(videomodels.timing_key(c, quality), w, h, length, base)


# ---------- a scene's own model and length (phase 11) ----------
def scene_card(plan: dict, settings: dict, s: dict) -> videomodels.Card:
    """The model a scene is shot with: its chain's - the `model` of the new scene that opened it - else the video's.
    A continuation goes on in its chain's model: its start frame is that model's picture."""
    head = prompts.opener_of(plan, s) or s
    return videomodels.card(head.get("model") or settings.get("video_model"))


def scene_seconds(s: dict) -> float:
    """A scene's length in the video: its own (`seconds`: a clip's scene cut on the bars, a 10 s grid's) or 5 s."""
    try:
        return max(0.5, float(s.get("seconds") or 5))
    except (TypeError, ValueError):
        return 5.0


def preroll(plan: dict, s: dict, length: Optional[int] = None) -> int:
    """The frames a clip's scene from a picture is shot before its bar (clip.preroll, a clip made since 2026-10-30;
    planner/clip.PREROLL): i2v's first frames are the still picture, the montage starts the scene after them and its
    piece of the track starts that much earlier. Never before the song's start; 0 for anything else. `length`: the
    shot's frames (scene_spec) - a shot the model's limit kept shorter than its bar and the preroll (WAN 5B's 5 s under
    a 5 s scene) has only what is left before the bar, so the scene still ends on it and nothing after it slips; a shot
    long enough keeps the whole preroll (scene_spec's length is made with it)."""
    n = (plan.get("clip") or {}).get("preroll")
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0 or not prompts.starts_from_photo(s):
        return 0
    return preroll_fit(n, float(plan["clip"].get("from") or 0) + float(s.get("start") or 0),
                       float(s.get("start") or 0), float(s.get("end") or 0), length)


def preroll_fit(n: int, at: float, start: float, end: float, length: Optional[int] = None) -> int:
    """preroll's frames: `n` asked, the scene's bar at `at` in the song (never before the song's start), its bar
    `start`-`end` (in the same time the scene's own frames are counted in); `length` - the shot's frames, a shot
    shorter than its bar and the preroll keeps only what is left before the bar. The graph's «Сцена» of a clip (its
    `cut.pre`, graph.scene_frames) is fitted the same."""
    n = max(0, min(n, int(at * graphs.FPS + 1e-6)))
    if length is not None:
        bar = round(end * graphs.FPS) - round(start * graphs.FPS)
        n = max(0, min(n, length - bar))
    return n


def scene_spec(plan: dict, settings: dict, s: dict) -> tuple[videomodels.Card, int, int, int]:
    """(model, width, height, frames) of a scene's shot. A clip's scene is shot up to its model's frame grid and cut
    on the bar in the montage (a scene from a picture with its preroll before it). An imported shot (its chain on an
    imported model) keeps the frames it was made with (`frames`: Remiqora shot a little longer than our grid, and the
    montage places a continuation after the whole shot)."""
    c = scene_card(plan, settings, s)
    w, h = size(settings, c)
    if c.shoots_as and str(s.get("frames") or "").isdigit():
        return c, w, h, int(s["frames"])
    return c, w, h, scene_length(settings, scene_seconds(s) + preroll(plan, s) / graphs.FPS, c)


def sync_track(proj: dict) -> Optional[dict]:
    """The track the scenes are shot to («Снимать под трек» on, the track's file there), else None. Only a scene whose
    model can (LTX 2.3) takes it - see scene_track."""
    st = proj.get("settings") or {}
    tr = st.get("track")
    if not (st.get("track_sync") and tr):
        return None
    if not (videomodels.of(st).track or any(videomodels.card(s.get("model")).track for s in (proj.get("plan") or {}).get("scenes") or [])):
        return None
    return tr if (projects.folder(proj["id"]) / tr["file"]).exists() else None


def track_starts(plan: dict, lengths: list[int], offset: float) -> list[float]:
    """Where each scene's piece of the track begins: the scene's place in the video. A clip (plan.clip) cuts every scene
    on its bar, so its place is its `start`; a storyboard plays the shots whole (a continuation's first frame is cut -
    it repeats the last one before it)."""
    scenes = plan.get("scenes") or []
    if plan.get("clip"):
        # on its bar, to the song's own time (not the frame: a key made that way stays); a continuation where it plays
        places = clip_places(plan, lengths)
        return [round(offset + (places[k] / graphs.FPS if places[k] != round(float(s.get("start") or 0) * graphs.FPS)
                                else float(s.get("start") or 0)), 4) for k, s in enumerate(scenes)]
    out, t = [], 0
    for k, s in enumerate(scenes):
        cut = 1 if s.get("kind") == "continue" and k else 0
        out.append(round(offset + (t - cut) / graphs.FPS, 4) if t else round(offset, 4))
        t += lengths[k] - cut
    return out


def clip_places(plan: dict, lengths: list[int]) -> list[int]:
    """Where a clip's scenes' shots begin in the video, in frames: on their bars - but a continuation of the scene just
    before it goes on from that whole shot (its first frame cut), wherever its bar is: the shot it starts from is
    played to its last frame. The montage (edit.resolve) places it the same, its track piece starts there, and it
    ends on its own bar, so nothing after it slips. A scene with a preroll begins that many frames before its bar."""
    scenes, out = plan.get("scenes") or [], []
    for k, s in enumerate(scenes):
        if k and s.get("kind") == "continue" and prompts.from_of(plan, s) is scenes[k - 1]:
            out.append(out[k - 1] + lengths[k - 1] - 1)
        else:
            out.append(round(float(s.get("start") or 0) * graphs.FPS) - preroll(plan, s, lengths[k]))
    return out


NO_VOICE_SHOTS = ("perform", "insert")   # a clip's scenes where nobody sings: shot to the song without its voice


def scenes_muted(proj: dict, plan: dict) -> bool:
    """True when the video's own scene sound is dropped in the montage: a clip made to a song (plan.clip.song) or a
    track with «звук сцен» at 0. A track at any other level is mixed with the scenes' sound - kept."""
    if (plan.get("clip") or {}).get("song"):
        return True
    tr = (proj.get("settings") or {}).get("track")
    return bool(tr) and float(tr.get("scene_volume", 1.0) or 0.0) <= 0.0


def scene_track(proj: dict, c: videomodels.Card, plan: Optional[dict] = None, s: Optional[dict] = None) -> Optional[Path]:
    """The track file a scene of model `c` is shot to, or None. With the scene (`plan`, `s`): a clip's performance or
    insert gets the song without its voice (song.no_vocals) - the model makes every face sing
    what it hears, and these faces must not; a shot made to the whole song before stays (preview's `tracks`)."""
    sync = sync_track(proj)
    if not (sync and c.track):
        return None
    if plan is not None and s is not None and plan.get("clip") and s.get("shot") in NO_VOICE_SHOTS and plan["clip"].get("song"):
        from . import song
        if (nv := song.no_vocals(plan["clip"]["song"])):
            return nv
    return projects.folder(proj["id"]) / sync["file"]


_sha_memo: dict[tuple, str] = {}


def file_sha(p: Path) -> str:
    """sha1 of a file's bytes, remembered while its size and time stay (the graph's state asks for 120 start frames
    on every save)."""
    st = p.stat()
    k = (str(p), st.st_size, st.st_mtime_ns)
    if k not in _sha_memo:
        if len(_sha_memo) > 4000:
            _sha_memo.clear()
        _sha_memo[k] = hashlib.sha1(p.read_bytes()).hexdigest()
    return _sha_memo[k]


def ref_extra(ref: Optional[dict]) -> Optional[list]:
    """What a scene's reference LoRA (graph: ID-LoRA, its voice) adds to its key: the LoRA, its strength, the voice's
    bytes and piece, how strongly it is held."""
    if not ref:
        return None
    i = lora_lib.get(ref["lora"]["id"])
    return ["id-lora", ref["lora"]["id"], i.size_mb if i else None, round(float(ref["lora"]["strength"]), 3), file_sha(ref["voice"]),
            round(float(ref["from"]), 3), round(float(ref["secs"]), 3), round(float(ref["identity"]), 3)]


def scene_key(prompt: str, seed: int, w: int, h: int, length: int, loras: list[dict], start: Optional[Path],
              refs: list[Path] = (), model: str = "h3", track: Optional[Path] = None, track_start: float = 0.0,
              ref: Optional[dict] = None, end: Optional[Path] = None, legacy: bool = False,
              fit: Optional[tuple[int, int, int, int]] = None, audio: Optional[Path] = None, audio_from: float = 0.0) -> str:
    """The cache key of a shot. H3's keys are what they were before phase 10; another model hashes its own weights and
    recipe and the prompt it really gets (videomodels.adapt), LTX 2.3 to a track - the track's bytes and where its
    piece begins, with a reference LoRA (ID-LoRA) - ref_extra, with an end frame (flf2v) - its bytes; without them
    the key is what it was. `fit` (start_crop): the start photo cut to another rectangle than the centre one - the
    shot is another, so its key is another (a photo the centre already frames keeps its key). `audio` (H3 only): the
    sound the scene is drawn under (graphs.scene) - its bytes and where its piece begins; without it the key is what it
    was."""
    c = videomodels.card(model)
    fit = list(fit) if fit else None
    if c.id != "h3":   # its own LoRA only (loras.py); none - the key as it was before LTX had LoRA
        own = sorted((x["id"], round(float(x["strength"]), 3)) for x in lora_lib.for_model(loras, videomodels.shooter(c).id))
        speed = lora_lib.slow_speed(loras) if videomodels.shooter(c).id == "ltx25" else 1.0
        parts = [videomodels.adapt(c, prompt, legacy), seed, w, h, length, c.id, c.recipe, *(getattr(config, k) for k in c.keys),
                 own, file_sha(start) if start else None]
        if speed != 1.0:   # Slow-Motion-Control: another frame rate for the model, another shot
            parts += ["speed", speed]
        if fit:
            parts += ["fit", *fit]
        if track:
            parts += ["track", file_sha(track), round(track_start, 3)]
        if ref:
            parts += ref_extra(ref)
        if end and c.ends:
            parts += ["end", file_sha(end)]
        return hashlib.sha1(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:16]
    parts = [prompt, seed, w, h, length, config.H3_UNET, config.H3_CLIP, config.H3_VAE, graphs.STEPS, graphs.SAMPLER,
             sorted((x["id"], round(float(x["strength"]), 3)) for x in lora_lib.for_model(loras, "h3")),
             file_sha(start) if start else None]
    if fit:
        parts += ["fit", *fit]
    if not refs and (turbo := graphs.h3_turbo_lora()):   # the official model's speed-up: its shots are not a TURBO fine-tune's (whose keys stay)
        parts += ["turbo", turbo]
    if refs:   # Ref2VA: other weights, the turbo LoRA, its steps and the photos themselves (keys of other shots stay as they were)
        parts += ["ref2va", config.H3_REF_UNET, config.H3_REF_LORA, graphs.REF_STEPS, *(file_sha(r) for r in refs)]
        if (big := graphs.ref_recipe(w, h))["shift"]:   # the 768p LoRA's final: not a final shot made before it was installed
            parts += ["ref768", big["lora"], big["steps"]]
    if audio:
        parts += ["audio", file_sha(audio), round(float(audio_from), 3)]
    return hashlib.sha1(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:16]


def estimate(settings: dict, scenes: list[dict]) -> float:
    """The whole storyboard shot anew, each scene at its own length (a 10 s grid's take twice a 5 s one's frames)."""
    w, h = size(settings)
    return sum(one_scene(settings, settings.get("quality", "draft"), w, h, scene_length(settings, scene_seconds(s))) for s in scenes)


def lips_of(plan: dict, s: dict, mp4: Path, length: Optional[int] = None) -> Optional[float]:
    """A clip's singing scene: how much the lips move where the song's voice is (checks.py), None when not judged.
    `length`: the shot's frames (its preroll cut to fit the model's limit - preroll)."""
    clip = plan.get("clip") or {}
    if not clip.get("song") or prompts.nonperson_singer(plan, s):   # rules_v 5: a robot's or an animal's song has no lips
        return None
    from . import song
    try:
        pre = preroll(plan, s, length)   # the shot starts that many frames before its bar
        n = round(scene_seconds(s) * graphs.FPS) + pre
        start = float(clip.get("from") or 0) + float(s.get("start") or 0) - pre / graphs.FPS
        voice = checks.voice_frames(song.vocals(clip["song"]), song.lines(clip["song"]), start, n, graphs.FPS,
                                    (float(clip.get("from") or 0), float(clip.get("to") or start + n / graphs.FPS)))
    except EngineError:
        return None
    return checks.lip_motion(mp4, n, voice, graphs.FPS) if voice else None


def shoot_order(plan: dict, cards: list[videomodels.Card], first: str = "h3") -> list[int]:
    """The order to shoot a storyboard of several models in: a model at a time (each loads once - LTX 2.3 is a 25 GB
    read), the one in memory first, then in the storyboard's order; a continuation only after the scene it starts
    from. Scenes of one model are the plain storyboard order."""
    scenes = plan.get("scenes") or []
    models = [first] if any(c.id == first for c in cards) else []
    models += [c.id for c in cards if c.id not in models]
    models = list(dict.fromkeys(models))
    done: set[int] = set()
    order: list[int] = []
    while len(order) < len(scenes):
        moved = False
        for m in models:
            for s in scenes:
                i = s["index"]
                if i in done or cards[i].id != m:
                    continue
                src = prompts.from_of(plan, s)
                if src is not None and src["index"] not in done:
                    continue
                done.add(i)
                order.append(i)
                moved = True
        if not moved:   # a loop of `from` (renumber forbids it): what is left in the storyboard's order
            order += [s["index"] for s in scenes if s["index"] not in done]
            break
    return order


def ref_photos(proj: dict, plan: dict, s: dict) -> list[Path]:
    """Ref2VA for this scene: a new scene of a people video whose plan says `ref_photo` - the photos of the people in it,
    in the order of prompts.photo_people (<Picture 1>, <Picture 2>...). A character's own photo, or the project's photo
    for the hero described from it. Only H3 holds faces from photos: another model gets none."""
    if not prompts.uses_refs(plan, s) or not scene_card(plan, proj.get("settings") or {}, s).refs:
        return []
    cast, folder, out = plan.get("cast") or [], projects.folder(proj["id"]), []
    for i in prompts.photo_people(plan, s):
        # an actor's face panel (`face`) holds the likeness better than the full-length reference
        own = cast[i].get("face") or cast[i].get("photo")
        path = folder / own if own else projects.photo_path(proj)
        if path and path.exists():
            out.append(path)
    return out


def hero_photo(proj: dict, plan: dict, s: dict) -> Optional[Path]:
    """The portrait the shot's face is checked against (checks `hero`): the photo of the one person of the scene who
    has one, when someone is in it and the face comes from a picture - its chain starts from a frame or a photo, or
    Ref2VA holds it (a scene from words alone draws a face of its own: another seed would not bring hers). None with
    nobody, with several people or without a photo."""
    if plan.get("mode") == "none" or prompts.nobody(plan, s) or prompts.no_cast(plan, s) or not prompts.has_people(s, plan):
        return None   # no_cast: someone else may be in it (a memory's woman) - never the hero's face
    head = prompts.opener_of(plan, s) or s
    if not (prompts.starts_from_photo(head) or prompts.uses_refs(plan, head) or prompts.uses_refs(plan, s)):
        return None
    people = [i for i, _ in prompts.scene_cast(plan, s)]
    who = prompts.photo_people(plan, s)
    if len(people) != 1 or len(who) != 1:
        return None
    c = (plan.get("cast") or [])[who[0]]
    if prompts.is_nonperson(c):
        return None   # an animal, a robot or a creature has no face to check
    folder = projects.folder(proj["id"])
    if c.get("face") and c.get("photo") and (folder / c["face"]).exists():
        return folder / c["face"]   # a library actor's face panel: the face itself, not a full-length picture
    path = folder / c["photo"] if c.get("photo") else projects.photo_path(proj)
    return path if path and path.exists() else None


def face_ref(plan: dict, s: dict, start: Optional[Path], ref: list) -> Optional[Path]:
    """The face a shot is checked against when the hero's portrait isn't (checks `face`): its start frame, else its
    first Ref2VA photo. None in a scene the hero is not in (prompts.no_cast): an empty frame or a stranger's face is
    nothing to retake a shot for."""
    return None if prompts.no_cast(plan, s) or not prompts.faces_apply(plan) else start or (ref[0] if ref else None)


def still_retake(plan: dict, s: dict) -> bool:
    """Formula 3: a clip's singing scene found `still` is shot once more (render.run) - handheld when it can be."""
    return prompts.formula(plan) >= 3 and bool(plan.get("clip")) and s.get("shot") == "sing" and not prompts.is_raw(s)


def unlike_frame(s: dict) -> Optional[dict]:
    """A new scene starting from a drawn frame whose face missed the hero's (frames.draw_one: frame.ok false) - the
    shot takes that face: a note for the board («кадр не похож на героя»), as the checks of a shot are."""
    f = s.get("frame") or {}
    if s.get("kind") != "new" or f.get("ok") is not False or not (s.get("start_photo") or "").startswith("frame_"):
        return None
    return {"code": "frame", "at": 0.0, "length": 0.0, "value": float(f.get("face") or 0), "name": checks.name("frame"), "severe": False,
            "line": config.FRAME_FACE_MIN}


_id_lora: dict = {}


def id_lora() -> Optional[lora_lib.LoraInfo]:
    """The LoRA that takes a voice by sample (ID-LoRA, LTX 2.3) in the LoRA folders, looked up once in 30 s."""
    if time.time() - _id_lora.get("t", 0) > 30:
        from . import v2v
        found = [i for i in lora_lib.LIBRARIES["ltx23"].scan() if i.v2v and v2v.profile(i)["reads"] == "voice"]
        _id_lora.update(t=time.time(), info=found[0] if found else None)
    return _id_lora["info"]


def voice_ref(proj: dict, plan: dict, s: dict, c: videomodels.Card, tpath: Optional[Path]) -> Optional[dict]:
    """A hero's voice by sample for a storyboard scene (ID-LoRA, as the graph's voice scene): the scene is shot by
    LTX 2.3 (not to a track), all its lines are one character's and that character has a voice sample (cast[i].voice:
    a file in the project, `from`, `secs`), and an ID-LoRA is in the LoRA folders. None: the scene is shot as before
    (its key too)."""
    if c.id != "ltx23" or tpath:
        return None
    who = {ln["who"] for ln in prompts.lines_of(plan, s)}
    cast = plan.get("cast") or []
    if len(who) != 1 or not 1 <= (n := who.pop()) <= len(cast):
        return None
    v = cast[n - 1].get("voice") or {}
    f = projects.folder(proj["id"]) / v["file"] if v.get("file") else None
    info = id_lora() if f and f.exists() else None
    if not info:
        return None
    from . import v2v
    prof = v2v.profile(info)
    return {"lora": {"id": info.id, "strength": 1.0}, "voice": f, "from": max(0.0, float(v.get("from") or 0)),
            "secs": float(v.get("secs") or prof["voice_secs"]), "identity": prof["identity"]}


def start_frame(proj: dict, s: dict, prev_png: Optional[Path]) -> Optional[Path]:
    """What a scene starts from: a continuation - the last frame of the scene it goes on from (`prev_png`: the one
    just before it, or its `from`); a new scene with a start photo - that photo; otherwise nothing (text only)."""
    if s["kind"] == "continue":
        return prev_png
    if prompts.starts_from_photo(s):
        path = projects.folder(proj["id"]) / s["start_photo"]
        return path if path.exists() else None
    return None


def facefix_of(s: dict) -> Optional[dict]:
    """«Починить лица» on a scene ({mode, strength}, planner.check keeps it sane), or None."""
    ff = s.get("facefix")
    return ff if isinstance(ff, dict) else None


def facefix_text(plan: dict, s: dict) -> str:
    """Who is in the scene, for facefix.py's prompt: the looks of its people (the models then draw them, not someone)."""
    if plan.get("mode") == "none" or prompts.no_cast(plan, s):
        return ""   # the hero not in the scene: a look here would put the hero's face on whoever is there
    return "; ".join(x.get("en", "") for _, x in prompts.scene_cast(plan, s) if x.get("en"))


def fixed_key(plan: dict, s: dict, key: str) -> str:
    """The key of a shot with its faces fixed: the shot's key + the fix's signature (scenes/<key>.ff<sig>.mp4 next to
    the shot; the shot itself stays - a continuation starts from its own last frame, and the fix can be turned off)."""
    from . import facefix
    ff = facefix_of(s) or {}
    return f"{key}.ff{facefix.signature(ff.get('mode', 'far'), float(ff.get('strength', 1.0)), facefix_text(plan, s))}"


def end_frame(proj: dict, s: dict) -> Optional[Path]:
    """The picture a scene comes to (`end_photo`, a file in the project; flf2v - LTX only, render.shoot_scene)."""
    path = projects.folder(proj["id"]) / s["end_photo"] if s.get("end_photo") else None
    return path if path and path.exists() else None


def video_size(p: Path) -> Optional[tuple[int, int]]:
    """(width, height) of a picture or a video's first stream; None when ffprobe can't read it."""
    r = proc.run([config.FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0",
                        str(p)], capture_output=True, text=True, creationflags=NO_WINDOW)
    try:
        w, h = r.stdout.strip().splitlines()[0].split(",")[:2]
        return int(w), int(h)
    except (ValueError, IndexError):
        return None


def fit_frame(src: Path, dest: Path, w: int, h: int, crop: Optional[tuple[int, int, int, int]] = None) -> None:
    """A start photo cropped to the video's proportions around the centre and scaled to its size, so H3 gets exactly
    the frame it will continue (a phone photo is 3:4, the video 16:9). `crop` (start_crop): the rectangle the photo is
    cut to instead - a photo with a face is framed on it."""
    if crop:
        x, y, cw, ch = crop
        _ffmpeg(["-i", str(src), "-vf", f"crop={cw}:{ch}:{x}:{y},scale={w}:{h}:flags=lanczos", "-frames:v", "1", str(dest)])
        return
    _ffmpeg(["-i", str(src), "-vf", f"crop='min(iw,ih*{w}/{h})':'min(ih,iw*{h}/{w})',scale={w}:{h}:flags=lanczos",
             "-frames:v", "1", str(dest)])


# A photo that starts a scene is cut to the video's frame about its centre - and a phone portrait (3:4) loses its head
# altogether: the middle band of a full-length shot is a torso. ID-LoRA reads the face from that very frame, so the
# scene had no face to hold (2026-10-26, the user: «ID lora не видит лица» - a man's photo, a woman in the shot). A
# photo with one confident face is framed on the face instead: the face takes FACE_SHARE of the frame's height, with
# FACE_HEADROOM above the head; a plain start photo keeps its composition and only moves off the centre when the
# centre crop would cut the face off (FACE_KEEP - how much around the face stays inside).
FACE_SHARE = 0.34
FACE_HEADROOM = 0.10
FACE_KEEP = 1.40
FACE_SMALL = 0.09   # a face smaller than this part of the photo's height isn't framed close: a 40 px face blown up to
                    # the frame is mush (a person far away in a landscape is shot as the photo is)


def _fit_rect(iw: int, ih: int, w: int, h: int, box: tuple[int, int, int, int], tight: bool) -> Optional[tuple[int, int, int, int]]:
    """The rectangle of an iw x ih photo to cut to a w x h frame, or None for the plain centre crop (the face is
    already framed, or it can't be framed): the face (`box`) framed (`tight`), else the centre moved the least that
    keeps the face whole."""
    fx, fy, fw, fh = box
    clamp = lambda v, lo, hi: max(lo, min(hi, v))  # noqa: E731
    if iw * h > ih * w:   # wider than the frame: the centre crop cuts the sides
        cxw, cxh = round(ih * w / h), ih
    else:                 # taller: it cuts the top and bottom
        cxw, cxh = iw, round(iw * h / w)
    cx0, cy0 = clamp(round((iw - cxw) / 2), 0, iw - cxw), clamp(round((ih - cxh) / 2), 0, ih - cxh)
    if tight:
        ch = max(1, round(fh / FACE_SHARE))
        cw = max(1, round(ch * w / h))
        if cw > iw:
            cw, ch = iw, max(1, round(iw * h / w))
        if ch > ih or fh < ih * FACE_SMALL:
            return None
        x0 = clamp(round(fx + fw / 2 - cw / 2), 0, iw - cw)
        if fh > ch:   # the photo is narrower than the frame: the face can't be framed whole, its middle is the best
            y0 = clamp(round(fy + fh / 2 - ch / 2), 0, ih - ch)
        else:
            y0 = clamp(round(fy - FACE_HEADROOM * ch), 0, ih - ch)
        return None if (x0, y0, cw, ch) == (cx0, cy0, cxw, cxh) else (x0, y0, cw, ch)
    gap = round((FACE_KEEP - 1) * fh / 2)   # the face and this much around it stay inside
    lo, hi = fx + fw + gap - cxw, fx - gap
    x0 = clamp(cx0, lo, hi) if lo <= hi else clamp(round(fx + fw / 2 - cxw / 2), 0, iw - cxw)
    lo, hi = fy + fh + gap - cxh, fy - gap
    y0 = clamp(cy0, lo, hi) if lo <= hi else clamp(round(fy + fh / 2 - cxh / 2), 0, ih - cxh)
    x0, y0 = clamp(x0, 0, iw - cxw), clamp(y0, 0, ih - cxh)
    return None if (x0, y0, cxw, cxh) == (cx0, cy0, cxw, cxh) else (x0, y0, cxw, cxh)


@functools.lru_cache(maxsize=64)
def _crop_of(path: str, mtime: float, w: int, h: int, tight: bool) -> Optional[tuple[int, int, int, int]]:
    """start_crop of one photo, looked for once (the face check is ~0.1 s: a preview of a graph of ten scenes takes it
    ten times); `mtime` is in the key so a replaced photo is looked for again."""
    box, size = checks.face_picture(Path(path))
    if not box or not size or size == (w, h):   # no face, or already the frame: nothing to crop
        return None
    return _fit_rect(size[0], size[1], w, h, box, tight)


def start_crop(start: Optional[Path], w: int, h: int, kind: str, tight: bool = False) -> Optional[tuple[int, int, int, int]]:
    """How a start frame goes into the shot's frame (fit_frame): None - the plain centre crop, as it always was; a
    rectangle - the photo's face asked for another one: framed on the face (`tight`: ID-LoRA takes the face from this
    frame), or the centre moved so the head isn't cut off. A continuation - a shot's last frame - is cropped as it
    always was."""
    if not start or kind == "continue" or not start.exists():
        return None
    try:
        return _crop_of(str(start), start.stat().st_mtime, w, h, tight)
    except Exception:  # noqa: BLE001 - a crop is a bonus, never a blocker
        return None


def _seed(plan: dict, s: dict) -> int:
    return int(s.get("seed") or (plan.get("seed", 1) * 100 + s["index"] + 1))


def takes_of(plan: dict, s: dict) -> list[int]:
    """A scene's takes (seeds), the chosen one (`seed`) among them; a scene never retaken has just its seed."""
    chosen = _seed(plan, s)
    seeds = [int(x) for x in s.get("takes") or [] if str(x).lstrip("-").isdigit()]
    return seeds if chosen in seeds else seeds + [chosen]


def sid(s: dict) -> str:
    """A scene's id for the walk over the storyboard (a plan written before ids: its number)."""
    return s.get("id") or f"#{s['index']}"


def loras_of(settings: dict, s: dict, video: Optional[list[dict]] = None) -> list[dict]:
    """The LoRA a scene is shot with: its own set (`loras`, [] = none - an older scene's set instead of the video's) or
    the video's (`video`: lora_catalog.applied - by hand, from the look, from the heroes; None - settings.loras), plus
    the scene's own additions (`lora_extra`, «Только для этой сцены»), whose strength wins."""
    own = s.get("loras")
    base = own if isinstance(own, list) else (video if video is not None else settings.get("loras") or [])
    extra = [x for x in s.get("lora_extra") or [] if isinstance(x, dict) and x.get("id")]
    ids = {x["id"] for x in extra}
    out: dict = {}
    for x in [*(x for x in base if isinstance(x, dict) and x.get("id") not in ids), *extra]:
        out[x.get("id")] = x   # one per LoRA (twice in a list stacked it twice in the graph): the last one wins
    return list(out.values())


def lora_strength(x: dict) -> Optional[float]:
    """A chosen LoRA's strength on the one scale (lora_catalog.LO..HI); None - not a number (the LoRA is left out)."""
    try:
        v = float(x.get("strength"))
    except (TypeError, ValueError):
        return None
    return round(min(5.0, max(-5.0, v)), 2) if v == v else None


def scene_inputs(proj: dict, plan: dict, s: dict, prev_png: Optional[Path]) -> tuple[Optional[Path], int, list[Path]]:
    """A storyboard scene -> what its shot is made of besides the prompt: (start frame, seed, Ref2VA photos).
    preview() and run() both take them from here, so the key preview shows is the key run shoots."""
    return start_frame(proj, s, prev_png), _seed(plan, s), ref_photos(proj, plan, s)


def shot_paths(shots_dir: Path, key: str) -> tuple[Path, Path]:
    return shots_dir / f"{key}.mp4", shots_dir / f"{key}.png"


def is_cached(shots_dir: Path, key: str) -> bool:
    return all(p.exists() for p in shot_paths(shots_dir, key))


def preview(proj: dict, quality: Optional[str] = None) -> dict:
    """What «Снять ролик» will do and how long it will take, before it starts: the walk of run() without shooting.
    A scene is cached when its shot exists; a continuation after a scene that must be shot is shot too (its start
    frame will be new). Time = the scenes to shoot at this machine's measured speed + loading the model if it is
    not in memory + assembly + RTX. `spare`: the seconds to add for the automatic retakes (and «Сделать ролик»'s face
    rounds) as past shoots took them (timings.spare); `rough`: too few of them measured for this model yet."""
    plan, st = proj.get("plan") or {}, dict(proj["settings"])
    vl = lora_catalog.applied(proj)
    if quality:
        st["quality"] = quality
    q = st.get("quality", "draft")
    w, h = size(st)
    card = videomodels.of(st)
    shots_dir = projects.folder(proj["id"]) / "scenes"
    sync = sync_track(proj)
    specs = [scene_spec(plan, st, s) for s in plan.get("scenes") or []]
    tstarts = track_starts(plan, [x[3] for x in specs], float(sync.get("offset") or 0)) if sync else []
    rows, keys, takes, tracks, secs, used = [], [], [], [], 0.0, {}
    shot_secs: dict[str, float] = {}   # a model -> the seconds of its scenes to shoot
    from . import frames
    due = set(frames.cam_todo(plan))   # their first frame is drawn by the camera settings before they are shot (cam_frames)
    if due:
        secs += frames.estimate(len(due))
    found: dict[int, Optional[list]] = {}   # a shot scene -> what its checks found (checks.py), when it was checked
    pngs: dict[str, Optional[Path]] = {}   # a scene id -> its chosen shot's last frame, when that shot exists
    for s in plan.get("scenes") or []:
        c, sw, sh, length = specs[s["index"]]
        tpath, full = scene_track(proj, c, plan, s), scene_track(proj, c)
        state, key, mine, raw_cached = "shoot", None, [], False
        ff = facefix_of(s)
        ref = ref_photos(proj, plan, s)
        src = prompts.from_of(plan, s)
        prev_png = pngs.get(sid(src)) if src else None
        loras = loras_of(st, s, vl)
        if prompts.is_written(s) and not (s["kind"] == "continue" and prev_png is None and s["index"] > 0) and s["index"] not in due:
            start, seed, ref = scene_inputs(proj, plan, s, prev_png)
            vref = voice_ref(proj, plan, s, c, tpath)
            end = end_frame(proj, s) if c.ends else None
            text = model_prompts.for_id(plan, s) if vref else model_prompts.for_model(c.id, plan, s)
            sh_id = videomodels.shooter(c).id   # a catalogued LoRA's trigger, as shoot_scene puts it in (the same key)
            text = lora_catalog.with_triggers(text, lora_lib.for_model(loras, sh_id), sh_id)
            fit = start_crop(start, sw, sh, s["kind"], tight=bool(vref))   # a photo with a face: framed on it

            def keys_for(tpath: Path | None) -> list[dict]:
                """Every take of the scene shot to `tpath`: its key, whether it is shot."""
                out = []
                for t in takes_of(plan, s):
                    k = scene_key(text, t, sw, sh, length, loras, start, ref, c.id, tpath, tstarts[s["index"]] if tpath else 0.0, vref, end,
                                  fit=fit)
                    if not (vref or end) and text != s.get("prompt", "") and not is_cached(shots_dir, k):   # shot before with H3's prompt: it stays
                        k0 = scene_key(s.get("prompt", ""), t, sw, sh, length, loras, start, ref, c.id, tpath,
                                       tstarts[s["index"]] if tpath else 0.0)
                        k = k0 if is_cached(shots_dir, k0) else k
                    if not (vref or end) and c.id != "h3" and not is_cached(shots_dir, k):   # shot the night before 363212f
                        k0 = scene_key(s.get("prompt", ""), t, sw, sh, length, loras, start, ref, c.id, tpath,
                                       tstarts[s["index"]] if tpath else 0.0, legacy=True)
                        k = k0 if is_cached(shots_dir, k0) else k
                    if not is_cached(shots_dir, k) and (was := said_prompt(c, text)):   # a WAN shot of before rules_v 14
                        k0 = scene_key(was, t, sw, sh, length, loras, start, ref, c.id, tpath,
                                       tstarts[s["index"]] if tpath else 0.0, vref, end, fit=fit)
                        k = k0 if is_cached(shots_dir, k0) else k
                    if c.shoots_as and not is_cached(shots_dir, k):   # an imported shot changed: ours shoots it (shoot_scene's key)
                        k = scene_key(text, t, sw, sh, length, loras, start, ref, c.shoots_as, tpath,
                                      tstarts[s["index"]] if tpath else 0.0, vref, end, fit=fit)
                    raw = k
                    if ff:   # «Починить лица»: the take is its fixed shot; the shot itself stays as `raw`
                        k = fixed_key(plan, s, raw)
                    out.append({"seed": t, "key": k, "cached": is_cached(shots_dir, k),
                                **({"raw": raw, "raw_cached": is_cached(shots_dir, raw)} if ff else {})})
                return out
            mine = keys_for(tpath)
            if tpath != full:   # a take shot to the whole song before stays that shot; the chosen one decides the scene's track
                for x, y in zip(mine, keys_for(full)):
                    if not is_cached(shots_dir, x.get("raw", x["key"])) and is_cached(shots_dir, y.get("raw", y["key"])):
                        x.update(y, full=True)
                if next(x for x in mine if x["seed"] == seed).pop("full", False):
                    tpath = full
                for x in mine:
                    x.pop("full", None)
            chosen = next(x for x in mine if x["seed"] == seed)
            key, raw_cached = chosen["key"], is_cached(shots_dir, chosen.get("raw", chosen["key"]))
            if raw_cached:   # a continuation starts from the shot's own last frame, fixed or not; the checks are the shot's
                pngs[sid(s)] = shot_paths(shots_dir, chosen.get("raw", key))[1]
                seen = checks.calm(checks.saved(shot_paths(shots_dir, chosen.get("raw", key))[0]), s.get("framing"), prompts.stylized(plan))
                if seen and prompts.shots_timeline(plan, s):   # «Склейки внутри сцены»: its cuts are asked for
                    seen = [p for p in seen if p.get("code") != "cut"] or None
                found[s["index"]] = seen
            if is_cached(shots_dir, key):
                state = "cached"
        if bad := unlike_frame(s):   # its shot takes a face that is not the hero's
            found[s["index"]] = [bad, *(found.get(s["index"]) or [])]
        rows.append(state)
        keys.append(key)   # None: not known before shooting (no prompt, or the start frame is still to be shot)
        takes.append(mine)
        tracks.append(None if not tpath else "full" if tpath == full else "no_voice")
        if state == "shoot":
            if ff:
                from . import facefix
                secs += facefix.seconds(length / graphs.FPS)
            if not (ff and raw_cached):   # the shot itself is still to be made
                c = videomodels.shooter(c)
                ref_on = bool(ref) and c.refs
                own = one_scene(st, q, sw, sh, length, ref_on, c)
                secs += own
                shot_secs[c.id] = shot_secs.get(c.id, 0.0) + own
                used.setdefault(c.id, [0, 0])
                used[c.id][0] += 1
                used[c.id][1] += ref_on
    budget, auto = shotcheck.retake_budget(st), proj.get("autopilot") or {}
    faces = bool(auto.get("req")) and not auto.get("finished")   # «Сделать ролик» goes on into its face rounds (autopilot._faces)
    spares = {m: timings.spare(m, budget, faces) for m in used}
    spare = sum(shot_secs[m] * x for m, (x, _) in spares.items())
    rough = any(k < timings.ENOUGH for _, k in spares.values()) or any(
        timings.samples(videomodels.timing_key(videomodels.card(m), q, bool(used[m][1]) and m == "h3")) < timings.ENOUGH for m in used)
    n_shoot, n = rows.count("shoot"), len(rows)
    from .engine.comfy import COMFY
    for m, (k, n_ref) in used.items():   # loading each model once (the one in memory is free, as the first to shoot)
        secs += jobs.cold_extra(q, m) if len(used) == 1 or m == getattr(COMFY, "model", "h3") else \
            timings.cold_seconds(videomodels.timing_key(videomodels.card(m), q))
        if n_ref and k > n_ref:
            secs += 25 * n_ref   # H3's two 21 GB models take turns in memory: each switch reads one again
    one = one_scene(st, q, w, h, scene_length(st, plan.get("scene_seconds") or 5))
    from . import edit
    ed = edit.resolve(proj, keys, [r == "cached" for r in rows], takes)
    video = ed["duration"] or n * 5
    secs += 2 + 0.05 * video                                            # assembly
    out = post.output_of(st)
    secs += post.seconds(out, video, w, h)
    saved = (proj.get("renders") or {}).get(q) or {}
    track = st.get("track")
    remix = bool(saved.get("complete")) and n_shoot == 0 and saved.get("track_sig") != music.signature(projects.folder(proj["id"]), track)
    # the montage changed since the video was built (a video built before the montage existed = the storyboard's)
    reedit = bool(saved.get("complete")) and n_shoot == 0 and (saved.get("edit_sig") or (None if proj.get("edit") else edit.signature(ed))) != edit.signature(ed)
    # ... or was built without scenes that could not be shot then, and are now
    remix = remix or reedit or (n_shoot == 0 and bool(saved.get("failed")) and bool(saved.get("video")))
    # the shots and the mix as they are, only the output changed (size, HDR, 48 fps): finish again
    refinish = bool(saved.get("complete")) and n_shoot == 0 and not remix and saved.get("out_tag", "1080p") != post.tag(out)
    if track:
        secs += 3
    return {"quality": q, "width": w, "height": h, "scenes": rows, "keys": keys, "takes": takes, "tracks": tracks, "to_shoot": n_shoot, "cached": n - n_shoot,
            "remix": remix, "refinish": refinish, "reedit": reedit, "duration": ed["duration"], "model": card.id, "sync": bool(sync),
            "models": [x[0].id for x in specs], "lengths": [x[3] for x in specs],
            # the scenes' ids in the order of the lists: the page finds a scene's shot by its id, not its place (a scene
            # deleted or moved gave every scene after it its neighbour's picture)
            "ids": [sid(s) for s in plan.get("scenes") or []],
            "checks": {str(k): v for k, v in found.items() if v},
            "cam_frames": sorted(due),
            "per_scene": round(one), "seconds": round(secs), "spare": round(spare), "rough": bool(used) and rough, "measured": timings.samples(videomodels.timing_key(card, q))}


def _ffmpeg(args: list[str], timeout: Optional[float] = None) -> None:
    try:
        r = proc.run([config.FFMPEG, "-y", "-v", "error", *args], capture_output=True, text=True, creationflags=NO_WINDOW, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise EngineError(i18n.L("ffmpeg работал слишком долго", "ffmpeg took too long")) from e
    if r.returncode:
        raise EngineError("ffmpeg: " + (r.stderr or "").strip()[-800:])


def frame_count(mp4: Path) -> int:
    r = proc.run([config.FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=nb_frames",
                        "-of", "csv=p=0", str(mp4)], capture_output=True, text=True, creationflags=NO_WINDOW)
    try:
        return int(r.stdout.strip())
    except ValueError as e:
        raise EngineError(i18n.L(f"Не прочитать число кадров: {mp4.name}", f"Cannot read the frame count: {mp4.name}")) from e


def mixed_size(paths: list[Path], w: int, h: int) -> Optional[tuple[int, int]]:
    """(w, h) when any of these clips is of another frame (the graph: a scene a reference LoRA's model shot) - the
    assembly then scales and crops them to it; None when all are (w, h): the assembly as it always was."""
    return (w, h) if any(video_size(p) not in (None, (w, h)) for p in paths) else None


def assemble(segments: list[tuple[Path, str]], dest: Path, size: Optional[tuple[int, int]] = None) -> list[int]:
    """[(mp4, kind)] -> one mp4 with sound; a continuation loses its first frame (it repeats the previous last one).
    Returns the hard cuts: the first frame of every "new" scene after the first (RIFE must not blend across them).
    `size`: the video's frame - clips of another one are scaled and cropped to it (mixed_size)."""
    n = len(segments)
    cuts, at = [], 0
    for k, (mp4, kind) in enumerate(segments):
        if k and kind == "new":
            cuts.append(at)
        at += frame_count(mp4) - (1 if kind == "continue" and k else 0)
    if n == 1 and not size:
        shutil.copyfile(segments[0][0], dest)
        return cuts
    fit = f",scale={size[0]}:{size[1]}:force_original_aspect_ratio=increase:flags=lanczos,crop={size[0]}:{size[1]},setsar=1" if size else ""
    fps = graphs.FPS
    # the sound in whole frames with its picture and joined end to end, a short fade at each join against clicks (as
    # the montage does, edit.render): acrossfade shortened only the sound - 0.15 s ahead of the picture a join
    parts = []
    for k, (mp4, kind) in enumerate(segments):
        a = 1 if kind == "continue" and k else 0
        b = frame_count(mp4)
        fin = f",afade=t=in:st=0:d={EDGE}" if k else ""
        fout = f",afade=t=out:st={(b - a) / fps - EDGE:.6f}:d={EDGE}" if k < n - 1 else ""
        parts.append(f"[{k}:v]trim=start={max(0.0, (a - 0.5) / fps):.6f},setpts=PTS-STARTPTS{fit}[v{k}];"
                     f"[{k}:a]atrim=start={a / fps:.6f}:end={b / fps:.6f},asetpts=PTS-STARTPTS,aresample=48000,"
                     f"aformat=channel_layouts=stereo,apad,atrim=0:{(b - a) / fps:.6f}{fin}{fout}[a{k}]")
    vcat = "".join(f"[v{k}]" for k in range(n)) + f"concat=n={n}:v=1:a=0[vc]"
    chain = ["".join(f"[a{k}]" for k in range(n)) + f"concat=n={n}:v=0:a=1[aout]"]
    if n == 1:   # one clip of another frame: its sound as it is
        parts, vcat, chain = [parts[0]], "[v0]null[vc]", ["[a0]anull[aout]"]
    args = []
    for mp4, _ in segments:
        args += ["-i", str(mp4)]
    _ffmpeg(args + ["-filter_complex", ";".join(parts + [vcat] + chain), "-map", "[vc]", "-map", "[aout]", "-shortest",
                    "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(dest)])
    return cuts


def add_silence(mp4: Path) -> None:
    """A shot without a sound track (WAN) gets a silent one, so the assembly and the montage treat it like any other."""
    r = proc.run([config.FFPROBE, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(mp4)],
                       capture_output=True, text=True, creationflags=NO_WINDOW)
    if r.stdout.strip():
        return
    tmp = mp4.with_name(mp4.stem + "_s.mp4")
    _ffmpeg(["-i", str(mp4), "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "1:a", "-c:v", "copy",
             "-c:a", "aac", "-b:a", "128k", "-shortest", str(tmp)])
    tmp.replace(mp4)


# A model's own scene sound (LTX 2.3 / 2.5) is saved as the model made it - nothing evened it out. LTX 2.3 made a rooftop's
# «soft wind and distant city traffic» at -51 LUFS (GPU test 2026-12-11), H3's scenes are around -20: in the montage such a
# scene is silence. A shot quieter than QUIET_LUFS is raised to SCENE_LUFS by one gain (its own dynamics kept, at most
# MAX_LIFT_DB, the peaks held under -1 dBFS by a limiter); a prompt that asks for silence is left silent.
QUIET_LUFS = -28.0
SCENE_LUFS = -20.0
MAX_LIFT_DB = 36.0
_SILENT_ASK = re.compile(r"\b(silence|silent|no sound|without sound|soundless|mute|muted)\b", re.I)


def loudness(mp4: Path) -> Optional[float]:
    """The integrated loudness (LUFS, ffmpeg's ebur128) of a file's sound; None without sound or for silence."""
    r = proc.run([config.FFMPEG, "-hide_banner", "-nostats", "-i", str(mp4), "-vn", "-af", "ebur128", "-f", "null", "-"],
                 capture_output=True, text=True, creationflags=NO_WINDOW)
    found = re.findall(r"\bI:\s+(-?[\d.]+|-inf) LUFS", r.stderr or "")
    if r.returncode or not found or found[-1] == "-inf":
        return None
    v = float(found[-1])
    return v if v > -70 else None


def lift_gain(lufs: Optional[float], prompt: str = "") -> float:
    """The gain (dB) a model's quiet scene sound gets: 0 for a loud enough one, silence, or a prompt asking for silence."""
    if lufs is None or lufs >= QUIET_LUFS or _SILENT_ASK.search(audio_line(prompt)):
        return 0.0
    return round(min(MAX_LIFT_DB, SCENE_LUFS - lufs), 1)


def audio_line(prompt: str) -> str:
    """The prompt's sound: its «Audio:» line (H3's form), else the whole text (LTX's paragraph says it in a sentence)."""
    m = re.search(r"(?im)^\s*audio:(.*)$", prompt or "")
    return m.group(1) if m else (prompt or "")


def lift_quiet(mp4: Path, prompt: str = "") -> Optional[dict]:
    """A scene's own sound quieter than QUIET_LUFS raised toward SCENE_LUFS (lift_gain), the picture copied as it is.
    -> {from, gain} when it was raised, else None."""
    lufs = loudness(mp4)
    gain = lift_gain(lufs, prompt)
    if gain <= 0:
        return None
    tmp = mp4.with_name(mp4.stem + "_lift.mp4")
    _ffmpeg(["-i", str(mp4), "-map", "0:v", "-map", "0:a", "-c:v", "copy", "-af", f"volume={gain}dB,alimiter=limit=0.89:level=false",
             "-c:a", "aac", "-b:a", "192k", str(tmp)])
    tmp.replace(mp4)
    return {"from": lufs, "gain": gain}


# LTX 2.5 now and then ends a scene with no sound at all (-70 LUFS, peak -78 dB: the same prompt and start frame are
# audible on another seed - GPU test 2026-12-11), and lift_quiet has nothing to raise. The sound alone is made again for
# the picture already shot (jobs.sound: the frames held, only the audio sampled), on other seeds, at most SOUND_TRIES
# times; the first audible one replaces the silent track. A prompt that asks for silence keeps it.
SOUND_TRIES = 3
SOUND_SEED_STEP = 7919


def wants_sound(mp4: Path, prompt: str) -> bool:
    """Whether a shot's sound is to be made again: it has none to hear (loudness: no track or silence) and the prompt
    did not ask for silence."""
    return loudness(mp4) is None and not _SILENT_ASK.search(audio_line(prompt))


def put_sound(mp4: Path, sound: Path) -> None:
    """`sound` becomes the shot's sound track, the picture copied as it is."""
    tmp = mp4.with_name(mp4.stem + "_snd.mp4")
    _ffmpeg(["-i", str(mp4), "-i", str(sound), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", str(tmp)])
    tmp.replace(mp4)


async def sound_again(job: jobs.Job, mp4: Path, prompt: str, w: int, h: int, length: int, seed: int, loras: list[dict],
                      prefix: str, label: str) -> Optional[dict]:
    """A silent LTX 2.5 shot gets its sound made again (see above). -> {tries} when it has a sound now, {tries, failed}
    when every try was silent too, None when nothing was to do. The job's notes say which."""
    if not await asyncio.to_thread(wants_sound, mp4, prompt):
        return None
    name = f"h3s_{mp4.stem}_shot.mp4"
    shutil.copyfile(mp4, comfy_inputs.put(name))
    try:
        for k in range(1, SOUND_TRIES + 1):
            try:
                flac = await jobs.sound(job, prompt, w, h, length, seed + SOUND_SEED_STEP * k, loras, name, f"{prefix}_sound{k}")
            except Interrupted:
                raise
            except EngineError as e:   # the shot itself is made: it stays, silent, and the notes say why
                job.progress.setdefault("notes", []).append(i18n.L(
                    f"{label}: LTX 2.5 сняла сцену без звука, а сделать звук заново не вышло: {e}",
                    f"{label}: LTX 2.5 shot the scene without sound, and making the sound again failed: {e}"))
                return {"tries": k, "failed": True}
            if not flac:
                continue
            try:
                if await asyncio.to_thread(loudness, Path(flac)) is not None:
                    await asyncio.to_thread(put_sound, mp4, Path(flac))
                    job.progress.setdefault("notes", []).append(i18n.L(
                        f"{label}: LTX 2.5 сняла сцену без звука — звук сделан заново для той же картинки (попытка {k})",
                        f"{label}: LTX 2.5 shot the scene without sound — the sound was made again for the same picture (try {k})"))
                    return {"tries": k}
            finally:
                proc.unlink(Path(flac))
    finally:
        proc.unlink(config.COMFY_INPUT / name)
    job.progress.setdefault("notes", []).append(i18n.L(
        f"{label}: LTX 2.5 не дала звука и после {SOUND_TRIES} повторов — сцена осталась без звука; опишите звук в промте "
        "отдельной фразой (что именно слышно) или снимите сцену с другим сидом",
        f"{label}: LTX 2.5 gave no sound in {SOUND_TRIES} more tries either — the scene stays silent; describe the sound in the prompt "
        "in a sentence of its own (what exactly is heard) or shoot the scene with another seed"))
    return {"tries": SOUND_TRIES, "failed": True}


def scene_graph_preview(proj: dict, index: int, quality: Optional[str] = None) -> dict:
    """«Граф для ComfyUI»: the graph a new shot of scene `index` would send to the worker, built
    as shoot_scene builds it, without shooting and without copying a file - the input files named as the shot names
    them, the LoRA by their file names (the worker's own names can carry a folder). For a recipe's debugging.
    -> {model, key, cached, graph, inputs: {name: what it is}}; {error} when the scene can't be shot yet."""
    plan, st = proj.get("plan") or {}, dict(proj["settings"])
    vl = lora_catalog.applied(proj)
    if quality:
        st["quality"] = quality
    s = plan["scenes"][index]
    if not prompts.is_written(s):
        return {"error": i18n.L("У сцены нет промта", "The scene has no prompt")}
    pre = preview(proj, quality)
    c, sw, sh, length = scene_spec(plan, st, s)
    shots_dir = projects.folder(proj["id"]) / "scenes"
    src = prompts.from_of(plan, s)
    prev_png = None
    if src is not None:
        k = pre["keys"][src["index"]]
        raw = next((x.get("raw", x["key"]) for x in pre["takes"][src["index"]] if x["key"] == k), k) if k else None
        prev_png = shot_paths(shots_dir, raw)[1] if raw and is_cached(shots_dir, raw) else None
        if prev_png is None and s["kind"] == "continue":
            return {"error": i18n.L(f"Сцена начинается с последнего кадра сцены {src['index'] + 1}, а она ещё не снята",
                                    f"The scene starts from the last frame of scene {src['index'] + 1}, which isn't shot yet")}
    start, seed, refs = scene_inputs(proj, plan, s, prev_png)
    tpath = scene_track(proj, c) if pre["tracks"][index] == "full" else scene_track(proj, c, plan, s)
    vref = voice_ref(proj, plan, s, c, tpath)
    end = end_frame(proj, s) if c.ends else None
    card = videomodels.shooter(c)
    text = model_prompts.for_id(plan, s) if vref else model_prompts.for_model(c.id, plan, s)
    text = lora_catalog.with_triggers(text, lora_lib.for_model(loras_of(st, s, vl), card.id), card.id)
    key = pre["keys"][index]
    pid, inputs = proj["id"], {}
    first = f"h3s_{key}_start.png" if start else None
    if first:
        inputs[first] = str(start)
    ref_names = [f"h3s_{pid}_ref{k}{r.suffix}" for k, r in enumerate(refs if card.refs else [], 1)]
    inputs.update({n: str(r) for n, r in zip(ref_names, refs)})
    tname = f"h3s_{pid}_track{tpath.suffix}" if tpath else None
    if tname:
        inputs[tname] = str(tpath)
    last = f"h3s_{key}_end.png" if end else None
    if last:
        inputs[last] = str(end)
    names = []
    for x in lora_lib.for_model(loras_of(st, s, vl), card.id):
        if (info := lora_lib.get(x["id"])) and (k := lora_strength(x)) is not None:
            names.append((info.path.name, k))
    voice = None
    if vref:
        info = lora_lib.get(vref["lora"]["id"])
        voice = {**vref, "voice": f"h3s_{pid}_voice{Path(vref['voice']).suffix}", "lora": info.path.name if info else vref["lora"]["id"],
                 "strength": vref["lora"]["strength"]}
        inputs[voice["voice"]] = str(vref["voice"])
    tstart = 0.0
    if tpath:
        sync = sync_track(proj)
        tstart = track_starts(plan, [scene_spec(plan, st, x)[3] for x in plan["scenes"]], float(sync.get("offset") or 0))[index]
    g = jobs.scene_graph(card.id, videomodels.adapt(card, text), sw, sh, length, seed, f"h3studio/{pid}/{key}", names, first,
                         ref_names, tname, tstart, voice, last, speed=lora_lib.slow_speed(loras_of(st, s, vl)) if card.id == "ltx25" else 1.0)
    return {"model": card.id, "key": key, "cached": pre["scenes"][index] == "cached", "graph": g, "inputs": inputs}


def said_prompt(card: videomodels.Card, prompt: str) -> Optional[str]:
    """What a voiceless model (WAN) got from `prompt` up to rules_v 13 (a speech row dropped with its action), when that
    differs from what it gets now: a shot made with it has its key (adapting it again changes nothing). None otherwise."""
    c = videomodels.shooter(card)
    if c.voice or not prompt:
        return None
    was = videomodels.adapt(c, prompt, said=True)
    return was if was != videomodels.adapt(c, prompt) else None


async def shoot_scene(job: jobs.Job, pid: str, shots_dir: Path, prompt: str, kind: str, seed: int, w: int, h: int,
                      length: int, loras: list[dict], start: Optional[Path], refs: list[Path], quality: str,
                      on_start: Optional[Callable[[str], None]] = None, label: str = "", model: str = "h3",
                      track: Optional[Path] = None, track_start: float = 0.0, old_prompt: Optional[str] = None,
                      ref: Optional[dict] = None, end: Optional[Path] = None, ahead: bool = False,
                      audio: Optional[Path] = None, audio_from: float = 0.0, own_sound: bool = True) -> Optional[dict]:
    """One shot with the cache: from shots_dir if its key is there, else through the engine (jobs.shoot) into
    shots_dir/<key>.mp4 + .png. `kind` "continue" takes `start` as it is (a last frame); a new scene's start photo is
    cropped to the frame - on its face when it has one (start_crop: ID-LoRA takes the face from that frame).
    on_start(key) is called right before the engine starts - not for a cached shot; `label`
    names the shot in errors («Сцена 3»).
    -> {key, mp4, png, cached, seconds}. The storyboard (run) and the graph (phase 9) both shoot through here.
    `model` (phase 10): the video model; its prompt is rewritten for it here. `track` (LTX 2.3): the picture is made
    to that file's piece from `track_start`. An imported model (videomodels.shooter) gives its shot when there is one;
    otherwise its own model shoots - `model` in the result says whose shot it is. `old_prompt`: the prompt the scene
    was shot with before its model got its own (model_prompts) - a shot made with it is kept. `ref` (LTX 2.3: the graph's
    voice scene, a storyboard hero's voice - voice_ref): ID-LoRA {lora: {id, strength}, voice: a file, from, secs,
    identity} - the face from `start`, that voice. `end` (LTX, flf2v): the picture the scene ends on (cropped to the
    frame, as a start photo); a model that can't (H3, WAN) shoots without it, and its key doesn't have it. `audio`
    (+ `audio_from`, seconds): H3 only - the scene is drawn under that sound (a spoken line, graphs.scene); another model
    shoots without it and its key doesn't have it.
    `ahead` (encode_ahead): nothing is shot - an H3 shot still to make gets its inputs ready in COMFY_INPUT as for its
    shot and -> {"graph", "files"} (its graph, the files put there), else None."""
    label = label or i18n.L("Сцена", "Scene")
    card = videomodels.card(model)
    refs = refs if card.refs else []
    end = end if card.ends else None
    loras = lora_lib.for_model(loras, videomodels.shooter(card).id)   # each model its own LoRA (loras.py)
    # a catalogued LoRA asking for its trigger gets it into the prompt (lora_catalog), before the key: a LoRA without a
    # record adds nothing, so the keys of the shots made before stay theirs
    prompt = lora_catalog.with_triggers(prompt, loras, videomodels.shooter(card).id)
    audio = audio if card.id == "h3" else None
    crop = start_crop(start, w, h, kind, tight=bool(ref))   # the photo's face, when it has one: ID-LoRA's frame
    ak = {"audio": audio, "audio_from": audio_from} if audio else {}
    key = scene_key(prompt, seed, w, h, length, loras, start, refs, card.id, track, track_start, ref, end, fit=crop, **ak)
    if end:
        old_prompt = None   # a shot made without the end frame isn't this one
    if old_prompt and old_prompt != prompt and not is_cached(shots_dir, key):
        k0 = scene_key(old_prompt, seed, w, h, length, loras, start, refs, card.id, track, track_start, **ak)
        if is_cached(shots_dir, k0):
            prompt, key = old_prompt, k0
        elif card.id != "h3":   # shot the night of 2026-10-23 before H3's tail left LTX's prompt (363212f)
            k0 = scene_key(old_prompt, seed, w, h, length, loras, start, refs, card.id, track, track_start, legacy=True, **ak)
            if is_cached(shots_dir, k0):
                key = k0
    if not is_cached(shots_dir, key) and (was := said_prompt(card, prompt)):   # a WAN shot of before rules_v 14
        k0 = scene_key(was, seed, w, h, length, loras, start, refs, card.id, track, track_start, ref, end, fit=crop)
        key = k0 if is_cached(shots_dir, k0) else key
    mp4, png = shot_paths(shots_dir, key)
    if not is_cached(shots_dir, key) and card.shoots_as:
        card = videomodels.shooter(card)
        key = scene_key(prompt, seed, w, h, length, loras, start, refs, card.id, track, track_start, ref, end, fit=crop)
        mp4, png = shot_paths(shots_dir, key)
    if is_cached(shots_dir, key):
        return None if ahead else {"key": key, "mp4": mp4, "png": png, "cached": True, "seconds": 0, "model": card.id}
    if ahead and card.id != "h3":
        return None
    if on_start and not ahead:
        on_start(key)
    ts = time.time()
    shots_dir.mkdir(exist_ok=True)
    first = None
    if start:
        first = f"h3s_{key}_start.png"
        comfy_inputs.put(first)   # every file put into ComfyUI's input goes when the job ends (comfy_inputs)
        if kind == "continue" and video_size(start) == (w, h):
            shutil.copyfile(start, config.COMFY_INPUT / first)
        else:   # the user's photo, or the last frame of a scene another model shot: cropped to the video's frame
            fit_frame(start, config.COMFY_INPUT / first, w, h, crop)
    ref_names = []
    for k, r in enumerate(refs, 1):
        ref_names.append(f"h3s_{pid}_ref{k}{r.suffix}")
        shutil.copyfile(r, comfy_inputs.put(ref_names[-1]))
    aname = None
    if audio and not ahead:
        aname = f"h3s_{key}_audio{audio.suffix}"
        shutil.copyfile(audio, comfy_inputs.put(aname))
    if ahead:   # H3 takes no track, end frame or voice: the graph its shot will send, but for the LoRA (no part of the TE's)
        return {"graph": graphs.scene(videomodels.adapt(card, prompt), w, h, length, seed, f"h3studio/{pid}/{key}", [], first, ref_names),
                "files": [config.COMFY_INPUT / first] if first else []}
    tname, lifted, resound = None, None, None
    if track:
        tname = f"h3s_{pid}_track{track.suffix}"
        comfy_inputs.put(tname)
        if not (config.COMFY_INPUT / tname).exists() or file_sha(config.COMFY_INPUT / tname) != file_sha(track):
            shutil.copyfile(track, config.COMFY_INPUT / tname)
    last = None
    if end:
        last = f"h3s_{key}_end.png"
        fit_frame(end, comfy_inputs.put(last), w, h)
    voice = None
    if ref:
        vname = f"h3s_{pid}_voice{Path(ref['voice']).suffix}"
        shutil.copyfile(ref["voice"], comfy_inputs.put(vname))
        voice = {**ref, "voice": vname}
    try:
        out_mp4, out_png = await jobs.shoot(job, videomodels.adapt(card, prompt), w, h, length, seed, loras, first, f"h3studio/{pid}/{key}",
                                            quality, ref_names, card.id, tname, track_start, voice, last, aname, audio_from)
        if not out_png:
            raise EngineError(i18n.L(f"{label}: нет последнего кадра — цепочку не продолжить",
                                     f"{label}: no last frame, the chain cannot go on"))
        shutil.move(out_mp4, mp4)
        shutil.move(out_png, png)
        if not card.sound:
            await asyncio.to_thread(add_silence, mp4)
        elif card.id != "h3" and not track and not voice:   # the model's own sound, not a song's piece or a voice: audible
            if card.id == "ltx25" and own_sound:   # (own_sound False: a song replaces it in the montage) a shot that came out with no sound at all: its sound made again (sound_again)
                resound = await sound_again(job, mp4, videomodels.adapt(card, prompt), w, h, length, seed, loras,
                                            f"h3studio/{pid}/{key}", label)
            lifted = await asyncio.to_thread(lift_quiet, mp4, prompt)
            if lifted:   # said in the job's notes: the sound is not as the model made it
                job.progress.setdefault("notes", []).append(i18n.L(
                    f"{label}: свой звук модели был почти тишиной ({lifted['from']} LUFS) — поднят на {lifted['gain']} дБ",
                    f"{label}: the model's own sound was nearly silent ({lifted['from']} LUFS) — raised by {lifted['gain']} dB"))
    finally:   # the shot's own frames and sound, whatever happened (the project's track and samples: when the job ends)
        for f in (first, last, aname):
            if f:
                proc.unlink(config.COMFY_INPUT / f)
    return {"key": key, "mp4": mp4, "png": png, "cached": False, "seconds": round(time.time() - ts, 1), "model": card.id,
            **({"lifted": lifted} if lifted else {}), **({"resound": resound} if resound else {})}


async def encode_ahead(job: jobs.Job, pid: str, shots_dir: Path, calls: list[dict]) -> list[Path]:
    """The H3 scenes a run will shoot next (`calls`: shoot_scene's keyword arguments) - their prompts in one pass of the
    text encoder (jobs.encode_ahead), so it loads once for them all. The shots are made later as before and find their
    conditioning in the worker's cache. -> the files put into COMFY_INPUT for it (a shot removes its own; the caller
    removes those left when the run ends)."""
    if not config.H3_TE_AHEAD or len(calls) < 2:
        return []
    parts, files = [], []
    for kw in calls:
        try:
            r = await shoot_scene(job, pid, shots_dir, ahead=True, **kw)
        except Exception:  # noqa: BLE001 - the scene's own shot reports what is wrong with it
            continue
        if r:
            parts.append(r["graph"])
            files += r["files"]
    await jobs.encode_ahead(job, parts)
    return files


async def finish(job: jobs.Job, folder: Path, ed: dict, stem: str, w: int, h: int,
                 aspect: str, track: Optional[dict], out: dict, synced: bool = False,
                 fit: Optional[tuple[int, int]] = None) -> dict:
    """Shots -> the video: the montage (edit.render: folder/<stem>.mp4), the user's track over it (<stem>_music.mp4), the output -
    RTX size, HDR, 48 fps (<stem>_<tag>.mp4). job.progress["stage"] and job.phase follow it.
    -> the result's fields: video, video_scenes, track_sig / track_name, video_up / up_size / fps / hdr or up_error,
    out_tag. An upscale that fails is not an error of the whole: the video without it is there. `synced`: the scenes
    were shot to the track (LTX 2.3) - their own sound is the track's decoded pieces, so the track alone plays."""
    prog, res = job.progress, {}
    kept = track   # the track as the project keeps it: its signature is what preview() compares
    if synced and track:
        track = {**track, "scene_volume": 0.0}
    prog["stage"] = "assembling"
    job.phase = "assembling"
    video = folder / f"{stem}.mp4"
    from . import edit
    cuts = await asyncio.to_thread(edit.render, ed, folder, video, fit)
    res["video"] = res["video_scenes"] = video.name
    res.update(edit_sig=edit.signature(ed), duration=ed["duration"])
    if edit.needs_mix(ed, track, folder):   # the sounds from files and the track over the scenes' sound
        prog["stage"] = "mixing"
        job.phase = "mixing"
        mixed = folder / f"{stem}_music.mp4"
        await asyncio.to_thread(edit.mix, ed, folder, video, track, mixed)
        video = mixed
        res["video"] = mixed.name
        if track and (folder / track["file"]).exists():
            res.update(track_sig=music.signature(folder, kept), track_name=track.get("name"))
    if suffix := post.tag(out):
        prog["stage"] = "interpolating" if out["fps48"] else "upscaling"
        job.phase = "upscaling"
        up = folder / f"{stem}_{suffix}.mp4"
        try:
            ow, oh, fps = await asyncio.to_thread(post.finish, video, up, w, h, aspect, out, cuts, folder / "_post")
            res.update(video_up=up.name, up_size=f"{ow}x{oh}", fps=fps, hdr=out["hdr"], out_tag=suffix)
        except EngineError as e:
            res["up_error"] = str(e)
    res["out_tag"] = suffix
    return res


async def cam_frames(job: jobs.Job, pid: str, only: Optional[int] = None) -> bool:
    """The first frames «Снять ролик» draws before shooting (frames.cam_due: a scene with a shot size or a lens set and no
    first picture), each by its scene's camera settings, the picture model loaded once;
    `only`: that scene alone («Ещё дубль»). A frame that cannot be drawn is said in the notes and its scene is shot from
    its words as before. -> True when any frame was drawn (the project changed)."""
    from . import frames, picture
    proj = projects.load(pid)
    todo = [i for i in frames.cam_todo(proj.get("plan") or {}) if only is None or i == only]
    if not todo:
        return False
    prog = job.progress
    if why := picture.edit_problem():
        prog.setdefault("notes", []).append(i18n.L(f"Кадры по камере не нарисованы ({why}): сцены снимаются по тексту",
                                                   f"The camera frames were not drawn ({why}): the scenes are shot from their words"))
        return False
    prog.update(stage="frames")
    try:
        r = await frames.draw_many(job, pid, todo, auto=True)
    except asyncio.CancelledError:
        raise
    except Exception as e:  # noqa: BLE001 - a frame is a help, not a blocker: the scene is shot from its words
        prog.setdefault("notes", []).append(i18n.L(f"Кадры по камере: {e}", f"The camera frames: {e}"))
        return True
    finally:
        for k in ("total", "done", "scene", "frames"):   # draw_many's own progress: the shooting's follows
            prog.pop(k, None)
    return bool(r.get("done") or r.get("failed"))


STAND_IN_TIME = 120.0   # seconds ffmpeg may take for a still in a scene's place
SAME_FAILS = 3   # this many scenes in a row failing for the same reason stop the run


def stand_in(folder: Path, picture: Optional[Path], w: int, h: int, length: int) -> str:
    """A still in the place of a scene that could not be shot, in a video cut to a song: without it every scene after
    would leave its bar. -> its key (scenes/gap_<sha>.mp4 + .png): `picture` cropped to the frame, black without one."""
    sha = file_sha(picture) if picture else "black"
    key = "gap_" + hashlib.sha1(f"{sha}:{w}:{h}:{length}".encode()).hexdigest()[:16]
    mp4, png = shot_paths(folder, key)
    if is_cached(folder, key):
        return key
    folder.mkdir(exist_ok=True)
    if picture:
        fit_frame(picture, png, w, h)
    else:
        with fsio.output(png) as tmp:
            _ffmpeg(["-f", "lavfi", "-i", f"color=black:s={w}x{h}", "-frames:v", "1", str(tmp)], STAND_IN_TIME)
    with fsio.output(mp4) as tmp:
        _ffmpeg(["-loop", "1", "-framerate", str(graphs.FPS), "-i", str(png), "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "1:a",
                 "-frames:v", str(length), "-shortest", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", str(tmp)], STAND_IN_TIME)
    return key


def around_failed(proj: dict, shots: list[dict], failed: dict[int, dict], specs: list) -> tuple[dict, list, list]:
    """The video without the scenes that could not be shot -> (the project as the montage reads it, every scene's shot
    key, every scene's takes). A story goes on without them (its montage's `off`); a video cut to a song or shot to a
    track gets a still in their place (stand_in: the scene's first frame, else the last frame before it)."""
    plan, folder = proj["plan"], projects.folder(proj["id"])
    by, takes = {x["index"]: x for x in shots}, preview(proj)["takes"]
    keys = [by[i]["key"] if i in by else None for i in range(len(plan["scenes"]))]
    if not failed:
        return proj, keys, takes
    if not (plan.get("clip") or sync_track(proj)):
        ed = proj.get("edit") or {}
        return {**proj, "edit": {**ed, "off": [*(ed.get("off") or []), *(x["id"] for x in failed.values())]}}, keys, takes
    for i in failed:
        before = next((by[j]["png"] for j in range(i - 1, -1, -1) if j in by), None)
        pic = start_frame(proj, plan["scenes"][i], folder / before if before else None) or (folder / before if before else None)
        keys[i], takes[i] = stand_in(folder / "scenes", pic, *specs[i][1:4]), []
    return proj, keys, takes


async def run(job: jobs.Job, pid: str, skip: Optional[dict[str, str]] = None) -> dict:
    """The render job. job.progress tells the video screen what happens; the result is saved into the project.

    A scene that cannot be shot does not end it (one_or_none): the video is assembled without it (around_failed) and the
    result says which and why - {"complete": False, "failed": [{index, id, why}], "video": ...}. No scene shot at all, the
    engine down twice in a row or one reason for SAME_FAILS scenes in a row is the job's error. `skip` ({scene id: why}):
    scenes not to try again (the autopilot's face rounds)."""
    skip = skip or {}
    await cam_frames(job, pid)   # a scene with its own camera starts from a frame drawn by it
    proj = projects.load(pid)
    plan, st = proj.get("plan"), proj["settings"]
    vl = lora_catalog.applied(proj)
    if not plan or not plan.get("scenes"):
        raise EngineError(i18n.L("Нет раскадровки", "No storyboard"))
    bad = [s["index"] + 1 for s in plan["scenes"] if not prompts.is_written(s)]
    if bad:
        raise EngineError(i18n.L("Сцены без промта: ", "Scenes without a prompt: ") + ", ".join(map(str, bad)))
    quality = st.get("quality", "draft")
    w, h = size(st)
    specs = [scene_spec(plan, st, s) for s in plan["scenes"]]
    stylized = prompts.stylized(plan)   # anime, 3D: a quieter `still`, never a handheld retake
    for c in {x[0].id: x[0] for x in specs}.values():
        if missing := videomodels.weights_missing(c):
            raise EngineError(i18n.L(f"{c.name}: нет файлов ", f"{c.name}: missing files ") + ", ".join(missing)
                              + i18n.L(f" («Настройки» → {c.name})", f" («Settings» → {c.name})"))
    pre = preview(proj)
    folder = projects.folder(pid)
    sync = sync_track(proj)
    tstarts = track_starts(plan, [x[3] for x in specs], float(sync.get("offset") or 0)) if sync else []
    if sync and sync.get("duration") and tstarts:
        # only a scene still to shoot reads the track (a clip's last continuation starts past its bar: shot, it is fine)
        end = max((tstarts[i] + (scene_seconds(s) + preroll(plan, s, specs[i][3]) / graphs.FPS if plan.get("clip") else specs[i][3] / graphs.FPS)
                   for i, s in enumerate(plan["scenes"]) if specs[i][0].track and pre["scenes"][i] == "shoot"), default=0)
        if end > float(sync["duration"]) + 0.05:
            raise EngineError(i18n.L(f"Трек кончается на {sync['duration']:.0f} с, а сцены под трек идут до {end:.0f} с: "
                                     "возьмите трек длиннее, начните его раньше или уберите сцены",
                                     f"The track ends at {sync['duration']:.0f} s, but the scenes shot to the track go on to "
                                     f"{end:.0f} s: take a longer track, start it earlier or remove scenes"))
    shots_dir = folder / "scenes"
    shots_dir.mkdir(exist_ok=True)
    t0 = time.time()
    prog = job.progress
    est = lambda i: one_scene(st, quality, specs[i][1], specs[i][2], specs[i][3], bool(ref_photos(proj, plan, plan["scenes"][i])), specs[i][0])  # noqa: E731
    prog.update(stage="shooting", width=w, height=h, quality=quality,
                scenes=[{"index": s["index"], "id": sid(s), "kind": s["kind"], "status": "queued", "model": specs[s["index"]][0].short,
                         "estimate": round(est(s["index"])) if pre["scenes"][s["index"]] == "shoot" else 0} for s in plan["scenes"]])
    from .engine.comfy import COMFY
    order = shoot_order(plan, [x[0] for x in specs], getattr(COMFY, "model", "h3"))
    loaded = None
    for i in order:   # loading a model rides on its first shot
        r = prog["scenes"][i]
        m = videomodels.shooter(specs[i][0])
        if r["estimate"] and m.id != loaded:
            r["estimate"] += round(jobs.cold_extra(quality, m.id) if loaded is None else
                                   timings.cold_seconds(videomodels.timing_key(m, quality)))
            loaded = m.id
    job.estimate = pre["seconds"] + pre.get("spare", 0)
    budget = shotcheck.retake_budget(st)
    failed: dict[int, dict] = {}   # the scenes that could not be shot -> {index, id, why}
    taken: set[int] = set()        # the scenes whose first take is made: a failure after it is a retake's
    spent: dict[str, list] = {}    # a model -> [scenes shot anew, the seconds of their first takes, of the checks and retakes]
    shots: dict[int, dict] = {}
    pngs: dict[str, Path] = {}   # a scene id -> its shot's last frame (the start of a continuation from it)
    retakes: dict = {}           # a scene shot again (its lips, a check) -> (the seed that goes into the video, the seeds shot)
    cams: dict = {}              # a singing scene shot again handheld for its stillness, the handheld take chosen
    muted = scenes_muted(proj, plan)   # the song replaces the scenes' own sound: LTX 2.5's silent shot is not sounded again
    ahead: set[int] = set()      # the scenes whose prompts went into a text-encoder pass ahead (encode_ahead)
    ahead_files: list[Path] = []

    def shot_args(j: int) -> Optional[dict]:
        """Scene j's shoot_scene arguments as the loop below makes them, now; None - a continuation not startable yet."""
        sj, (cj, swj, shj, lj) = plan["scenes"][j], specs[j]
        srcj = prompts.from_of(plan, sj)
        startj, seedj, refj = scene_inputs(proj, plan, sj, pngs.get(sid(srcj)) if srcj else None)
        if sj["kind"] == "continue" and not startj:
            return None
        tpj = scene_track(proj, cj) if pre["tracks"][j] == "full" else scene_track(proj, cj, plan, sj)
        vrj = voice_ref(proj, plan, sj, cj, tpj)
        return dict(prompt=model_prompts.for_id(plan, sj) if vrj else model_prompts.for_model(cj.id, plan, sj), kind=sj["kind"],
                    seed=seedj, w=swj, h=shj, length=lj, loras=loras_of(st, sj, vl), start=startj, refs=refj, quality=quality,
                    model=cj.id, track=tpj, track_start=tstarts[j] if tpj else 0.0, old_prompt=None if vrj else sj["prompt"],
                    ref=vrj, end=end_frame(proj, sj))

    async def one(i: int) -> None:
        """Scene i shot (or taken from the cache), checked, shot again if a check says so, its row and its shot kept."""
        s = plan["scenes"][i]
        c, sw, sh, length = specs[i]
        row = prog["scenes"][i]
        if i not in ahead and videomodels.shooter(c).id == "h3":
            # the first H3 scene to shoot (another model's scenes before it would have freed the cache): the prompts of
            # it and of the H3 scenes after it that can start now, in one pass of the text encoder
            rest = [j for j in order[order.index(i):] if j not in ahead and videomodels.shooter(specs[j][0]).id == "h3"]
            calls = [a for a in map(shot_args, rest) if a]
            ahead.update(rest)
            ahead_files.extend(await encode_ahead(job, pid, shots_dir, calls))
        src = prompts.from_of(plan, s)
        start, seed, ref = scene_inputs(proj, plan, s, pngs.get(sid(src)) if src else None)
        if s["kind"] == "continue" and not start:
            raise EngineError(i18n.L(f"Сцене {i + 1} нужен последний кадр сцены {(src or {}).get('index', i - 1) + 1}, а его нет",
                                         f"Scene {i + 1} needs the last frame of scene {(src or {}).get('index', i - 1) + 1}, "
                                         "and there is none"))
        loras = loras_of(st, s, vl)
        tpath = scene_track(proj, c) if pre["tracks"][i] == "full" else scene_track(proj, c, plan, s)

        def started(key: str, row=row, i=i) -> None:
            row.update(status="running", key=key)
            prog["current"] = i

        vref = voice_ref(proj, plan, s, c, tpath)   # a hero's voice by sample (ID-LoRA): its own prompt and key
        end = end_frame(proj, s)                    # the picture it comes to (LTX)
        text = model_prompts.for_id(plan, s) if vref else model_prompts.for_model(c.id, plan, s)
        shot = await shoot_scene(job, pid, shots_dir, text, s["kind"], seed, sw, sh, length, loras, start, ref,
                                 quality, started, i18n.L(f"Сцена {i + 1}", f"Scene {i + 1}"), c.id, tpath, tstarts[i] if tpath else 0.0,
                                 old_prompt=None if vref else s["prompt"], ref=vref, end=end,
                                 own_sound=not muted)
        taken.add(i)
        t_first, first_take = time.time(), shot

        async def retake(seed2: int, text=text, s=s, i=i, c=c, sw=sw, sh=sh, length=length, loras=loras, start=start,
                         ref=ref, tpath=tpath, vref=vref, started=started, end=end, old: Optional[str] = "") -> dict:
            # `old`: the prompt a shot made before may have been shot with ("" - the scene's; None - none: a take with
            # another prompt must not find the first take under the scene's own)
            return await shoot_scene(job, pid, shots_dir, text, s["kind"], seed2, sw, sh, length, loras, start, ref,
                                     quality, started, i18n.L(f"Сцена {i + 1}", f"Scene {i + 1}"), c.id, tpath, tstarts[i] if tpath else 0.0,
                                     old_prompt=None if vref or old is None else s["prompt"], ref=vref, end=end,
                                     own_sound=not muted)

        # the shot's checks and retakes (shotcheck.run, the canvas's «Сцена» runs the same): a singer's still lips, a
        # severe problem (black, frozen, a cut inside, smeared, the hero's face) - one more take with another seed, the
        # better one goes into the video; a cached shot: what was found when it was shot.
        # The face against the hero's own portrait when one hero with a photo is in it (`hero`, severe), else against
        # the start frame as before; `still` - an almost still shot with people
        judge = shotcheck.Judge(reference=face_ref(plan, s, start, ref), hero=hero_photo(proj, plan, s), framing=s.get("framing"),
                                people=plan["mode"] != "none" and not prompts.nobody(plan, s), stylized=stylized,
                                cut_ok=bool(prompts.shots_timeline(plan, s)))   # «Склейки внутри сцены»: a cut inside is asked for, not a fault
        sings = s.get("shot") == "sing" and bool(plan.get("clip"))

        async def lips_now(mp4: Path, s=s, length=length) -> Optional[float]:
            return await asyncio.to_thread(lips_of, plan, s, mp4, length)

        # formula 3, a clip's singer almost still: handheld (the same seed) only for a scene with no camera of its
        # own - a camera the writer or the user picked (static, a push-in) stays, and a drawn or animated picture
        # never goes handheld: it jumped and pulled away from the drawing there (anime, 3D). The scene keeps its own
        # size (any of the seven) and lens: s2 is the scene with only its camera changed, prompts.camera_words keeps
        # a wide or detail size apart
        hand = not s.get("camera") and s.get("framing") in prompts.FRAMING and not stylized

        async def handheld(seed2: int, s=s, c=c, vref=vref, retake=retake) -> dict:
            s2 = {**s, "camera": "handheld"}
            plan2 = {**plan, "scenes": [s2 if x is s else x for x in plan["scenes"]]}
            s2["prompt"] = prompts.compose(plan2, s2)
            return await retake(seed2, text=model_prompts.for_id(plan2, s2) if vref else model_prompts.for_model(c.id, plan2, s2), old=None)

        def note(text: Optional[str], key: Optional[str], row=row) -> None:
            if text:
                row.update(status="running", note=text)
            else:
                row.update(key=key, note=None)
        # a face unlike the hero's in a shot that starts from a drawn frame unlike her (frame.ok false; the frame is
        # FACE_AT's first frame too): another seed starts from the same face - no retake for that alone, the board says
        # «кадр не похож на героя», and «Перерисовать кадр» is the way
        took = await shotcheck.run(shot, seed, judge, retake, budget=budget, lips=lips_now if sings else None,
                                   still=still_retake(plan, s), still_take=handheld if hand else None,
                                   hopeless=unlike_frame(s) is not None, note=note)
        shot, seed, lips, seen = took.shot, took.seed, took.lips, took.seen
        if not first_take["cached"]:   # what the checks and the retakes cost on top of the scene (timings.spare)
            x = spent.setdefault(videomodels.shooter(c).id, [0, 0.0, 0.0])
            x[0], x[1], x[2] = x[0] + 1, x[1] + first_take["seconds"], x[2] + time.time() - t_first
        if len(took.seeds) > 1:   # shot again: both takes kept, the better one chosen
            retakes[s["id"] if s.get("id") else i] = (seed, took.seeds)
        if took.cam:
            cams[s["id"] if s.get("id") else i] = took.cam
        if seen:
            row["checks"] = seen
        if lips is not None:
            row.update(lips=round(lips, 4), mute=checks.mute(lips))
        if shot["cached"]:
            row.update(status="cached", key=shot["key"], seconds=0)
        else:
            row.update(status="done", seconds=shot["seconds"])
            for j in order:   # now with this shot in it (a cold one doesn't count)
                if prog["scenes"][j]["status"] == "queued" and specs[j][0].id == c.id:
                    prog["scenes"][j]["estimate"] = round(est(j))
        key = shot["key"]
        heard = None
        if vref:   # how alike the scene's voice is to the sample (voice.py; measured once, kept next to the shot)
            from . import voice
            heard = await asyncio.to_thread(voice.measured, shot["mp4"], vref["voice"], vref["from"], vref["secs"])
        shots[i] = {"index": i, "id": sid(s), "kind": s["kind"], "key": key, "seed": seed, "file": f"scenes/{key}.mp4",
                    "png": f"scenes/{key}.png", "cached": shot["cached"], "seconds": shot["seconds"], "model": shot["model"],
                    **({"lips": round(lips, 4), "mute": checks.mute(lips)} if lips is not None else {}),
                    **({"voice": heard} if heard else {}), **({"checks": seen} if seen else {})}
        pngs[sid(s)] = shot["png"]

    def fail(i: int, why: str) -> None:
        """Scene i stays out of this video: said in its row and in the result, the others go on."""
        failed[i] = {"index": i, "id": sid(plan["scenes"][i]), "why": why}
        prog["scenes"][i].update(status="failed", error=why, note=None, seconds=0)

    async def one_or_none(i: int) -> None:
        """Scene i, its failure kept to itself. The engine went down: a fresh one shoots the scene once more, down again -
        the run stops (EngineDown.twice: jobs.shoot has tried that already). Only a retake failed: the first take stands. A
        cancel and a stop go through."""
        down = kept = False
        while True:
            try:
                return await one(i)
            except Interrupted:
                raise
            except Exception as e:  # noqa: BLE001 - one scene of many: its reason is in the result
                if asyncio.current_task().cancelling():   # an error on the way out of a cancel is the cancel
                    raise
                console.trace(f"job {job.id} scene {i + 1}")
                if isinstance(e, EngineDown):
                    if down or e.twice:
                        raise EngineError(i18n.L(f"Видео-движок упал дважды подряд на сцене {i + 1}, съёмка остановлена. {e}",
                                                 f"The video engine went down twice in a row at scene {i + 1}, the shooting is stopped. {e}")) from e
                    down = True
                    prog["scenes"][i].update(status="queued", note=None)
                    prog.setdefault("notes", []).append(i18n.L(f"Сцена {i + 1}: видео-движок упал и запущен заново, снимаю ещё раз",
                                                               f"Scene {i + 1}: the video engine went down and was started again, shooting once more"))
                    continue
                if i in taken and not kept:   # the shot itself is in the cache now
                    kept = True
                    prog.setdefault("notes", []).append(i18n.L(f"Сцена {i + 1}: ещё один дубль не снялся, остался первый",
                                                               f"Scene {i + 1}: another take could not be shot, the first one stays"))
                    continue
                return fail(i, jobs.error_text(e))

    try:
        same, streak = "", 0   # one reason for every scene (no disk space, a LoRA gone) is not worth trying them all
        for i in order:
            s, row = plan["scenes"][i], prog["scenes"][i]
            if job.stop_after:
                row["status"] = "skipped"
                continue
            src = prompts.from_of(plan, s)
            if sid(s) in skip:
                fail(i, skip[sid(s)])
                continue
            if src is not None and src["index"] in failed:   # it starts from that scene's last frame
                fail(i, i18n.L(f"продолжает сцену {src['index'] + 1}, а она не снята", f"goes on from scene {src['index'] + 1}, which is not shot"))
                continue
            await one_or_none(i)
            why = re.sub(r"\d+", "", failed[i]["why"]) if i in failed else ""
            streak = streak + 1 if why and why == same else 1 if why else 0
            same = why
            if streak == SAME_FAILS:
                raise EngineError(i18n.L(f"{SAME_FAILS} сцены подряд не снялись по одной причине, съёмка остановлена: ",
                                         f"{SAME_FAILS} scenes in a row failed for one reason, the shooting is stopped: ") + failed[i]["why"])
    finally:   # a stop, an error or a cancel: the start frames of scenes encoded ahead and not shot after all go
        for f in ahead_files:
            f.unlink(missing_ok=True)
    # «Починить лица» (facefix.py) on the shot scenes that ask for it, every model loaded once for all of them; a
    # fixed shot lives next to the shot as scenes/<key>.ff<sig>.mp4 and goes into the video in the shot's place
    todo: list[tuple[int, dict]] = []
    for i, sh in shots.items():
        s = plan["scenes"][i]
        if (ff := facefix_of(s)):
            k2 = fixed_key(plan, s, sh["key"])
            sh["raw"] = sh["key"]
            if not is_cached(shots_dir, k2):
                todo.append((i, {"src": shots_dir / f"{sh['key']}.mp4", "mode": ff.get("mode", "far"), "strength": float(ff.get("strength", 1.0)),
                                 "seed": sh["seed"], "text": facefix_text(plan, s), "dest": shots_dir / f"{k2}.mp4",
                                 "png": shots_dir / f"{k2}.png", "label": i18n.L(f"Сцена {i + 1}", f"Scene {i + 1}")}))
    if todo and not job.stop_after:
        from . import facefix
        phases = {"track": i18n.L("ищу лица", "finding the faces"), "krea": i18n.L("лица: опорные кадры (Krea 2)", "faces: anchor frames (Krea 2)"),
                  "ltx": i18n.L("лица: LTX 2.3", "faces: LTX 2.3")}
        t_ff = {}

        def on_item(k: int, ph: str) -> None:
            i, _ = todo[k]
            row = prog["scenes"][i]
            if ph == "done":
                row.update(status="done", note=None, seconds=round(row.get("seconds", 0) + time.time() - t_ff.get(k, time.time()), 1))
            else:
                t_ff.setdefault(k, time.time())
                row.update(status="running", note=phases[ph])
                prog["current"] = i
        try:
            await facefix.make_many(job, [x for _, x in todo], on_item)
        except Interrupted:
            raise
        except Exception as e:  # noqa: BLE001 - the shots are there: the video goes with their faces as they were shot
            if asyncio.current_task().cancelling():
                raise
            console.trace(f"job {job.id} facefix")
            prog.setdefault("notes", []).append(i18n.L("Лица не починены: ", "The faces were not fixed: ") + jobs.error_text(e))
            for i, _ in todo:
                prog["scenes"][i].update(status="done", note=None)
    for i, sh in shots.items():
        if "raw" in sh:
            k2 = fixed_key(plan, plan["scenes"][i], sh["raw"])
            if is_cached(shots_dir, k2):   # made now or before; stopped before it was made: the shot itself goes in
                sh.update(key=k2, file=f"scenes/{k2}.mp4", png=f"scenes/{k2}.png")
                prog["scenes"][i]["key"] = k2   # the video screen shows the fixed shot
    prog.pop("current", None)
    if retakes or cams:   # the scenes shot twice (their lips, a check): both takes kept, the better one chosen (the montage takes it)
        cur = projects.load(pid)
        for x in cur["plan"]["scenes"]:
            k = x.get("id") or x["index"]
            if k in retakes:
                first = _seed(cur["plan"], x)
                chosen, tried = retakes[k]
                x["takes"] = list(dict.fromkeys([*takes_of(cur["plan"], x), first, *tried[1:]]))
                x["seed"] = chosen
            if k in cams:   # the handheld take: the scene's camera (its prompt is the one that take was shot with)
                x["camera"] = cams[k]
        from .planner import check
        cur["plan"] = check.plan(cur["plan"])
        projects.save(cur)
        proj = cur
    if len(shots) < len(plan["scenes"]):   # stopped: the shots so far, in the storyboard's order up to the first gap
        shots = {i: shots[i] for i in range(len(plan["scenes"])) if i in shots and all(j in shots or j in failed for j in range(i))}
    shots = [shots[i] for i in sorted(shots)]
    if failed and not shots and not job.stop_after:
        raise EngineError(next(iter(failed.values()))["why"])
    for m, (k, base, extra) in spent.items():
        timings.record_shoot(m, k, base, extra, budget)

    result = {"quality": quality, "width": w, "height": h, "shots": shots,
              "complete": len(shots) == len(plan["scenes"]), "finished": time.time(),
              **({"failed": [failed[i] for i in sorted(failed)]} if failed else {})}
    if result["complete"] or (shots and len(shots) + len(failed) == len(plan["scenes"])):
        from . import edit
        now, keys, takes = await asyncio.to_thread(around_failed, projects.load(pid), shots, failed, specs)
        ed = edit.resolve(now, keys, [bool(k) for k in keys], takes)
        # the track alone plays only when every scene was shot to it; a scene of another size is fitted to the frame
        synced = bool(sync) and all(x[0].track for x in specs)
        fit = (w, h) if any((x[1], x[2]) != (w, h) for x in specs) else None
        result.update(await finish(job, folder, ed, f"video_{quality}", w, h, st.get("aspect", "16:9"), st.get("track"), post.output_of(st),
                                   synced, fit))
    result["seconds"] = round(time.time() - t0, 1)
    prog["stage"] = "done"
    cur = projects.load(pid)
    cur.setdefault("renders", {})[result["quality"]] = result
    projects.save(cur)
    return {**result, "spent": {"scenes": sum(x[0] for x in spent.values()), "base": sum(x[1] for x in spent.values())}}


async def shoot_take(job: jobs.Job, pid: str, index: int, seed: int) -> dict:
    """«Ещё дубль»: one more shot of one scene with another seed (the take is already in the scene's takes and
    chosen). A continuation needs the chosen shot of the scene it goes on from. Nothing is assembled: the video is
    built again by «Снять ролик» / «Собрать ролик», and the scenes after it that start from its frame are shot then."""
    await cam_frames(job, pid, index)   # its camera frame first, as «Снять ролик» draws it
    proj = projects.load(pid)
    plan, st = proj.get("plan") or {}, proj["settings"]
    vl = lora_catalog.applied(proj)
    if not 0 <= index < len(plan.get("scenes") or []):
        raise EngineError(i18n.L("Нет такой сцены", "No such scene"))
    s = plan["scenes"][index]
    if not prompts.is_written(s):
        raise EngineError(i18n.L(f"У сцены {index + 1} нет промта", f"Scene {index + 1} has no prompt"))
    quality = st.get("quality", "draft")
    specs = [scene_spec(plan, st, x) for x in plan["scenes"]]
    card, w, h, length = specs[index]
    pre = preview(proj)
    sync = sync_track(proj)
    tpath = scene_track(proj, card) if pre["tracks"][index] == "full" else scene_track(proj, card, plan, s)
    src = prompts.from_of(plan, s)
    prev_png = None
    if src is not None:
        k = pre["keys"][src["index"]]
        # the shot itself, not its face-fixed copy: a continuation starts from the model's own last frame
        raw = next((x.get("raw", x["key"]) for x in pre["takes"][src["index"]] if x["key"] == k), k) if k else None
        if not raw or not is_cached(projects.folder(pid) / "scenes", raw):
            raise EngineError(i18n.L(f"Сначала снимите сцену {src['index'] + 1}: дубль сцены {index + 1} начинается с её последнего кадра",
                                     f"Shoot scene {src['index'] + 1} first: the take of scene {index + 1} starts from its last frame"))
        prev_png = shot_paths(projects.folder(pid) / "scenes", raw)[1]
    start, _, ref = scene_inputs(proj, plan, s, prev_png)
    job.estimate = one_scene(st, quality, w, h, length, bool(ref) and card.refs, card) + jobs.cold_extra(quality, card.id)
    job.progress.update(stage="shooting", scene=index, seed=seed, quality=quality)
    shots_dir = projects.folder(pid) / "scenes"
    shots_dir.mkdir(exist_ok=True)
    tstart = track_starts(plan, [x[3] for x in specs], float(sync.get("offset") or 0))[index] if tpath else 0.0
    vref = voice_ref(proj, plan, s, card, tpath)
    text = model_prompts.for_id(plan, s) if vref else model_prompts.for_model(card.id, plan, s)
    shot = await shoot_scene(job, pid, shots_dir, text, s["kind"], seed, w, h, length,
                             loras_of(st, s, vl), start, ref, quality, label=i18n.L(f"Сцена {index + 1}, дубль", f"Scene {index + 1}, take"),
                             model=card.id, track=tpath,
                             track_start=tstart, old_prompt=None if vref else s["prompt"], ref=vref, end=end_frame(proj, s),
                             own_sound=not scenes_muted(proj, plan))
    if not shot["cached"]:   # the clip's checks, for the take's badge (a take the user asked for isn't retaken)
        await asyncio.to_thread(checks.check_clip, shot["mp4"], face_ref(plan, s, start, ref), hero_photo(proj, plan, s),
                                s.get("framing"), plan["mode"] != "none" and not prompts.nobody(plan, s))
    job.progress["stage"] = "done"
    return {"scene": index, "seed": seed, "key": shot["key"], "cached": shot["cached"], "seconds": shot["seconds"]}
