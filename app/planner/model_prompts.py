"""The prompt LTX and WAN shoot a storyboard scene with, from the scene's fields, each by its maker's guide - H3's
formula (prompts.compose: labelled parts, a timeline in seconds, a tail) is H3's (2026-10-23, the user: «сделай для
новых»).

LTX 2.3 / 2.5 (Lightricks, ltx.io/blog/prompting-guide-for-ltx-2): one flowing paragraph in the present tense, 4-8
  sentences - the look and genre first, the place, who is there, the action from beginning to end, the camera, the
  sound with the spoken lines in quotes and their language. No labels, no timestamps.
WAN 2.2 5B (Alibaba's prompt guide, the Wan2.2 prompt extender): text-to-video = who + where + the motion + the
  camera and shot + the look (light, colour, lens, style), 60-200 words; from a frame (a continuation, a start photo)
  only the motion and the camera - the frame already shows who, where and the look. No sound.

The words are the writer's, the same as H3 gets; only their order and form change. A scene with its own prompt, an
unwritten one and H3 keep their prompt. render keeps a shot made before with the H3-derived prompt
(videomodels.adapt): only new shots get these.
"""
from __future__ import annotations

import re

from .. import i18n, looks, videomodels
from . import prompts

_SAME = re.compile(r" \(the same (?:person )?in every shot\)")   # the lock's words for H3's Ref2VA and chains
_LABEL = re.compile(r"^Scene(?: continues(?: in the same place)?)?[:.]\s*")


def for_model(model: str, plan: dict, scene: dict) -> str:
    """The prompt `model` (a card id) gets for this scene; the scene's own (H3's) one when nothing is to change."""
    c = videomodels.shooter(videomodels.card(model))
    if c.id == "h3" or prompts.is_raw(scene) or not prompts.is_written(scene):
        return scene.get("prompt") or ""
    text = _wan(c, plan, scene) if videomodels.family(c) == "wan5b" else _ltx(c, plan, scene)
    return no_signs(text, plan) if plan.get("rules_v") else text   # an older plan's prompt (and key) as it was


# a sign in the picture is drawn with letters LTX can't spell («EAR WAING» over an empty station, 2026-11-03), though the
# writer is told not to write signs: a plan written since (writer.RULES_V) gets lights instead. Not a «no text» phrase -
# at CFG 1 the words draw what they forbid (videomodels._NO_TEXT)
_SIGNS = re.compile(r"\b(?:(?:shop|street|neon|station|store)\s+)?(signage|signboards?|signs?|billboards?)\b", re.I)


_VERB_BEFORE = re.compile(r"\b(?:she|he|they|who|to|and)\s*$", re.I)   # «she signs the paper» is a verb


# from rules_v 14: only words that are nothing but signage (a bare «sign» is often a verb), never inside quoted words.
# «the man at the bar signs a napkin»: after a place's word, «signs» with an object is the verb
_SIGNAGE = re.compile(
    r'(?P<quote>"[^"\n]*"|“[^”\n]*”|«[^»\n]*»)|'
    r'\b(?:signage|signboards?|billboards?|neon[-\s]+signs?|neon[-\s]+[\w-]+[-\s]+sign|'
    r'(?:neon[-\s]+)?(?:shop|street|station|store|motel|hotel|bar|caf[eé]|road)[-\s]+'
    r'(?:sign|signs(?!\s+(?:an?|the|his|her|their|its|my|autographs?|for|up)\b)))\b', re.I)


def no_signs(text: str, plan: dict | None = None) -> str:
    """Signs -> lights. `plan`: one before rules_v 14 keeps the earlier words (its shots' and frames' keys)."""
    if plan is not None and not prompts._v14(plan):
        return _no_signs_13(text)

    def light(m: re.Match) -> str:
        if m["quote"]:
            return m[0]
        w = m[0].lower()
        return "lights" if w == "signage" or w.endswith("s") else "light"
    return _SIGNAGE.sub(light, text)


def _no_signs_13(text: str) -> str:
    def one(m: re.Match) -> str:
        if _VERB_BEFORE.search(text[:m.start()]):
            return m.group(0)
        w = m.group(1).lower()
        return "lights" if w == "signage" or w.endswith("s") else "light"
    return _SIGNS.sub(one, text)


def _parts(c: videomodels.Card, plan: dict, scene: dict) -> dict:
    framing = prompts.FRAMING.get(scene.get("framing"), "Medium shot")
    cam = prompts.camera_words(scene)
    place = _LABEL.sub("", prompts.place_line(plan, scene)).strip()
    if place.lower() in ("the same place as before", "the same place as before."):
        place = ""
    place = place[:1].upper() + place[1:] if place else ""
    if place and not place.endswith((".", "!", "?")):
        place += "."
    if prompts.cam_frame(scene) and plan["mode"] != "none":   # a camera frame shows the place: no words of it (H3 cut to them)
        place = ""
    who = _SAME.sub("", prompts.lock_text(plan, scene))
    if plan["mode"] == "none":   # the lock is the world, the place what the frame shows now: the world first
        who, place = "", _join(who, place)
    bare = prompts.no_cast(plan, scene)   # the hero not in it (prompts.compose): no look of theirs
    empty = (prompts.formula(plan) >= 2 or bare) and prompts.nobody(plan, scene)   # formula 2 (prompts.compose): no look where nobody is
    hold = prompts.held(plan, scene)
    crowd = "" if empty or bare else prompts.crowd_line(plan, scene)   # formula 4: the people around are not the hero
    return {"style": prompts._sentence(prompts.style_in(plan, scene)),
            "who": "" if empty or bare else _join(who, crowd),
            "crowd": crowd,
            # rules_v 11: a held scene's outfit, footwear too (a waist-up frame has no legs; the video model drew a mini dress,
            # white socks, trousers) - the one function the autopilot's H3 prompt uses (prompts.outfit_hold)
            "outfit": "" if empty or bare or not hold else prompts.outfit_hold(plan, scene),
            "place": place,
            # rules_v 14: a model without a voice gets the actions alone, timed without the lines that would squeeze them
            "action": videomodels.timeline_sentences(
                c, prompts.scene_timeline(plan, scene if c.voice or not prompts._v14(plan) else {**scene, "lines": []}),
                said=not prompts._v14(plan)),
            "camera": _join(f"The framing of the picture, {prompts.hold_camera(scene)}." if hold else f"{framing}, {cam}{_opt(plan, scene)}.",
                            # a frame drawn by the camera settings: its shot size held, in the family's words
                            prompts.keep_framing(scene, "wan" if videomodels.family(c) == "wan5b" else "ltx")),
            "mood": _cap(prompts._sentence(prompts.emotion_text(plan, scene))),   # «Эмоция сцены»: a sentence of the face
            "none": plan["mode"] == "none",
            "empty": empty,
            "hold": hold}


# a scene held on its picture (prompts.held): LTX gets the graph's rule (translate.LTX_FRAME_RULE)
LTX_HOLD = "Everything stays as in the picture: the same people, place, light and colours."
LTX_HOLD_EMPTY = "Everything stays as in the picture: the same place, light and colours."
LTX_EMPTY = "There are no people and no faces anywhere in this shot."


def _ltx(c: videomodels.Card, plan: dict, scene: dict) -> str:
    """Look, place, who, the action, the camera, the sound - one paragraph. Held on its picture (formula 2): the
    picture instead of the look, the place and the people."""
    x = _parts(c, plan, scene)
    audio = prompts.audio_text(plan, scene)
    audio = audio[:1].upper() + audio[1:] if audio else ""
    tail = "No people." if x["none"] else LTX_EMPTY if x["empty"] else ""
    if x["hold"]:
        who = x["who"] if (scene.get("frame") or {}).get("empty") else x["crowd"]   # a frame drawn empty that people come into
        # a look drawn by every frame: the motion, then one phrase of the technique (looks.tech; "" otherwise)
        # night trial 2026-12-12: «the same people» opened an empty insert's prompt (a pavement in the sun) and LTX walked
        # two strangers into it - a shot with nobody holds only its place (rules_v 12)
        hold = LTX_HOLD_EMPTY if (x["empty"] or x["none"]) and int(plan.get("rules_v") or 0) >= 12 else LTX_HOLD
        return _join(hold, who, x["outfit"], x["action"], x["mood"], x["camera"], looks.tech(plan), audio, tail)
    return _join(x["style"], x["place"], x["who"], x["action"], x["mood"], x["camera"], audio, tail)


def _wan(c: videomodels.Card, plan: dict, scene: dict) -> str:
    """Who, where, the motion, the camera, the look; from a frame - the motion and the camera only."""
    x = _parts(c, plan, scene)
    if scene["kind"] == "continue" or prompts.starts_from_photo(scene):
        return _join(x["outfit"], x["action"], x["mood"], x["camera"], looks.tech(plan) if x["hold"] else "")
    return _join(x["who"], x["place"], x["action"], x["mood"], x["camera"], x["style"], "No people." if x["none"] or x["empty"] else "")


def for_id(plan: dict, scene: dict) -> str:
    """ID-LoRA's three parts for a storyboard scene shot with a hero's voice sample (render.voice_ref): [VISUAL] - the
    LTX paragraph without its sound, [SPEECH] - the lines word for word, [SOUNDS] - how they are said and the scene's
    own sound."""
    x = _parts(videomodels.card("ltx23"), plan, scene)
    lines = prompts.lines_of(plan, scene)
    hows = ", ".join(dict.fromkeys(prompts.HOW.get(ln["how"], "says") for ln in lines))
    sound = prompts._sentence(scene.get("sound_en", ""))
    return (f"[VISUAL]: {_join(x['style'], x['place'], x['who'], x['action'], x['mood'], x['camera'])}\n"
            f"[SPEECH]: {' '.join(ln['text'] for ln in lines)}\n"
            f"[SOUNDS]: Speaking {i18n.plan_lang_name(plan)} ({hows}), a clear voice close to the microphone. {sound}".strip())


def _opt(plan: dict, scene: dict) -> str:
    """", <the lens>, <the depth>" after the camera, when chosen (prompts.optics: a scene from its words only)."""
    o = prompts.optics(plan, scene)
    return f", {o}" if o else ""


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _join(*parts: str) -> str:
    return re.sub(r"\s+", " ", " ".join(p.strip() for p in parts if p and p.strip())).strip()
