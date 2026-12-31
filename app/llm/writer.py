"""The writer: an idea in Russian -> the storyboard. The grid (how many scenes, new / continue, chains) comes from
planner/grid.py and is not the LLM's to change; the LLM fills in only the content:
  cast (people modes): each character's look, en / ru, an adult age   |   world (no people): the place and its look
  style_en, audio_en: the video's look and its one continuous soundscape
  per scene: ru (for the user), beats_en (1-3 short English beats), framing, camera (enums), sound_en,
             place_en on a new scene, to_en without people (what the frame shows at the end: the next scene starts there)
planner/prompts.py::compose puts the final prompt together and validates every scene; the scenes that fail are sent
back once with the problems spelled out, what still fails is marked "check" for the user.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Optional

from ..planner import beat, prompts
from ..planner.grid import SCENE_SECONDS, grid
from .. import i18n, items, looks
from . import client, describe

GENDERS = ["female", "male", "other"]
KINDS = ["person", "animal", "robot", "creature"]   # rules_v 4: what a cast entry is (a toy is a robot or a creature by sense)
CAST_COUNT = {"one": (1, 1), "several": (2, 3)}
NO_MUSIC = "no music, only natural sounds of the scene"

SYSTEM = """You are the screenwriter of a short video made by the AI video model MiniMax H3, scene by scene. Every scene is exactly 5 seconds; the model generates the picture and the sound together from your English text. The user writes in Russian; every *_en field is English, every *_ru / ru field is natural Russian.

How the video is cut is fixed and given to you: a "new" scene starts a shot in its own place (text-to-video); a "continue" scene goes on from the very last frame of the previous one (image-to-video): the same place, the same moment, the camera keeps rolling.

Write so the model can show it:
- beats_en: 1-3 beats, each one simple visible action in present tense, 4-25 words ("She turns her head toward the camera and smiles softly."). One action per beat, no "then". Five seconds hold about three small beats; slow, natural motion looks best.
- Concrete visual words: what moves, where light falls, what the wind does. No feelings without a visible sign, no story told in words, no inner thoughts.
- When someone walks or moves, say the direction relative to the camera, and keep it through the scene: "walks toward the camera" (faces seen) or "walks away from the camera, seen from behind". Never "walks forward", "moves deeper into", "heads down the path" without that - the video model then keeps the faces to the camera while moving away, and people walk backward.
- A "continue" scene never moves to another place and never jumps in time.
- ru: 1-2 Russian sentences telling the user what happens in this scene (never just "Сцена 1").
- framing (wide / medium / close) and camera are separate fields: do not describe the camera inside beats. Pick the camera that serves the action and vary framing and camera from scene to scene; "static" for at most half of the scenes.
- style_en: 15-40 words, the look of the whole video: live-action or a genre, light, lens, colour palette, film grain.
- sound_en: one short sentence: what is heard in this scene besides the music (steps, wind, rain, a door). No speech.
- Never: text, signs, letters, logos or screens with writing in the frame; changes of clothing; children or teenagers; names of real people or celebrities.
- Everyone in the video is an adult; give an explicit age of 21 or older."""

# H3 is optional (its licence excludes some countries), so a NEW plan (`plan["generic"]`) gets a brief that does not name
# it: what is specific to the model that shoots goes into MODEL_NOTES. A plan written before keeps the text above word
# for word (and so its answers in the LLM cache: its scenes are never written, and so never shot, again).
SYSTEM_GENERIC = SYSTEM.replace("made by the AI video model MiniMax H3, scene by scene", "made by an AI video model, scene by scene")
assert SYSTEM_GENERIC != SYSTEM


def generic(plan: Optional[dict]) -> bool:
    return bool(plan and plan.get("generic"))


# A look of bare anatomy («lean build, high cheekbones, expressive features») gave a man's face to every heroine Krea drew
# (2026-10-29); a name or role in front («Singer - lean build») went into the prompt as it is
LOOK_RULE = ("A woman's look reads clearly feminine and attractive (a soft, delicate face, gentle features, full lips, long "
             "lashes); a man's clearly masculine. The look starts with the build or the face: never with a name, a role or "
             "a label (\"Singer - ...\").")
# rules_v 2 (2026-11-03): nothing about how feminine or attractive - the idea's words decide (PEOPLE_FROM_IDEA)
LOOK_RULE_V2 = "The look starts with the build or the face: never with a name, a role or a label (\"Singer - ...\")."

MODE_RULES = {
    "one": """There is exactly one person in the video: the hero. cast has one entry. Their look (en: build, skin, face, eyes, hair; no clothes there) and outfit (outfit_en) are pasted word for word into every scene by code, so make them specific: 30-60 words, colours and materials. """ + LOOK_RULE + """ In beats write "she" / "he" (or "they"), never repeat the look.
place_en on a "new" scene: one sentence about the place, light and time of day.""",
    "several": """There are 2-3 people. cast lists each with the same detail as a hero (look 30-60 words + outfit). """ + LOOK_RULE + """ In beats refer to them clearly ("the woman in the red coat", "the older man") and keep the same people through the video.
who: on every scene, the numbers of the characters visible in it (1 = the first in cast). Only their looks are pasted into that scene's prompt, so a person not listed is not in the frame - list everyone your beats show or mention as present. A "continue" scene usually keeps the people of the scene before; someone may walk in or out of the frame. Not everyone has to be in every scene.
place_en on a "new" scene: one sentence about the place, light and time of day.""",
    "none": """There are NO people in the video at all: no persons, hands, silhouettes or crowds. Instead of a cast write world: the place and its look (en, 25-60 words: setting, materials, palette, light) - pasted into every scene.
The whole video is one continuous shot. to_en: in 4-15 words, what the frame shows at the very end of the scene - the next scene starts from exactly that ("a glowing phoenix spreading its wings over the dunes"). Make the scenes flow: each one develops or transforms what the previous ended with.
place_en of the first scene: one sentence about the very first picture (what is in the frame at second 0), without repeating world; "" on the other scenes.""",
}

# rules_v 4 (2026-11-03): the hero is the idea's main character - a person, or an animal / creature / toy / robot when the
# idea names no person («рыжий котенок играет на газоне» got a woman with red hair); then nobody human is in the video
KIND_RULE = ('Each cast entry has kind: "person", "animal", "robot" or "creature" (a fantasy or cartoon being; a toy is a robot '
             "or a creature by sense). The hero is whoever the idea is about: when the idea is about an animal, a robot or a "
             "creature and names no person, the hero is that character and NO person appears in the video at all. A person "
             "with their pet or robot is one person + one animal / robot. Age and gender are for a person only: for any other "
             'kind age is 0 and gender is "other" (an animal\'s sex only when the idea says it). en by kind - animal: species or '
             "breed, size, fur / feathers / scales colour and pattern, eyes, distinctive marks; robot: build and shape, "
             "materials, colours, lights or eyes, wear and marks; creature: body, skin / fur / scales, colours, eyes, "
             'distinctive features; 30-60 words, no human words for a non-person. outfit_en is "" unless the idea dresses it. '
             'The look of a non-person opens with its body shape and how it moves, in plain words ("a small boxy robot on four wheels, no legs, no arms"; '
             '"a long snake-like dragon with no legs, flying"), and the beats use that way of moving ("rolls", "crawls", "glides", "flies") - never '
             '"walks", "steps", "hands" or "face" unless it has legs, hands or a face. '
             'In beats write "it" or its name or kind ("the kitten", "the robot"), never she / he, for a non-person.')
MODE_RULES_V4 = {
    "one": """There is exactly one main character in the video: the hero (a person or an animal, see below). cast has one entry. Their look (en: for a person build, skin, face, eyes, hair; no clothes there) and outfit (outfit_en) are pasted word for word into every scene by code, so make them specific: 30-60 words, colours and materials. """ + LOOK_RULE + " " + KIND_RULE + """ In beats write "she" / "he" (or "they") for a person, never repeat the look.
place_en on a "new" scene: one sentence about the place, light and time of day.""",
    "several": """There are 2-3 characters (people or animals, see below). cast lists each with the same detail as a hero (look 30-60 words + outfit). """ + LOOK_RULE + " " + KIND_RULE + """ In beats refer to them clearly ("the woman in the red coat", "the older man", "the brown puppy") and keep the same characters through the video.
who: on every scene, the numbers of the characters visible in it (1 = the first in cast). Only their looks are pasted into that scene's prompt, so a character not listed is not in the frame - list everyone your beats show or mention as present. A "continue" scene usually keeps the characters of the scene before; someone may walk in or out of the frame. Not everyone has to be in every scene.
place_en on a "new" scene: one sentence about the place, light and time of day.""",
}


def _mode_rules(plan: dict) -> str:
    """The rules of the plan's people; a live look («Вид») asks for a real person instead of LOOK_RULE's lashes (they
    drew a doll, 2026-11-02). An older plan: the rules word for word (its answers in the LLM cache)."""
    rules = (MODE_RULES_V4 if int(plan.get("rules_v") or 0) >= 4 and plan["mode"] in MODE_RULES_V4 else MODE_RULES)[plan["mode"]]
    live = looks.active(plan) and looks.is_live(plan)
    v2 = int(plan.get("rules_v") or 0) >= 2   # no «feminine, attractive» (LOOK_RULE_V2, looks.LIVE_RULE_V2)
    rule = (looks.LIVE_RULE_V2 if v2 else looks.LIVE_RULE) if live else (LOOK_RULE_V2 if v2 else LOOK_RULE)
    if int(plan.get("rules_v") or 0) >= 4 and live:
        rule = "For a person: " + rule[:1].lower() + rule[1:]   # an animal is not asked for skin, lashes and a face
    # a plan written since 2026-11-03: the idea's words for the people right after the look's rule
    return rules.replace(LOOK_RULE, rule + _rules_people(plan))


# ---------- a clip from a song (phase 11; remiqora-video's music writer) ----------
# The scenes are cut on the song's bars in code (planner/clip.py); the writer gives each its shot kind and content,
# from a treatment on the song's parts. A "sing" scene gets the words sung during it as its line (how "sing"): code,
# not the LLM - the song is what it is.
SHOTS = ("sing", "perform", "insert")
SHOTS_NONE = ("perform", "insert")
SING_MIN_VOICE = 0.2   # under this much voice in a scene "sing" is a mistake: it becomes "perform"
CLIP_SING = '- "sing": character 1 (the singer) sings, the face big and clear (framing close or medium), facing the camera, lips moving with the words. Only on scenes whose voice is there (see "sung" and "voice").'
CLIP_PERFORM = '- "perform": the body to the music - swaying, dancing with the upper body, walking toward the camera, playing; lips don\'t matter.'
CLIP_RULES = ("""This is a MUSIC VIDEO to the user's song. Every scene is its own shot, cut on the song's bars; the scenes have different lengths (given per scene), a loud part cuts often, a quiet one holds.
For each scene choose shot:
- "sing": character 1 (the singer) sings, the face big and clear (framing close or medium), facing the camera, lips moving with the words. Only on scenes whose voice is there (see "sung" and "voice").
- "perform": the body to the music - swaying, dancing with the upper body, walking toward the camera, playing; lips don't matter.
- "insert": a detail without a face - hands, light, fire, smoke, fabric, the place itself (a short breath between faces).
Mostly "sing" where the voice is; "perform" and "insert" in the instrumental parts and between the lines.
- Loud parts (chorus, drop): the strongest images and livelier camera; quiet parts (intro, verse, break): calm, small movement.
- Take the key words of a sung line literally in its scene ("the sky falls" - debris and ash fall).
- A person does ONE concrete, moderate movement - never "hard", "wild" or "frantic" (bodies moving like that grow extra hands and lose their faces). The energy comes from light, smoke, fire, dust, hair and fabric in the wind and the camera.
- beats_en: as many beats as the scene holds: 1 under 3 s, 2 for 3-5 s, up to 3 longer.
- sound_en: "" - the song is the sound of the video.
- place_en on every scene: one sentence about its place, light and time of day; keep to 2-3 places in the whole video, returning to them.""",
              """This is a MUSIC VIDEO to the user's song, without people. Every scene is its own shot, cut on the song's bars; the scenes have different lengths (given per scene), a loud part cuts often, a quiet one holds.
For each scene choose shot: "perform" - the place in motion to the music (light, water, smoke, traffic, the sky); "insert" - a close detail (fire, a lamp, rain on glass, fabric).
- Loud parts (chorus, drop): the strongest images and livelier camera; quiet parts: calm, slow motion.
- Take the key words of a sung line literally in its scene ("the sky falls" - debris and ash fall).
- beats_en: as many beats as the scene holds: 1 under 3 s, 2 for 3-5 s, up to 3 longer.
- sound_en: "" - the song is the sound of the video.""")


def _mmss(t: float) -> str:
    t = max(0, int(round(t)))
    return f"{t // 60}:{t % 60:02d}"


def _clip_line(s: dict, plan: Optional[dict] = None) -> str:
    """A clip's scene for the writer: its time and length, its part of the song, what is sung and how much voice; a
    shot kind fixed beforehand (shot_user: the skeleton's, «Песня → клип»'s) - its text must be that kind. rules_v 8:
    a scene the voice sings through is said to be "sing" (prompts.sing_problem would send it back otherwise)."""
    sung = " / ".join(x["text"] for x in s.get("sung") or [])
    fixed = f'; its shot is fixed: "{s["shot"]}"' + (" (no face in it)" if s["shot"] == "insert" else "") if s.get("shot_user") and s.get("shot") else ""
    if (not fixed and plan is not None and sung and prompts._singer_clip(plan) and not prompts.nonperson_cast(plan)
            and float(s.get("voice") or 0) >= prompts.SING_STRONG and s.get("source") != "user" and not s.get("locked")):
        fixed = '; shot "sing" (the voice is strong)'
    return (f"scene {s['index'] + 1} ({_mmss(s['start'])}, {grid_seconds(s):.1f} s): {s.get('part', '')}, "
            f"{'loud' if s.get('loud') else 'quiet'}; " + (f"sung: «{sung}»; voice: {s.get('singing', '')}" if sung else "no singing") + fixed)


def grid_seconds(s: dict) -> float:
    from ..planner.grid import seconds_of
    return seconds_of(s)


def clip_shot(plan: dict, s: dict, shot: Optional[str]) -> None:
    """A clip's scene takes its shot kind and, singing, its line: the words sung during it, «поёт». A "sing" on an
    instrumental scene is a mistake (the lips would move over nothing): "perform"."""
    allowed = SHOTS if plan["mode"] != "none" else SHOTS_NONE
    shot = shot if shot in allowed else s.get("shot") if s.get("shot") in allowed else "perform"
    if shot == "sing" and float(s.get("voice") or 0) < SING_MIN_VOICE:
        shot = "perform"
    s["shot"] = shot
    words = " ".join(x["text"] for x in s.get("sung") or []).strip()
    s["lines"] = [{"who": 1, "text": words, "how": "sing"}] if shot == "sing" and words else []
    if plan["mode"] == "several" and shot == "sing" and 1 not in (s.get("who") or [1]):
        s["who"] = sorted({1, *(s.get("who") or [])})   # the singer is character 1
    # a singing scene goes to the model that sings to the track (when the video's can't) and starts from the singer's
    # photo (LTX holds no face from words); a scene that stops singing leaves that model
    c = plan.get("clip") or {}
    if s.get("kind") != "new":
        return
    if shot == "sing":
        if c.get("sing_model"):
            s["model"] = c["sing_model"]
        if c.get("photo") and not s.get("start_photo"):
            s["start_photo"] = c["photo"]
            seen = next((x.get("start_en") for x in plan["scenes"] if x.get("start_photo") == c["photo"] and x.get("start_en")), None)
            if seen:
                s["start_en"] = seen
    else:
        if c.get("sing_model") and s.get("model") == c["sing_model"]:
            s.pop("model")
        if c.get("photo") and s.get("start_photo") == c["photo"]:   # it leaves the singer's photo too: Ref2VA holds the face, the place is the scene's
            s.pop("start_photo")
            s.pop("start_en", None)


def _clip_brief(plan: dict) -> str:
    c = plan["clip"]
    return (f"Idea ({client.lang()}): {plan['idea'] or '(no idea: invent a music video that fits the song)'}\n"
            f"The song: «{c.get('name', '')}», {c.get('bpm', 0):.0f} BPM; the video is {plan['seconds']:.0f} s of it, "
            f"{len(plan['scenes'])} scenes.\n"
            + (looks.brief(plan) if looks.active(plan) else f"Mood: {plan.get('mood') or 'as the song suggests'}.\n")
            + f"The song's parts (times in the video):\n{c.get('map', '')}\n")


def _scene_schema(mode: str, clip: bool = False, plan: Optional[dict] = None) -> dict:
    props = {
        **({"shot": {"type": "string", "enum": list(SHOTS if mode != "none" else SHOTS_NONE)}} if clip else {}),
        "ru": {"type": "string"},
        "beats_en": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 3},
        "framing": {"type": "string", "enum": framings(plan)},
        "camera": {"type": "string", "enum": cameras(plan)},
        "sound_en": {"type": "string"},
        "place_en": {"type": "string"},
    }
    if mode == "none":
        props["to_en"] = {"type": "string"}
    if mode == "several":
        props["who"] = {"type": "array", "items": {"type": "integer"}, "minItems": 1, "maxItems": 3}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _cast_item(plan: Optional[dict] = None) -> dict:
    props = {"kind": {"type": "string", "enum": KINDS}} if plan and int(plan.get("rules_v") or 0) >= 4 else {}
    props |= {"gender": {"type": "string", "enum": GENDERS}, "age": {"type": "integer"}, "en": {"type": "string"},
             "outfit_en": {"type": "string"}, "ru": {"type": "string"}, "outfit_ru": {"type": "string"}}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _plan_schema(mode: str, n: int, cast_count: Optional[tuple[int, int]], plan: Optional[dict] = None) -> dict:
    props: dict = {"title_ru": {"type": "string"}, "style_en": {"type": "string"}, "audio_en": {"type": "string"}}
    if mode == "none":
        world = {"en": {"type": "string"}, "ru": {"type": "string"}}
        props["world"] = {"type": "object", "properties": world, "required": list(world), "additionalProperties": False}
    elif cast_count:
        props["cast"] = {"type": "array", "items": _cast_item(plan), "minItems": cast_count[0], "maxItems": cast_count[1]}
    props["scenes"] = {"type": "array", "items": _scene_schema(mode, plan=plan), "minItems": n, "maxItems": n}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _system(plan: dict) -> str:
    """The writer's rules (rules_v 6: no film grain in the style, NO_GRAIN_RULE; rules_v 7: ru in the third person,
    RU_THIRD); see _system_v5."""
    out = _system_v5(plan)
    if int(plan.get("rules_v") or 0) >= 6:
        out = out.replace("colour palette, film grain.", "colour palette.").replace("light, lens, palette, grain.", "light, lens, palette.") + NO_GRAIN_RULE
    if int(plan.get("rules_v") or 0) >= 7:
        out += RU_THIRD
    if int(plan.get("rules_v") or 0) >= 9:
        out = out.replace(FRAMING_RULE, FRAMING_RULE_V10 if int(plan.get("rules_v") or 0) >= 10 else FRAMING_RULE_V9)
    if int(plan.get("rules_v") or 0) >= 11 and plan.get("mode") != "none":
        out += WARDROBE_RULE
    return out


# rules_v 11 (2026-12-11, two GPU trials): heels in one scene and barefoot in the next, a jacket «on her shoulders» that
# became a flapping cape, a brown dress in one scene instead of the blue one. The outfit (outfit_en) is pasted into
# every scene by code; the beats must not dress the hero again. prompts.outfit_problem / wardrobe_problem send it back
WARDROBE_RULE = ("\n- One wardrobe for the whole video: each person's outfit_en - the top, the bottom (trousers, jeans, skirt or shorts, with their colour) or a one-piece (a dress, a jumpsuit), AND the footwear, always named - is "
                 "decided once and is the same in every scene. The beats never change, add or take off clothes or shoes, never "
                 "give a garment another colour, never say barefoot unless the idea asks for it. No loose or flying garments: no "
                 "jacket or coat over the shoulders, no cape, cloak, shawl or poncho, no scarf or fabric blowing in the wind - the "
                 "video model turns them into a flapping cape. Fitted clothes that are worn properly.")


# rules_v 9 (2026-12-11, «шесть крупностей»): the seven shot sizes of prompts.FRAMING, the writer picks among them
FRAMING_RULE = "- framing (wide / medium / close) and camera are separate fields"
FRAMING_RULE_V9 = ("- framing is the shot size: extreme_wide (the place, the people small in it), wide (the people and the place "
                   "around them), full (the whole figure head to toe), medium (from the waist up), medium_close (from the chest "
                   "up), close (the face), detail (one small thing or a hand filling the frame). framing and camera are separate fields")
FRAMING_RULE_V10 = FRAMING_RULE_V9.replace("detail (one small thing or a hand filling the frame)",
                                           "detail (one small object filling the frame - never a hand, a foot or another part of a body)")
assert FRAMING_RULE_V10 != FRAMING_RULE_V9
assert FRAMING_RULE in SYSTEM


def framings(plan: Optional[dict]) -> list[str]:
    """The shot sizes the writer may pick: the seven from rules_v 9, the three before (an older plan's schema stays word
    for word, and so its answers in the LLM cache)."""
    if plan is not None and int(plan.get("rules_v") or 0) >= 9:
        return list(prompts.FRAMING)
    return ["wide", "medium", "close"]


# rules_v 7: a local writer wrote «Она делает шаг вперёд, поёте уверенно» (2026-12-10, test 06) - the user's text slid
# into «you»; told plainly, the people are always «she / he / they»
RU_THIRD = ('\n- ru speaks of the people in the third person, as a narrator ("she sings", "he turns", "they laugh"), in correct '
            'grammar: never "you", never addressing the user or a character.')


def _system_v5(plan: dict) -> str:
    """The writer's rules; a clip's scenes are not 5 s each, nor are a 10 s grid's (plan.scene_seconds: the H3 rules
    stay word for word, and so its answers in the LLM cache). A plan of formula 2 (prompts.formula) gets its rules too."""
    base = SYSTEM_GENERIC if generic(plan) else SYSTEM
    if not plan.get("clip"):
        n = float(plan.get("scene_seconds") or SCENE_SECONDS)
        if n == SCENE_SECONDS:
            return base + _rules_v2(plan)
        return base.replace("Every scene is exactly 5 seconds; the model",
                              f"Every scene is {n:g} seconds (the last one may be shorter; each scene's length is given with it); the model").replace(
            "Five seconds hold about three small beats", f"{n:g} seconds hold up to three beats, each given its time") + _rules_v2(plan)
    return base.replace("Every scene is exactly 5 seconds; the model", "Every scene has its own length, given with it; the model").replace(
        "Five seconds hold about three small beats", "A scene holds about one small beat for every 2 seconds") + _rules_v2(plan)


# Formula 2 (prompts.formula, new plans): a continuation starts on the last frame of the scene before, so another
# framing there is a cut or a long zoom inside 5 s (147 of 232 continuations had one, 2026-10-30); _take_scene holds it
CONTINUE_RULE = ('\n- A "continue" scene keeps the framing of the scene it goes on from (it starts on that very frame); '
                 "to get closer use the camera push_in, to get wider pull_back.")


NO_TOOLS_RULE = ("\n- Never name a video model, an AI tool or software anywhere in style_en or the beats (no product or brand names, "
                 'no "Shot on <model>"): style_en says only how it looks - light, lens, palette, grain.')


# rules_v 6: the image model draws film grain for real into the start frame and the video model freezes it on the skin and
# the sky as a dotted texture (looks.ungrain); the style says nothing of grain or of the film it was «shot» on
NO_GRAIN_RULE = ("\n- No grain and no words about film anywhere in style_en or the beats: no film grain, noise, grainy, "
                 'no "shot on 35mm film", no film stock or Kodak. The look is light, lens, colour palette - the picture stays clean.')


def _rules_v2(plan: dict) -> str:
    return (CONTINUE_RULE if prompts.formula(plan) >= 2 else "") + (NO_TOOLS_RULE if int(plan.get("rules_v") or 0) >= 3 else "")


# A plan written since 2026-11-03 (`rules_v`, new_plan / new_clip_plan): the people's age and look follow the idea's own
# words - «девушка едет в ночном трамвае» got a stern 32-year-old twice, once with this rule at the end of the system
# text: it stands next to the cast's rules (_mode_rules), where the look is written. Nothing fixed: the idea's word
# decides, nothing said - the writer does. An older plan keeps its brief word for word (its LLM-cache answers).
RULES_V = 14   # 14: the timeline with lines keeps every action, WAN keeps the actions of a scene with lines, only explicit signage becomes lights (prompts._v14); 13: an indoor scene's weather stays outside the windows (prompts.style_in); 2: no «feminine, attractive» in the people's rules (LOOK_RULE_V2) and in Krea's portrait (hero.who_of)
              # 3: no model / tool names in the style (NO_TOOLS_RULE, looks.no_tools); a singer's calm mouth (SING_CALM, frames.SING_CALM)
              # 4: the hero may be an animal / creature / toy / robot (KIND_RULE, cast kind, hero.who_of, frames' «Only this one ...»)
              # 5: a clip with a non-person cast: the singer is that kind, no humans from the lyrics (CLIP_NONPERSON,
              #    prompts.human_in_nonperson_cast); looks.unphoto strips the adjective before «grain» too
              # 6: no film grain and no «shot on film» in any style or prompt (NO_GRAIN_RULE, looks.ungrain, prompts.style_of)
              # 7: the night tests of 2026-12-10 - a clip shows its singer in two scenes of three, inserts never in a row
              #    (CLIP_SHARE, prompts.insert_problem); the idea's own clothes win over a given hero's card for this video
              #    (OUTFIT_RULE, take_outfits); a scene from the user's photo starts with the idea's action at once
              #    (_start_note); ru tells of the people in the third person (RU_THIRD)
              # 8: a trial - a clip's singer sings in every scene the voice sings through, walking or not
              #    (CLIP_SING_V8, CLIP_SHARE_V8, prompts.sing_problem, HOW_SUNG), her scenes change framing (CLIP_VARIETY,
              #    prompts.framing_problem, _settle_clip); the autopilot's fixed inserts are never more than its share
              #    (clip_api.clip_plan: the delivery's 0.5 had made 3 of 6)
              # 9: seven shot sizes - extreme wide, wide, full, medium, medium close-up, close, detail (FRAMING_RULE_V9,
              #    framings, prompts.sing_framings); the scene's lens, depth and emotion are the user's picks, never the writer's
              # 10: an insert / detail shot shows objects and surroundings only, never a body part (CLIP_INSERT_V10,
              #    FRAMING_RULE_V10, prompts.insert_body_problem, _settle_inserts)
              # 11: one wardrobe for the whole video, no loose or flying garments, no bare feet the idea did not ask for
              #    (WARDROBE_RULE, prompts.wardrobe_problem, prompts.outfit_problem, _settle_wardrobe, prompts.outfit_hold);
              #    an insert at most clip.INSERT_MAX (clip.short_inserts, INSERT_SHORT_V11, _take_scene); a singer from the
              #    waist up does not walk fast (CLIP_SING_WALK_V11, prompts.walk_problem, _settle_walk)
              # 12: the night trials of 2026-12-12 - a place's picture draws its signs as lights (places.prompt_of,
              #    model_prompts.no_signs): «a flickering red neon sign» drew «NODEL POTEOL» over the motel, in every frame
              #    after it; a close scene's outfit words without the bottom and without a dangling «and scuffed»
PEOPLE_FROM_IDEA = (" The idea's own words for a person set their age and look: read them before choosing (in the "
                    "user's language: «девушка» - a girl, a young woman; «женщина» - a woman; «парень» - a young man; "
                    "«бабушка» - an old woman); when the idea says nothing about them, choose freely.")


PEOPLE_FROM_IDEA_V4 = (" For a person (kind person only), the idea's own words set their age and look: read them before choosing "
                       "(in the user's language: «девушка» - a girl, a young woman; «женщина» - a woman; «парень» - a young man; "
                       "«бабушка» - an old woman); when the idea says nothing about them, choose freely. An animal's look comes "
                       "from the idea's words and its species, not from this.")


def _rules_people(plan: dict) -> str:
    if int(plan.get("rules_v") or 0) >= 4 and plan.get("mode") != "none":
        return PEOPLE_FROM_IDEA_V4
    return PEOPLE_FROM_IDEA if plan.get("rules_v") and plan.get("mode") != "none" else ""


def _idea_only(idea: str) -> str:
    """The user's idea without the shot plan «Песня → клип» adds to it (autopilot.PLAN_HINT)."""
    return idea.split(" Shot plan:")[0].strip()


# Formula 2: a singing scene's start frame is drawn from its first beat (frames.prompt_of), and LTX sings surely only
# from a face to the camera with the mouth open
SING_FIRST_BEAT = ('\n- The first beat of a "sing" scene faces the camera, eyes open, singing: never in profile, never '
                   "with the eyes closed or the head thrown back.")

# rules_v 3: a wide mouth drew a grimace on the stills - the first beat sings softly, the lips only follow the words
SING_FIRST_BEAT_CALM = ('\n- The first beat of a "sing" scene faces the camera, eyes open, singing softly: the lips move with the words, '
                        "the mouth only slightly open, the face calm; never in profile, never with the eyes closed or the head "
                        "thrown back, never a wide-open mouth or a shout.")


# Formula 3: LTX sang from the frame as a still picture (one body movement in time keeps it alive), and waving arms or
# a thing in the hands smeared - the hands and the thing swam (the user, 2026-10-30; prompts.hand_problems checks it)
SING_BODY = ('\n- A "sing" scene: one body movement in time with the music - a nod, a sway of the shoulders, a step toward '
             "the camera - the face toward the camera.")
HANDS_RULE = ('\n- In "sing" and "perform" scenes the hands stay empty and below the shoulders: no waving, no arms raised or '
              "above the head, nothing held in the hands, no spinning around. The movement is a sway, a turn of the head, the "
              "shoulders, the hair in the wind, a step toward the camera.")


# rules_v 5: the lyrics are mood, not a description of the singer (2026-11-03: a robot vacuum's song about sunglasses and a
# rolled-down top turned scenes 1-4 into a young woman on a balcony)
CLIP_NONPERSON = ('\n- The cast has no person: the character of "who" N is exactly the kind in cast (a robot, an animal, a creature), in '
                  'EVERY scene, "sing" scenes too. It "sings" in its own way - lights pulsing, rolling, spinning, a nod, a body '
                  "movement in time with the beat - and never grows a human face, body or clothes. The sung words are the mood of "
                  "the scene, never a description of who sings: if they speak of sunglasses, a top, a dress, lips or a girl, show the "
                  "mood in the place, the light and the character's own movement. No human appears in any scene (no woman, man, "
                  "girl or boy) - nobody who is not in cast.")


# rules_v 7: «Mostly "sing" where the voice is» left the writer free to fill half a clip with heels, puddles and hands
# (2026-12-10, tests 06 and 09p: the singer in 5 scenes of 11); the share is said as a number, and inserts never come in a row
CLIP_MOSTLY = 'Mostly "sing" where the voice is; "perform" and "insert" in the instrumental parts and between the lines.'
CLIP_SHARE = ('Character 1 carries the video: at least two of every three scenes show them - "sing" where the voice is, '
              '"perform" in the instrumental parts. "insert" is a short breath between them: at most one scene in three, never two '
              'in a row, and none of your own where some inserts are already fixed for you.')
assert CLIP_MOSTLY in CLIP_RULES[0]

# rules_v 8: rules 7 said «"perform" in the instrumental parts», yet "perform" was still «walking toward the camera»:
# over a piece sung from end to end the writer made the walking scenes "perform", and the singer sang in 1 scene of 6
# (2026-12-10, test 04; the night before, with «Mostly "sing"», 5 of 5). Walking while singing is "sing" now, "perform"
# only where nobody sings, and the singer's scenes change framing and angle (all of test 04 was one walking shot);
# prompts.sing_problem and prompts.framing_problem send a scene back, _settle_clip decides what still fails
CLIP_SING_V8 = ('- "sing": character 1 (the singer) sings the words of the scene, the lips moving with them, the face clear and '
                'turned to the camera (framing close or medium). The body may move while singing - walking toward the camera, a '
                'sway, a step, a dance of the upper body: walking while singing is "sing", and its beats say the singer sings.')
CLIP_PERFORM_V8 = ('- "perform": only where nobody sings (an instrumental part, a gap between the lines): the body to the music - '
                   'swaying, dancing, walking toward the camera; the lips stay closed.')
CLIP_SHARE_V8 = ('Character 1 carries the video. Every scene the voice sings through ("voice: through most of the shot") is '
                 '"sing" unless its shot is fixed as "insert": at least half of all scenes sing. "perform" only where nobody '
                 'sings. "insert" is a short breath between them: at most one scene in three, never two in a row, and none of '
                 'your own where some inserts are already fixed for you.')
CLIP_VARIETY = ('\n- Vary the scenes of character 1: two of them in a row (inserts between do not count) never have the same '
                'framing - a close-up after a medium shot, a medium shot after a close-up, wide only for "perform"; change the '
                'angle too (low angle, from the side, eye level) and the spot of the place (a corner, a doorway, under the '
                'lights, the middle of the street), and spread the singing scenes over at least two places.')
assert CLIP_SING in CLIP_RULES[0] and CLIP_PERFORM in CLIP_RULES[0]

# rules_v 10 (a trial): an insert of «heels stepping on the pavement» drew a HAND holding the shoe on the
# asphalt, «hands adjust the dress» drew strangers' hands - the video model breaks anatomy in a body-part close-up. An
# insert (and a detail shot) shows objects and surroundings only; prompts.insert_body_problem sends a scene back,
# insert_object makes the last decision in code
CLIP_INSERT = '- "insert": a detail without a face - hands, light, fire, smoke, fabric, the place itself (a short breath between faces).'
CLIP_INSERT_V10 = ('- "insert": ONLY objects and the surroundings, never a part of a body or a person partly in frame: no hands, fingers, '
                   "feet, legs, shoes or heels being worn, lips, eyes. Good inserts: a neon sign reflected in a puddle, rain on glass, "
                   "a coffee cup, the city from above, a dropped earring on the wet ground, a car's headlights, smoke, fire, fabric "
                   "moving in the wind (a short breath between faces).")
INSERT_NONE_V10 = ('"insert" - a close detail (fire, a lamp, rain on glass, fabric)',
                   '"insert" - a close detail of an object or the place (fire, a lamp, rain on glass, a cup, a puddle with the lights in it), never a part of a body')
assert CLIP_INSERT in CLIP_RULES[0] and INSERT_NONE_V10[0] in CLIP_RULES[1]

# rules_v 11 (2026-12-11, two GPU trials): an insert is a short breath - at most clip.INSERT_MAX (a 6.2 s puddle stood
# almost still, twice a clip; the code cuts a long scene picked as an insert, _take_scene keeps the writer's own inserts
# off a long one); a singer seen from the waist up does not walk briskly or run (the model pulls the camera back to fit
# the walk and the face shrinks to half in a second - it looks like a jump, prompts.walk_problem)
INSERT_SHORT_V11 = " An insert only on a scene of at most 3 s."
CLIP_SING_WALK_V11 = ('\n- A "sing" scene framed medium or closer never walks briskly, strides, hurries or runs, and in a scene under '
                      '3 s it does not walk at all: the video model pulls the camera back to fit the walk and the face shrinks. '
                      'A slow step, a sway, a turn of the head instead.')


def _clip_rules(plan: dict) -> str:
    rules = CLIP_RULES[plan["mode"] == "none"]
    v8 = int(plan.get("rules_v") or 0) >= 8 and plan["mode"] != "none"
    if int(plan.get("rules_v") or 0) >= 7 and plan["mode"] != "none":
        rules = rules.replace(CLIP_MOSTLY, CLIP_SHARE_V8 if v8 else CLIP_SHARE)
    if v8:
        rules = rules.replace(CLIP_SING, CLIP_SING_V8).replace(CLIP_PERFORM, CLIP_PERFORM_V8) + CLIP_VARIETY
    if int(plan.get("rules_v") or 0) >= 5 and prompts.nonperson_cast(plan):
        rules += CLIP_NONPERSON
    if int(plan.get("rules_v") or 0) >= 9:   # the seven sizes: the chest-up one sings too
        rules = rules.replace("(framing close or medium)", "(framing close, medium_close or medium)")
    if int(plan.get("rules_v") or 0) >= 10:   # an insert shows objects, never a body part
        rules = rules.replace(CLIP_INSERT, CLIP_INSERT_V10).replace(*INSERT_NONE_V10)
    if int(plan.get("rules_v") or 0) >= 11 and plan["mode"] != "none":   # a short insert; a singer close up does not walk fast
        rules = rules.replace(CLIP_INSERT_V10, CLIP_INSERT_V10 + INSERT_SHORT_V11) + CLIP_SING_WALK_V11
    if plan["mode"] == "none" or prompts.formula(plan) < 2:
        return rules
    first = SING_FIRST_BEAT_CALM if int(plan.get("rules_v") or 0) >= 3 else SING_FIRST_BEAT
    return rules + first + (SING_BODY + HANDS_RULE if prompts.formula(plan) >= 3 else "")


def cameras(plan: Optional[dict]) -> list[str]:
    """The cameras the writer may pick: the handheld one from formula 3 (an older plan's schema stays word for word,
    and so its answers in the LLM cache), for a clip's live action only - a storyboard's scenes don't need it, and in
    anime or 3D animation it jumped and pulled away from the drawing (prompts.stylized)."""
    return [c for c in prompts.CAMERAS if c != "handheld" or (plan is not None and prompts.formula(plan) >= 3 and _hand_ok(plan))]


def _hand_ok(plan: dict) -> bool:
    """Formula 3's handheld camera for singers: a clip in live action (the plan's style once it is written)."""
    return bool(plan.get("clip")) and not prompts.stylized(plan) and not (looks.active(plan) and not looks.is_live(plan))


# Phase 10: the writer knows the model that shoots (plan["video"], the project's video model; none or H3 - the brief
# as it always was, so H3's answers stay in the LLM cache). What each does well and badly, from their makers' guides
# and our shots.
MODEL_NOTES = {
    "h3": "The video is shot by MiniMax H3. It makes the picture and the sound together from your text and speaks the lines in "
          "Russian with lip movement; it keeps a face from a photo (Ref2VA).",
    "ltx25": "The video is shot by LTX-2.5 (Lightricks), not H3. It shows one clear action per beat well and moves the camera "
             "smoothly; it holds no face from words alone from scene to scene, so give the people few, strong visual traits "
             "and repeat them in beats; fast action and crowds smear. It speaks the lines in Russian with lip movement.",
    "ltx23": "The video is shot by LTX-2.3 (Lightricks), not H3. It shows one clear action per beat well and moves the camera "
             "smoothly; it holds no face from words alone from scene to scene, so give the people few, strong visual traits "
             "and repeat them in beats; fast action and crowds smear. It speaks the lines in Russian with lip movement.",
    "wan5b": "The video is shot by WAN 2.2 5B, not H3. It makes NO sound and nobody speaks: no dialogue, sound_en is only a "
             "note. Slow, simple, continuous motion of one subject works best; avoid crowds, fast action and big camera "
             "moves - a static or slowly moving camera.",
}


def _model_note(plan: dict) -> str:
    key = "wan5b" if str(plan.get("video")).startswith("wan5b") else plan.get("video") or "h3"
    if key == "h3" and not generic(plan):
        return ""   # an older plan: the brief as it always was, H3's answers stay in the LLM cache
    note = MODEL_NOTES.get(key)
    return f"Video model: {_in_lang(note)}\n" if note else ""


def _brief(plan: dict) -> str:
    if plan.get("clip"):
        return _clip_brief(plan) + _model_note(plan) + items.writer_lines(plan)
    music = plan.get("music") or NO_MUSIC
    length = (f"Length: {len(plan['scenes'])} scenes x {SCENE_SECONDS} s = {len(plan['scenes']) * SCENE_SECONDS} s.\n" if not plan.get("scene_seconds")
              else f"Length: {len(plan['scenes'])} scenes, {plan['seconds']:g} s in all (each scene's seconds are given with it).\n")
    return (f"Idea ({client.lang()}): {plan['idea']}\n" + length
            + (looks.brief(plan) if looks.active(plan) else f"Mood: {plan.get('mood') or 'as the idea suggests'}.\n")
            + f"Music: {music}. audio_en describes the music and the overall soundscape of the whole video in one sentence.\n"
            + _model_note(plan)
            + items.writer_lines(plan))   # the user's Library items: "" without them


def _outline_text(plan: dict, want: set[int]) -> str:
    """The chapters of the outline (a long video) that the scenes being written belong to (a clip's: its song's
    parts, `chapter` on the scene)."""
    chapters = plan.get("outline") or []
    chains = sorted({plan["scenes"][i].get("chapter", plan["scenes"][i]["chain"]) for i in want})
    lines = [f"chapter {c + 1} (scenes {chapters[c]['first'] + 1}-{chapters[c]['last'] + 1}): {chapters[c]['en']}"
             + (f" [place: {chapters[c]['place_en']}]" if chapters[c].get("place_en") else "")
             for c in chains if c < len(chapters)]
    return "\n".join(lines)


def _grid_text(plan: dict, only: Optional[set[int]] = None) -> str:
    lines = []
    for s in plan["scenes"]:
        if only is not None and s["index"] not in only:
            continue
        if plan.get("clip"):
            lines.append(_clip_line(s, plan))
            continue
        src = prompts.from_of(plan, s)
        lines.append(f"scene {s['index'] + 1} ({s['start']:g}-{s['end']:g} s): {s['kind']}"
                     + (" - opens a new shot" if s["kind"] == "new" and s["index"] else "")
                     + (f" - goes on from the end of scene {src['index'] + 1}, not of the scene before it"
                        if src is not None and src["index"] != s["index"] - 1 else "") + _start_note(s, plan))
    return "\n".join(lines)


def _start_note(s: dict, plan: Optional[dict] = None) -> str:
    """A new scene that starts from the user's photo (prompts.starts_from_photo): the writer must begin from it. rules_v 7:
    the idea's action begins at once - «Оживить фото» got a first beat that only said what the photo shows («She stands
    still facing the camera») and the idea's step toward the light was hardly seen (2026-12-10, test 02)."""
    if not prompts.starts_from_photo(s):
        return ""
    seen = s.get("start_en") or "(not described yet)"
    if int((plan or {}).get("rules_v") or 0) >= 7:
        return (f" - STARTS FROM THE USER'S PHOTO: second 0 is exactly this picture: {seen} The idea's action starts at once from"
                " that pose and place: the first beat is already the idea's first action, never a beat that only says what the"
                " picture shows (no \"stands still\" or \"looks at the camera\" unless the idea says so), and the idea's actions"
                " all happen in the scenes, in its order. place_en is that place.")
    return (f" - STARTS FROM THE USER'S PHOTO: second 0 is exactly this picture: {seen} Begin from that very moment,"
            " pose and place and let the action grow out of it; place_en is that place.")


async def describe_starts(llm: client.Client, plan: dict, folder: Path, only: Optional[set[int]] = None,
                          again: bool = False) -> None:
    """Read the start photos the writer has not seen yet (or `again`): start_en, and place_en for the scene."""
    for s in plan["scenes"]:
        if not prompts.starts_from_photo(s) or (only is not None and s["index"] not in only) or (s.get("start_en") and not again):
            continue
        path = folder / s["start_photo"]
        if path.exists():
            d = await describe.describe_frame_with(llm, path)
            s["start_en"] = d["en"]
            if d["place_en"]:
                s["place_en"] = d["place_en"]


LONG = 16      # scenes; a longer video is written from an outline, in batches (write_long)
WINDOW = 4    # on a long video a rewrite sees this many scenes around the ones it writes, not the whole film
BATCH = 8     # scenes per call when writing / fixing a long video


def _near(plan: dict, want: set[int]) -> Optional[set[int]]:
    """On a long video: the indices within WINDOW of the scenes being written; None = all (a short video)."""
    if len(plan["scenes"]) <= LONG:
        return None
    return {j for i in want for j in range(i - WINDOW, i + WINDOW + 1)}


def _context(plan: dict, skip: set[int]) -> str:
    """The scenes that stay as they are, so a rewrite fits between them (on a long video only the neighbours)."""
    out, near = [], _near(plan, skip)
    for s in plan["scenes"]:
        if s["index"] in skip or not s.get("beats_en") or (near is not None and s["index"] not in near):
            continue
        out.append(f"scene {s['index'] + 1} ({s['kind']}): " + " ".join(s["beats_en"])
                   + (f" [place: {s['place_en']}]" if s["kind"] == "new" and s.get("place_en") else "")
                   + (f" [who: {', '.join(map(str, s['who']))}]" if s.get("who") else "")
                   + (f" [ends with: {s['to_en']}]" if s.get("to_en") else ""))
    return "\n".join(out)


def _locks_text(plan: dict) -> str:
    if plan["mode"] == "none":
        return "World: " + plan.get("world", {}).get("en", "")
    return "\n".join(f"Character {i + 1}: {c['en']} Outfit: {c.get('outfit_en', '')}" for i, c in enumerate(plan.get("cast") or []))


def _full_looks(plan: dict) -> None:
    """English texts: beside the English look the model leaves the user's one at «The woman» (gemma E4B, 2026-12-31) -
    the hero's card then shows the look itself."""
    if client.lang() != "English":
        return
    for c in plan.get("cast") or []:
        given = c.get("from_actor") or c.get("from_user") or c.get("from_photo")   # the user's own words stay
        if not given and len((c.get("ru") or "").split()) < 5 and c.get("en"):
            c["ru"] = c["en"][:1].upper() + c["en"][1:]


def _one_based(plan: dict, rows: list[dict]) -> list[dict]:
    """`who` of one whole reply counted from 1: a small model may count the cast from 0 ([0], [0], [1]), and row by row
    the 0 would be dropped and the 1 kept as the wrong character. Shifted only when there is a 0 and every number fits
    0..n-1; else the rows as they are (_take_scene drops what doesn't fit). The reply itself (cached) is not changed."""
    if plan["mode"] != "several":
        return rows
    n = len(plan.get("cast") or [])
    ids = [x for r in rows if isinstance(r.get("who"), list) for x in r["who"]]
    if 0 not in ids or not all(x in range(n) for x in ids):
        return rows
    return [{**r, "who": [x + 1 for x in r["who"]]} if isinstance(r.get("who"), list) else r for r in rows]


def _take_scene(plan: dict, index: int, d: dict) -> None:
    s = plan["scenes"][index]
    if plan["mode"] == "several" and isinstance(d.get("who"), list):
        n = len(plan.get("cast") or [])
        s["who"] = sorted({int(x) for x in d["who"] if isinstance(x, (int, float)) and 1 <= int(x) <= n})
    for k in ("ru", "beats_en", "framing", "camera", "sound_en", "place_en", "to_en"):
        if k in d:
            s[k] = [b.strip() for b in d[k] if b.strip()] if k == "beats_en" else str(d[k]).strip()
    if s["kind"] == "continue":
        s["place_en"] = ""   # a continuation has no place of its own: compose takes its chain's (or the previous to_en)
    if prompts.formula(plan) >= 2:
        _hold_framing(plan, s)
        if plan.get("clip"):
            s["sound_en"] = ""   # the song is the clip's sound; "her voice singing" here opened H3's mouths (CLIP_RULES asks for "" too)
    if plan.get("clip"):   # a shot kind the user picked, or of a scene the user wrote (the clip's skeleton), stays theirs
        own = s.get("shot_user") or s.get("source") == "user"
        shot = s.get("shot") if own else d.get("shot")
        if not own and shot == "insert" and long_insert(plan, s):   # rules_v 11: an insert is short
            shot = s.get("shot") if s.get("shot") not in (None, "insert") else "perform"
        clip_shot(plan, s, shot)
    s["source"] = "llm"


def long_insert(plan: dict, s: dict) -> bool:
    """rules_v 11: a clip's scene too long for an insert (clip.INSERT_MAX) - the writer's own insert there is not
    taken (a clip without people is all inserts and things: any length)."""
    from ..planner.clip import INSERT_MAX
    return (int(plan.get("rules_v") or 0) >= 11 and plan.get("mode") != "none"
            and float(s.get("seconds") or 0) > INSERT_MAX + 0.05)


def _hold_framing(plan: dict, s: dict) -> None:
    """Formula 2: a continuation starts on its source's last frame, so it keeps the source's framing; the writer's
    closer or wider one becomes the camera's push-in or pull-back (CONTINUE_RULE)."""
    src = prompts.from_of(plan, s)
    order = list(prompts.FRAMING)   # wide, medium, close
    if src is None or src.get("framing") not in order or s.get("framing") not in order:
        return
    want, have = order.index(s["framing"]), order.index(src["framing"])
    s["framing"] = src["framing"]
    if want != have:
        s["camera"] = "push_in" if want > have else "pull_back"


def check(plan: dict) -> list[int]:
    """Validate every scene, compose its prompt; the indices that fail."""
    bad = []
    for s in plan["scenes"]:
        if prompts.is_raw(s):   # the user's own prompt: nothing to check but that it is there
            s["locked"] = True
            s["problems"] = [] if prompts.is_written(s) else ["the prompt is empty"]
        else:
            s["problems"] = prompts.scene_problems(plan, s)
            if s["problems"]:
                bad.append(s["index"])
            s["problems"] += prompts.line_problems(plan, s)   # the user's to fix: not a reason to rewrite the scene
            # the writer has not read the start photo: the text describes another place and pose, and H3 cuts away from
            # the photo to it with a new face (2026-10-22, «Танец под грозу»). Only the user's button fixes it - not
            # sent back to the writer
            if prompts.starts_from_photo(s) and not s.get("start_en"):
                s["problems"].append("the scene starts from a photo the writer has not seen")
        s["problems_ru"] = [prompts.problem_ru(x) for x in s["problems"]]
        s["prompt"] = prompts.compose(plan, s)
    # the look and the style go into no prompt when every scene has its own (a clip imported from Remiqora): no warnings
    own = plan.get("manual") or all(prompts.is_raw(s) for s in plan.get("scenes") or [])
    plan["cast_problems"] = [] if own else prompts.cast_problems(plan) + prompts.style_problems(plan)
    plan["cast_problems_ru"] = [prompts.problem_ru(x) for x in plan["cast_problems"]]
    return bad


async def _fix_looks(llm: client.Client, plan: dict, seed: int) -> None:
    """The style and the cast / world, asked again once when they fail (a photo's hero is never touched)."""
    if not (prompts.cast_problems(plan) + prompts.style_problems(plan)):
        return
    mode = plan["mode"]
    props: dict = {"style_en": {"type": "string"}}
    keep = [c for c in plan.get("cast") or [] if _kept(c)]   # the user's look: theirs
    others = [c for c in plan.get("cast") or [] if not _kept(c)]
    if mode == "none":
        props["world"] = {"type": "object", "properties": {"en": {"type": "string"}, "ru": {"type": "string"}},
                          "required": ["en", "ru"], "additionalProperties": False}
    elif others:
        props["cast"] = {"type": "array", "items": _cast_item(plan), "minItems": len(others), "maxItems": len(others)}
    schema = {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
    now = {"style_en": plan.get("style_en", ""), **({"world": plan.get("world")} if mode == "none" else {"cast": others})}
    user = (_brief(plan) + "\n" + _mode_rules(plan) + "\n\nNow:\n" + json.dumps(now, ensure_ascii=False, indent=1)
            + "\n\nProblems to fix:\n" + "\n".join(prompts.cast_problems(plan) + prompts.style_problems(plan))
            + "\n\nRewrite these fields so they pass; keep who the characters are and what the video looks like.")
    d = await llm.chat_json(_system(plan), user, schema, temperature=0.6, seed=seed, max_tokens=1200)
    plan["style_en"] = str(d.get("style_en") or plan.get("style_en", "")).strip()
    if mode == "none":
        plan["world"] = d.get("world") or plan["world"]
    elif others and d.get("cast"):
        plan["cast"] = keep + list(d["cast"])
        prompts.fix_cast(plan)
        _full_looks(plan)
    looks.apply(plan)   # «Вид»: style_en from the look, the heroes by its rules
    items.dress(plan)   # the video's clothes items (plan["items"]) on the first hero


async def _rewrite(llm: client.Client, plan: dict, indices: list[int], why: dict[int, list[str]], how: str, seed: int,
                   different: bool = False, ru_only: bool = False) -> None:
    """Rewrite some scenes in one call, the rest of the plan given as fixed context. `different`: the current text is
    shown as what not to repeat (otherwise a small model hands the same scene back). `ru_only`: only the Russian text
    is shown - the English must follow it, and with the old English in sight a small model just keeps it."""
    want = set(indices)
    item = _scene_schema(plan["mode"], bool(plan.get("clip")), plan)
    item = {**item, "properties": {"scene": {"type": "integer"}, **item["properties"]}, "required": ["scene", *item["required"]]}
    schema = {"type": "object", "properties": {"scenes": {"type": "array", "items": item, "minItems": len(want), "maxItems": len(want)}},
              "required": ["scenes"], "additionalProperties": False}
    label = "old version, do NOT repeat its actions or wording" if different else _in_lang("the user's Russian text") if ru_only else "now"
    keys = ("ru",) if ru_only else ("ru", "beats_en", "place_en", "to_en")
    current = "\n".join(f"scene {i + 1} {label}: " + json.dumps({k: plan["scenes"][i].get(k) for k in keys},
                                                             ensure_ascii=False) for i in sorted(want))
    named = "ru " if client.lang() == "Russian" else "local "   # «ru must tell ...»: the field as the model sees it (client.neutral)
    problems = "\n".join(f"scene {i + 1}: " + "; ".join(re.sub(r"^ru ", named, x) for x in p) for i, p in why.items() if p)
    user = (_brief(plan) + "\n" + _mode_rules(plan) + (("\n" + _clip_rules(plan)) if plan.get("clip") else "")
            + "\n\n" + _locks_text(plan)
            + f"\nStyle: {plan.get('style_en', '')}\n\n" + ("The whole video:\n" + _grid_text(plan) if _near(plan, want) is None
               else f"The video has {len(plan['scenes'])} scenes; around these ones:\n" + _grid_text(plan, _near(plan, want)))
            + (f"\n\nThe story of these scenes (follow it):\n{_outline_text(plan, want)}" if plan.get("outline") else "")
            + "\n\nScenes that stay as they are:\n" + (_context(plan, want) or "(none)")
            + f"\n\n{how}\n" + current + (f"\n\nProblems to fix:\n{problems}" if problems else "")
            + f"\n\nAnswer with scenes {', '.join(str(i + 1) for i in sorted(want))} (field scene = its number).")
    d = await llm.chat_json(_system(plan), user, schema, temperature=1.0 if different else 0.8, seed=seed,
                            max_tokens=500 * len(want) + 200)
    got = _one_based(plan, d.get("scenes", []))
    order = sorted(want)
    numbers = [int(s.get("scene", 0)) - 1 for s in got]
    if sorted(numbers) != order:   # a small model numbers its answer 1, 2... whatever was asked: take them in order
        numbers = order[: len(got)]
    for i, s in zip(numbers, got):
        _take_scene(plan, i, s)


async def _fix_round(llm: client.Client, plan: dict, seed: int, only: Optional[set[int]] = None) -> None:
    """Validate; the failing scenes go back once with their problems; what still fails stays marked.
    `only`: a rewrite of some scenes may fix just those - not the style or the cast (that would change every scene's
    prompt and throw the whole shot cache away), not other scenes, never a locked one."""
    if only is None:
        await _fix_looks(llm, plan, seed + 2)
    bad = [i for i in check(plan) if (only is None or i in only) and not plan["scenes"][i].get("locked")]
    for k in range(0, len(bad), BATCH):   # a long video can have dozens: a few per call
        part = bad[k:k + BATCH]
        await _rewrite(llm, plan, part, {i: plan["scenes"][i]["problems"] for i in part},
                       "Rewrite these scenes so they pass the rules; keep what the scene is about.", seed + 1 + k)
    if bad:
        check(plan)
        changed = _settle_clip(plan, bad, only)
        if _settle_inserts(plan, only):   # rules_v 10: an insert still naming a body part gets an object of its place
            changed = True
        if _settle_wardrobe(plan, only) | _settle_walk(plan, only):   # rules_v 11: one outfit; a singer close up does not walk fast
            changed = True
        if changed:
            check(plan)
    for s in plan["scenes"]:
        s["status"] = "check" if s["problems"] else "ok"


def _settle_inserts(plan: dict, only: Optional[set[int]] = None) -> bool:
    """rules_v 10: an insert or a detail shot that still names a body part after the writer's fixing round gets an object
    of its place instead (prompts.insert_object) - the ru text too; so does one whose English the round made clean but
    whose Russian it handed back as it was (prompts.insert_ru_problem: the board told the old body part over a puddle).
    -> whether anything changed."""
    changed = False
    for s in plan.get("scenes") or []:
        if (only is None or s["index"] in only) and (prompts.insert_body_problem(plan, s) or prompts.insert_ru_problem(plan, s)):
            ru, en = prompts.insert_object(s)
            s["beats_en"] = [en]
            s["to_en"] = en
            s["ru"] = ru
            changed = True
    return changed


def _settle_wardrobe(plan: dict, only: Optional[set[int]] = None) -> bool:
    """rules_v 11: what the fixing round left of a hero scene dressing the hero again is cut in code - its sentences of a
    loose or flying garment or bare feet, in the English and in the Russian alike (prompts.wardrobe_cut); a beat left
    empty becomes a plain one. A garment of another colour stays marked for the user. -> whether anything changed."""
    changed = False
    for s in plan.get("scenes") or []:
        if (only is not None and s["index"] not in only) or not prompts.wardrobe_problem(plan, s):
            continue
        beats = [prompts.wardrobe_cut(b) for b in s.get("beats_en") or []]
        if beats == list(s.get("beats_en") or []):
            continue   # nothing of the kind to cut (a colour, a footwear): left for the user
        beats = [b for b in beats if b.strip()] or [_plain_beat(plan, s)]
        s["beats_en"] = beats
        s["to_en"] = prompts.wardrobe_cut(s.get("to_en") or "")
        ru = prompts.wardrobe_cut(s.get("ru") or "", ru=True)
        s["ru"] = ru or s.get("ru") or ""   # a short true text over a long stale one
        changed = True
    return changed


def _settle_walk(plan: dict, only: Optional[set[int]] = None) -> bool:
    """rules_v 11: a singer framed medium or closer still walking fast after the round takes a slow step instead
    (prompts.walk_calm). -> whether anything changed."""
    changed = False
    for s in plan.get("scenes") or []:
        if (only is None or s["index"] in only) and prompts.walk_problem(plan, s):
            s["beats_en"] = [prompts.walk_calm(b) for b in s.get("beats_en") or []]
            changed = True
    return changed


def _plain_beat(plan: dict, s: dict) -> str:
    g = (plan.get("cast") or [{}])[0].get("gender")
    if s.get("shot") == "sing":
        return SING_BEAT.get(g, SING_BEAT[""])
    return {"female": "She stands still and looks at the camera.", "male": "He stands still and looks at the camera."}.get(
        g, "They stand still and look at the camera.")


SING_BEAT = {"female": "She faces the camera and sings softly, a slight sway of the shoulders.",
             "male": "He faces the camera and sings softly, a slight sway of the shoulders.",
             "": "They face the camera and sing softly, a slight sway of the shoulders."}


def _settle_clip(plan: dict, bad: list[int], only: Optional[set[int]] = None) -> bool:
    """rules_v 8: what the fixing round left of a clip's singer problems is decided in code - a scene sent back that
    the voice still sings through becomes "sing" (in a close or medium framing), then, in order, a scene of the singer
    framed like the singer's scene before it gets another framing (prompts.other_framing) - any scene the round may
    touch (`only`, all when None), as a scene made "sing" may now match the next one. -> whether anything changed."""
    if not prompts._singer_clip(plan):
        return False
    changed = False
    for i in bad:
        s = plan["scenes"][i]
        if not s.get("locked") and prompts.sing_problem(plan, s):
            clip_shot(plan, s, "sing")
            if s.get("framing") not in prompts.sing_framings(plan):
                s["framing"] = prompts.other_framing(plan, s)
            # a singer is shot from her face: a beat walking away from the camera would turn her back on the words
            beats = s.get("beats_en") or []
            keep = [b for b in beats if not prompts.AWAY.search(b)]
            if len(keep) != len(beats):
                s["beats_en"] = keep or [SING_BEAT.get((plan.get("cast") or [{}])[0].get("gender"), SING_BEAT[""])]
            changed = True
    for s in plan["scenes"]:
        if (only is None or s["index"] in only) and not s.get("locked") and prompts.framing_problem(plan, s):
            s["framing"] = prompts.other_framing(plan, s)
            changed = True
    return changed


# Phase 2's open point: the writer picks "static" for nearly every scene though asked to vary (gemma: 14 of 16). A new
# storyboard with more than half static gets every other static scene a calm move by what happens in it - someone
# walking or running: alongside; a close shot: a slow push-in; else in turn the calm ones. WAN keeps its static camera
# (its note asks for it); a clip has its own (planner/clip.vary_cameras).
_WALK = re.compile(r"\b(walk|walks|walking|run|runs|running|stride|strides|steps?|rides?|riding|drives?|driving)\b", re.I)
_CALM = ("push_in", "pan", "pull_back", "orbit", "rise")


def vary_cameras(plan: dict) -> None:
    if plan.get("clip") or str(plan.get("video")).startswith("wan5b"):
        return
    scenes = plan.get("scenes") or []
    static = [x for x in scenes if x.get("camera") == "static" and not x.get("locked")]
    if len(static) * 2 <= len(scenes):
        return
    k = 0
    for x in static[1::2]:
        if _WALK.search(" ".join(x.get("beats_en") or [])):
            x["camera"] = "track_side"
        elif x.get("framing") in ("close", "medium_close", "detail"):
            x["camera"] = "push_in"
        else:
            x["camera"] = _CALM[k % len(_CALM)]
            k += 1


def _kept(c: dict) -> bool:
    """A cast member whose look is the user's: from their photo, their own words or a library actor."""
    return bool(c.get("from_photo") or c.get("from_user") or c.get("from_actor"))


def fixed_cast(plan: dict) -> Optional[list[dict]]:
    """The cast given whole from the actor library (actors.cast_member): the writer invents nobody and changes nobody."""
    cast = plan.get("cast") or []
    return cast if plan.get("mode") != "none" and cast and all(c.get("from_actor") for c in cast) else None


def fixed_text(cast: list[dict]) -> str:
    """The writer's lines about a cast given from the library: who is who, by number and by the name the idea uses."""
    rows = []
    for k, c in enumerate(cast, 1):
        nm = (c.get("name") or "").strip()
        rows.append(f"Character {k}" + (f" (called «{nm}» in the idea)" if nm else "") + f": {c.get('en', '')} Outfit: {c.get('outfit_en', '')}")
    names = any((c.get("name") or "").strip() for c in cast)
    return (f"\n\nThe cast is fixed from the user's actor library: exactly {len(cast)} "
            + ("character" if len(cast) == 1 else "characters") + ", in this order; do not add, remove or change anyone, "
            "do not repeat their looks in the beats:\n" + "\n".join(rows)
            + (_in_lang("\nThe idea calls them by these names: in the English fields refer to them as the rules say, never by name; "
                        "the Russian text may use the names.") if names else ""))


# rules_v 7: the idea's own clothes win over a given hero's card for this video - «она идёт ... на каблуках» got the
# actor's cargo pants and bare feet in every singing scene and heels only in the inserts (2026-12-10, test 06). The
# outfit is pasted into every scene by code, so the writer gives it: the card's outfit with the idea's pieces in place,
# and the words of the idea it took them from (take_outfits keeps the card's outfit unless those words are the idea's).
OUTFIT_RULE = ("\n\noutfits: one entry per fixed character above, in order. The idea decides what they wear in this video: when the "
               "idea itself names clothes or shoes for that character (e.g. «на каблуках» - high heels, «в красном платье» - a red "
               "dress), idea_words is those words copied exactly from the idea, outfit_en is their outfit for this video - the "
               "card's outfit with the idea's pieces in place of what they replace (shoes replace shoes, a dress replaces the top "
               "and the trousers), the rest of the card kept - and outfit_ru is the same outfit in the user's language. When the "
               "idea says nothing about what that character wears, all three are \"\" and the card's outfit stays.")


def given_count(plan: dict, fixed: Optional[list[dict]], hero: Optional[dict], more: Optional[list[dict]] = None) -> int:
    """rules_v 7: how many characters at the head of the cast are given to the writer as they are (the library's, the
    photo's, the user's words, the graph's heroes) and so may get the idea's clothes (OUTFIT_RULE); 0 for an older plan."""
    if int(plan.get("rules_v") or 0) < 7 or plan.get("mode") == "none":
        return 0
    return len(fixed) if fixed else (1 + len(more or [])) if hero else 0


def with_outfits(schema: dict, n: int) -> dict:
    """The answer's schema with `outfits` (OUTFIT_RULE) for n given characters; n 0 - as it is."""
    if not n:
        return schema
    item = {"type": "object", "properties": {k: {"type": "string"} for k in ("idea_words", "outfit_en", "outfit_ru")},
            "required": ["idea_words", "outfit_en", "outfit_ru"], "additionalProperties": False}
    props = {**schema["properties"], "outfits": {"type": "array", "items": item, "minItems": n, "maxItems": n}}
    return {**schema, "properties": props, "required": list(props)}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s-]", " ", (text or "").lower().replace("ё", "е"))).strip()


def in_idea(words: str, idea: str) -> bool:
    """The words are the idea's own: as they are, or every word of them (its first five letters - «каблуках» /
    «каблуки») in it."""
    w, i = _norm(words), _norm(_idea_only(idea))
    if not w or not i:
        return False
    if w in i:
        return True
    toks = [t for t in w.split() if len(t) >= 3]
    return bool(toks) and all(t[:5] in i for t in toks)


def take_outfits(plan: dict, got: list, n: int) -> None:
    """The writer's `outfits` onto the first n characters: an outfit only where its idea_words are the idea's own (a
    writer that dresses a hero by its own taste changes nothing); the card's outfit kept beside it (`outfit_card`)."""
    cast = plan.get("cast") or []
    for c, d in zip(cast[:n], got or []):
        if not isinstance(d, dict):
            continue
        words, en = str(d.get("idea_words") or "").strip(), str(d.get("outfit_en") or "").strip()
        if not words or not en or not in_idea(words, plan.get("idea") or ""):
            continue
        c.setdefault("outfit_card", {"en": c.get("outfit_en", ""), "ru": c.get("outfit_ru", "")})
        c.update(outfit_en=en, outfit_ru=str(d.get("outfit_ru") or "").strip() or c.get("outfit_ru", ""), outfit_idea=words)


async def _given_looks(llm: client.Client, plan: dict, folder: Optional[Path]) -> None:
    """Library actors (from_actor) without an English look: no words at all - their picture described (the vision
    model, as a photo's hero is); Russian words only - put into English (rewrite_looks). The others stay word for word."""
    cast = (plan.get("cast") or []) if plan.get("mode") != "none" else []
    for c in cast:
        if c.get("from_actor") and not (c.get("en") or "").strip() and not (c.get("ru") or "").strip() and folder and c.get("photo"):
            h = await describe.describe_with(llm, folder / c["photo"], kind=c.get("kind") or "person")
            c.update({k: h.get(k, c.get(k, "")) for k in ("gender", "age", "en", "outfit_en", "ru", "outfit_ru")})
    dirty = [i for i, c in enumerate(cast) if c.get("from_actor") and c.get("ru_dirty")]
    if dirty:
        await rewrite_looks(plan, dirty)


def new_plan(idea: str, seconds: float, mode: str, mood: str = "", music: str = "", hero: Optional[dict] = None,
             seed: int = 1, model: Optional[str] = None, scene_seconds: float = SCENE_SECONDS) -> dict:
    """An empty storyboard on the grid. `scene_seconds`: the video model's scene (videomodels.Card.grid_seconds) - 10 s
    for LTX; the plan then keeps it (`scene_seconds`: a scene added later gets it, the writer is told)."""
    slots = grid(seconds, mode, scene_seconds)
    plan = {"idea": idea.strip(), "seconds": slots[-1].end, "mode": mode, "mood": mood, "music": music, "lang": i18n.text(),
            "seed": seed, "model": model, "title_ru": "", "style_en": "", "audio_en": "", "prompt_v": prompts.PROMPT_V, "rules_v": RULES_V,
            "scenes": [{**s.public(), "ru": "", "beats_en": [], "framing": "medium", "camera": "static", "sound_en": "",
                        "place_en": "", "to_en": "", "locked": False, "source": "", "status": "", "problems": [], "prompt": ""}
                       for s in slots]}
    if scene_seconds != SCENE_SECONDS:
        plan["scene_seconds"] = scene_seconds
    plan["generic"] = True   # the writer's brief does not name H3 (SYSTEM_GENERIC; the model's notes: MODEL_NOTES)
    if mode == "none":
        plan["world"] = {"en": "", "ru": ""}
    else:
        plan["cast"] = [hero] if hero else []
    return plan


async def write(plan: dict, photo: Optional[Path] = None, folder: Optional[Path] = None) -> dict:
    """Fill a fresh plan (new_plan) in one call + one fixing round. `photo`: the hero's photo, described first in the
    same model load (people modes only). `folder`: the project's, where the scenes' start photos are."""
    client.use_lang(i18n.plan_lang_name(plan))   # the video's language (i18n.plan_lang)
    t0 = time.time()
    mode, n = plan["mode"], len(plan["scenes"])
    if n > LONG:
        return await write_long(plan, photo, folder)
    async with client.session(plan.get("model")) as llm:
        await looks.decide(llm, plan)   # «Решит сценарист»: a delivery and a look picked first
        if folder:
            await describe_starts(llm, plan, folder)
        if photo and mode != "none" and not plan.get("cast"):
            h = await describe.describe_with(llm, photo)
            plan["cast"] = [{**{k: h.get(k, "") for k in ("gender", "age", "en", "outfit_en", "ru", "outfit_ru")}, "from_photo": True}]
        own = (plan.get("cast") or [None])[0] if mode != "none" else None
        if own and own.get("from_user") and own.get("ru_dirty") and int(plan.get("rules_v") or 0) >= 4:   # «Герой своими словами»
            await rewrite_looks(plan, [0])
        await _given_looks(llm, plan, folder)   # library actors: only a missing look is written
        hero = (plan.get("cast") or [None])[0] if mode != "none" else None
        fixed = fixed_cast(plan)
        cast_count = None
        if mode == "one" and not hero:
            cast_count = CAST_COUNT["one"]
        elif mode == "several" and not fixed:
            cast_count = (1, 2) if hero else CAST_COUNT["several"]
        # the graph's other heroes («Кино»): fixed too - the cast is exactly them, so the beats and `who` name the right people
        more = [c for c in (plan.get("cast") or [])[1:3] if (c.get("en") or "").strip()] if mode == "several" and hero and not fixed else []
        if more:
            cast_count = (len(more), len(more))
        user = _brief(plan) + "\n" + _mode_rules(plan)
        if fixed:   # the home's actors: the cast is exactly them, kept as they are (no cast in the answer)
            user += fixed_text(fixed)
        elif hero:
            user += ("\n\nCharacter 1 is fixed from the user's " + ("own description" if hero.get("from_user") else "photo") + ", do not change or repeat it" + (", list only the others in cast" if mode == "several" else "")
                     + f":\n{hero['en']} Outfit: {hero.get('outfit_en', '')}")
            if more:
                user += (f"\nThe others are fixed too: there are exactly {len(more) + 1} people, your cast lists only these {len(more)}, "
                         "in this order, with these looks:\n" + "\n".join(f"Character {k}: {c['en']} Outfit: {c.get('outfit_en', '')}"
                                                                 for k, c in enumerate(more, 2)))
        given = given_count(plan, fixed, hero, more)
        if given:
            user += OUTFIT_RULE
        user += "\n\nThe scenes (fixed, write exactly one entry per line, in order):\n" + _grid_text(plan)
        d = await llm.chat_json(_system(plan), user, with_outfits(_plan_schema(mode, n, cast_count, plan), given), temperature=0.8,
                                seed=plan["seed"], max_tokens=420 * n + 900 + 150 * given)
        for k in ("title_ru", "style_en", "audio_en"):
            plan[k] = str(d.get(k, "")).strip()
        if mode == "none":
            plan["world"] = d.get("world") or plan["world"]
        elif cast_count:
            plan["cast"] = ([hero] if hero else []) + list(d.get("cast") or [])
        take_outfits(plan, d.get("outfits") or [], given)   # rules_v 7: the idea's clothes for this video
        prompts.fix_cast(plan)
        _full_looks(plan)
        looks.apply(plan)   # «Вид»: style_en from the look, the heroes by its rules
        items.dress(plan)   # the video's clothes items (plan["items"]) on the first hero
        for i, s in enumerate(_one_based(plan, d.get("scenes", [])[:n])):
            _take_scene(plan, i, s)
        await _fix_round(llm, plan, plan["seed"])
        vary_cameras(plan)
        items.carry(plan)   # a prop not put down elsewhere: in the first hero's hands (items.unplaced)
        plan["writer"] = {"model": llm.model.name, "seconds": round(time.time() - t0, 1), "calls": llm.calls, "cached": llm.cached}
    return plan


def _in_lang(text: str) -> str:
    """An app-owned line of a user message (chat_json changes «Russian» in the system one only): the text language in
    force put in. Russian: word for word as it was. Never for a text with the user's words in it."""
    name = client.lang()
    if name == "Russian":
        return text
    if name == "English":   # beside the English fields «the same in English» says nothing
        for old, new in (("the same in Russian", "a plain description of the same in English"),
                         ("what the Russian says", "what local says"), ("the Russian text may use", "the field local may use")):
            text = text.replace(old, new)
    return client.neutral(text.replace("Russian", name))   # the fields as the model sees them (client.neutral)


OUTLINE_RULES = """This is a long film. First write its outline: one chapter per chain of scenes (a chain is a "new"
scene and the continuations after it - one place, one continuous moment). The chapters together tell the whole story like
a feature film: a strong opening, rising action, turns, a climax and an ending, never repeating themselves. Each chapter:
en - 1-2 English sentences, what happens in it, concrete and visual; ru - the same in Russian; place_en - where it happens
(one sentence: place, light, time of day). Change places, scale and rhythm between chapters like a film editor would."""


def _outline_schema(mode: str, chains: int, cast_count: Optional[tuple[int, int]], plan: Optional[dict] = None) -> dict:
    ch = {"en": {"type": "string"}, "ru": {"type": "string"}, "place_en": {"type": "string"}}
    props: dict = {"title_ru": {"type": "string"}, "style_en": {"type": "string"}, "audio_en": {"type": "string"},
                   "chapters": {"type": "array", "items": {"type": "object", "properties": ch, "required": list(ch),
                                                           "additionalProperties": False}, "minItems": chains, "maxItems": chains}}
    if mode == "none":
        world = {"en": {"type": "string"}, "ru": {"type": "string"}}
        props["world"] = {"type": "object", "properties": world, "required": list(world), "additionalProperties": False}
    elif cast_count:
        props["cast"] = {"type": "array", "items": _cast_item(plan), "minItems": cast_count[0], "maxItems": cast_count[1]}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


async def write_long(plan: dict, photo: Optional[Path] = None, folder: Optional[Path] = None) -> dict:
    """A long video (more than LONG scenes, up to 15 min): an outline first - the cast or world, the style and one
    chapter per chain - then the scenes in batches of about BATCH, each batch seeing its chapters and its neighbours,
    then the fixing round in batches. One model load for all of it."""
    client.use_lang(i18n.plan_lang_name(plan))   # the video's language (i18n.plan_lang)
    t0 = time.time()
    mode, n = plan["mode"], len(plan["scenes"])
    chains = sorted({s["chain"] for s in plan["scenes"]})
    async with client.session(plan.get("model")) as llm:
        await looks.decide(llm, plan)   # «Решит сценарист»: a delivery and a look picked first
        if folder:
            await describe_starts(llm, plan, folder)
        if photo and mode != "none" and not plan.get("cast"):
            h = await describe.describe_with(llm, photo)
            plan["cast"] = [{**{k: h.get(k, "") for k in ("gender", "age", "en", "outfit_en", "ru", "outfit_ru")}, "from_photo": True}]
        await _given_looks(llm, plan, folder)   # library actors: only a missing look is written
        hero = (plan.get("cast") or [None])[0] if mode != "none" else None
        fixed = fixed_cast(plan)
        cast_count = None
        if mode == "one" and not hero:
            cast_count = CAST_COUNT["one"]
        elif mode == "several" and not fixed:
            cast_count = (1, 2) if hero else CAST_COUNT["several"]
        spans = []
        for c in chains:
            idx = [s["index"] for s in plan["scenes"] if s["chain"] == c]
            spans.append((c, idx[0], idx[-1]))
        user = (_brief(plan) + "\n" + _mode_rules(plan) + "\n\n" + _in_lang(OUTLINE_RULES)
                + f"\n\nThe film has {n} scenes in {len(chains)} chains:\n"
                + "\n".join(f"chapter {c + 1}: scenes {a + 1}-{b + 1} ({sum(grid_seconds(plan['scenes'][i]) for i in range(a, b + 1)):g} s)" for c, a, b in spans))
        if fixed:
            user += fixed_text(fixed)
        elif hero:
            user += (f"\n\nCharacter 1 is fixed from the user's photo, do not change it:\n{hero['en']} Outfit: {hero.get('outfit_en', '')}")
        given = given_count(plan, fixed, hero)
        if given:
            user += OUTFIT_RULE
        d = await llm.chat_json(_system(plan), user, with_outfits(_outline_schema(mode, len(chains), cast_count, plan), given),
                                temperature=0.8, seed=plan["seed"], max_tokens=140 * len(chains) + 1600 + 150 * given)
        for k in ("title_ru", "style_en", "audio_en"):
            plan[k] = str(d.get(k, "")).strip()
        if mode == "none":
            plan["world"] = d.get("world") or plan["world"]
        elif cast_count:
            plan["cast"] = ([hero] if hero else []) + list(d.get("cast") or [])
        take_outfits(plan, d.get("outfits") or [], given)   # rules_v 7: the idea's clothes for this video
        prompts.fix_cast(plan)
        _full_looks(plan)
        looks.apply(plan)   # «Вид»: style_en from the look, the heroes by its rules
        items.dress(plan)   # the video's clothes items (plan["items"]) on the first hero
        got = d.get("chapters") or []
        plan["outline"] = [{"chain": c, "first": a, "last": b, **{k: str((got[k_i] if k_i < len(got) else {}).get(k, "")).strip()
                                                                    for k in ("en", "ru", "place_en")}}
                           for k_i, (c, a, b) in enumerate(spans)]
        # the scenes, a couple of chapters at a time
        batch: list[int] = []
        for c, a, b in spans:
            batch += list(range(a, b + 1))
            if len(batch) >= BATCH or c == spans[-1][0]:
                await _rewrite(llm, plan, batch, {}, "Write these scenes, following their chapters of the story; the beats of a "
                               "continuation go on from the scene before it.", plan["seed"] + 10 + batch[0])
                for i in batch:   # a new scene without a place takes its chapter's
                    sc = plan["scenes"][i]
                    if sc["kind"] == "new" and not sc.get("place_en"):
                        sc["place_en"] = plan["outline"][sc["chain"]].get("place_en", "")
                batch = []
        await _fix_round(llm, plan, plan["seed"])
        vary_cameras(plan)
        items.carry(plan)   # a prop not put down elsewhere: in the first hero's hands (items.unplaced)
        plan["writer"] = {"model": llm.model.name, "seconds": round(time.time() - t0, 1), "calls": llm.calls,
                          "cached": llm.cached, "long": True}
    return plan


def clip_chapters(scenes: list[dict]) -> list[dict]:
    """A clip's parts: runs of scenes of one part of the song (its kind, the chorus) - the treatment's lines."""
    out: list[dict] = []
    for s in scenes:
        key = (s.get("part"), bool(s.get("chorus")))
        if out and out[-1]["key"] == key:
            out[-1]["last"] = s["index"]
            out[-1]["end"] = s["end"]
        else:
            out.append({"key": key, "part": s.get("part"), "loud": bool(s.get("loud")), "first": s["index"], "last": s["index"],
                        "start": s["start"], "end": s["end"]})
    for c in out:
        c.pop("key")
    return out


def new_clip_plan(idea: str, mode: str, mood: str, song_info: dict, slots: list[dict], seed: int = 1,
                  model: Optional[str] = None) -> dict:
    """A clip's plan before the writer: the scenes cut on the song (planner/clip.py), each "new" with its own length.
    `song_info`: {song, name, from, to, bpm, bar_s} - the song's id and the fragment in its time."""
    scenes, t = [], 0.0
    for i, x in enumerate(slots):
        scenes.append({"index": i, "kind": "new", "chain": i, "start": round(t, 4), "end": round(t + x["seconds"], 4), **x,
                       "ru": "", "beats_en": [], "framing": "medium", "camera": "static", "sound_en": "", "place_en": "",
                       "to_en": "", "locked": False, "source": "", "status": "", "problems": [], "prompt": ""})
        t += x["seconds"]
    for k, c in enumerate(clip_chapters(scenes)):
        for s in scenes[c["first"]: c["last"] + 1]:
            s["chapter"] = k
    plan = {"idea": idea.strip(), "seconds": round(t, 3), "mode": mode, "mood": mood, "music": "", "seed": seed, "model": model, "lang": i18n.text(),
            "title_ru": "", "style_en": "", "audio_en": "", "no_music": True, "clip": {**song_info}, "scenes": scenes,
            "prompt_v": prompts.PROMPT_V, "generic": True, "rules_v": RULES_V}
    plan["clip"]["map"] = _song_map(plan)
    from ..planner.clip import PREROLL
    plan["clip"]["preroll"] = PREROLL   # a new clip only: its scenes from a picture are shot longer, their warm-up cut (render.preroll)
    if mode == "none":
        plan["world"] = {"en": "", "ru": ""}
    else:
        plan["cast"] = []
    return plan


def _song_map(plan: dict) -> str:
    rows = []
    for c in clip_chapters(plan["scenes"]):
        part = plan["scenes"][c["first"]: c["last"] + 1]
        sung = [x["text"] for s in part for x in s.get("sung") or []]
        sung = list(dict.fromkeys(sung))
        rows.append(f"{_mmss(c['start'])}-{_mmss(c['end'])} {'chorus' if part[0].get('chorus') else c['part']}, "
                    f"{'loud' if c['loud'] else 'quiet'}: " + (" / ".join(sung)[:300] if sung else "no singing"))
    return "\n".join(rows)


TREATMENT_RULES = """First write the TREATMENT of the music video: format_en - one or two sentences: the format (performance, story, metaphor or a mix of performance and story), the palette and light, and one visual motif that grows through the video (a spark in the verse becomes a fire in the chorus); then one chapter per part of the song, in order: en - 1-2 English sentences, what happens in this part, concrete and visual, the strongest images on the chorus and the loud parts; ru - the same in Russian; place_en - where (one sentence: place, light, time of day). Keep to 2-3 places in the whole video and return to them."""


def _treatment_schema(mode: str, chapters: int, cast_count: Optional[tuple[int, int]], plan: Optional[dict] = None) -> dict:
    s = _outline_schema(mode, chapters, cast_count, plan)
    s["properties"]["format_en"] = {"type": "string"}
    s["required"] = list(s["properties"])
    return s


TRANSLATE_ASK = ("The user rewrote the Russian text (ru) of these scenes. Write the English fields so they show exactly "
                 "what the Russian says, by the rules; keep ru exactly as the user wrote it.")
IDEA_AS_IS = ("The story is the user's idea, as it is: keep its events, people and places and their order, and spread them "
              "over the parts of the song; invent no other story.")


async def write_clip(plan: dict, photo: Optional[Path] = None, folder: Optional[Path] = None) -> dict:
    """Fill a clip's plan (new_clip_plan): the hero from the photo, then the treatment - the look, the people, one
    chapter per part of the song - then the scenes a few parts at a time, each with its shot kind, then the fixing
    round. A "sing" scene gets the words sung during it as its line (clip_shot). One model load for all of it.
    The user's control («Что пишет сценарист», the clip's skeleton): a scene with the user's own words (source "user")
    keeps them - only its English follows them, as «translate» does; a scene already written stays; only the rest are
    written. A look the user wrote (character 1 with words and no English yet, `from_user`) goes into English and is
    kept like a photo's; `clip.story` "idea" tells the writer to keep the user's idea as it is. The treatment is written
    once: a second run («Написать остальные») keeps it, the cast and the style."""
    client.use_lang(i18n.plan_lang_name(plan))   # the video's language (i18n.plan_lang)
    t0 = time.time()
    mode = plan["mode"]
    chapters = clip_chapters(plan["scenes"])
    scenes = plan["scenes"]
    mine = {i for i, s in enumerate(scenes) if s.get("source") == "user" and (s.get("ru") or "").strip()}
    typed = {i: scenes[i]["ru"] for i in mine if not prompts.is_written(scenes[i]) or scenes[i].get("ru_dirty")}
    todo = [i for i, s in enumerate(scenes) if i not in mine and not prompts.is_written(s)]
    first = not plan.get("outline")
    async with client.session(plan.get("model")) as llm:
        await looks.decide(llm, plan)   # «Решит сценарист»: a delivery and a look picked first
        if folder:
            await describe_starts(llm, plan, folder)
        if photo and mode != "none" and not plan.get("cast"):
            h = await describe.describe_with(llm, photo)
            plan["cast"] = [{**{k: h.get(k, "") for k in ("gender", "age", "en", "outfit_en", "ru", "outfit_ru")}, "from_photo": True}]
        own = (plan.get("cast") or [None])[0] if mode != "none" else None
        if own and own.get("from_user") and own.get("ru_dirty"):   # «Опишу сам»: the user's look into English
            await rewrite_looks(plan, [0])
        await _given_looks(llm, plan, folder)   # a library actor: only a missing look is written
        hero = (plan.get("cast") or [None])[0] if mode != "none" else None
        fixed = fixed_cast(plan)
        if first:
            cast_count = None
            if mode == "one" and not hero:
                cast_count = CAST_COUNT["one"]
            elif mode == "several" and not (fixed and len(fixed) > 1):
                cast_count = (1, 2) if hero else CAST_COUNT["several"]
            user = (_brief(plan) + "\n" + _mode_rules(plan) + "\n" + _clip_rules(plan) + "\n\n" + _in_lang(TREATMENT_RULES)
                    + (f"\n{IDEA_AS_IS}" if plan["clip"].get("story") == "idea" else "")
                    + f"\n\nThe parts ({len(chapters)} chapters, in order):\n"
                    + "\n".join(f"chapter {k + 1}: {_mmss(c['start'])}-{_mmss(c['end'])}, scenes {c['first'] + 1}-{c['last'] + 1}"
                                for k, c in enumerate(chapters)))
            if mode == "one" or mode == "several":
                user += "\nCharacter 1 is the singer of the song."
                if _rules_people(plan) and not hero and plan.get("idea"):   # the idea's words next to the cast it decides
                    user += f" Their age and look follow what the idea says about them: «{_idea_only(plan['idea'])}»."
            if fixed and (mode == "one" or len(fixed) > 1):
                user += fixed_text(fixed)
            elif hero:
                user += (f"\n\nCharacter 1 is fixed, do not change it:\n{hero['en']} Outfit: {hero.get('outfit_en', '')}")
                if (hero.get("name") or "").strip():   # a library actor in a clip with others the writer adds
                    user += f"\nThe idea calls character 1 «{hero['name'].strip()}»: in the English fields never by name."
            given = given_count(plan, fixed if fixed and (mode == "one" or len(fixed) > 1) else None, hero)
            if given:
                user += OUTFIT_RULE
            if mine:   # the user's own scenes: the story goes through them
                user += ("\n\nThe user wrote these scenes themselves; the treatment must lead to them:\n"
                         + "\n".join(f"scene {i + 1}: {scenes[i]['ru']}" for i in sorted(mine)))
            d = await llm.chat_json(_system(plan), user, with_outfits(_treatment_schema(mode, len(chapters), cast_count, plan), given),
                                    temperature=0.8, seed=plan["seed"], max_tokens=160 * len(chapters) + 1800 + 150 * given)
            for k in ("title_ru", "style_en", "audio_en"):
                plan[k] = str(d.get(k, "")).strip()
            plan["clip"]["treatment_en"] = str(d.get("format_en", "")).strip()
            if mode == "none":
                plan["world"] = d.get("world") or plan["world"]
            elif cast_count:
                plan["cast"] = ([hero] if hero else []) + list(d.get("cast") or [])
            take_outfits(plan, d.get("outfits") or [], given)   # rules_v 7: the idea's clothes for this video
            prompts.fix_cast(plan)
            _full_looks(plan)
            looks.apply(plan)   # «Вид»: style_en from the look, the heroes by its rules
            items.dress(plan)   # the video's clothes items (plan["items"]) on the first hero
            got = d.get("chapters") or []
            plan["outline"] = [{"chain": k, "first": c["first"], "last": c["last"],
                                **{f: str((got[k] if k < len(got) else {}).get(f, "")).strip() for f in ("en", "ru", "place_en")}}
                               for k, c in enumerate(chapters)]
            if plan["clip"]["treatment_en"]:
                plan["outline"][0]["en"] = (plan["clip"]["treatment_en"] + " " + plan["outline"][0]["en"]).strip()
        batch: list[int] = []
        for k, c in enumerate(chapters):
            batch += list(range(c["first"], c["last"] + 1))
            if len(batch) >= BATCH or k == len(chapters) - 1:
                write = [i for i in batch if i in todo]
                if write:
                    await _rewrite(llm, plan, write, {}, "Write these scenes of the music video, following their chapters of the "
                                   "treatment; choose each one's shot by its part and its voice.", plan["seed"] + 10 + batch[0])
                own_words = [i for i in batch if i in typed]
                if own_words:
                    await _rewrite(llm, plan, own_words, {}, _in_lang(TRANSLATE_ASK), plan["seed"] + 20 + batch[0], ru_only=True)
                for i in write + own_words:   # a scene without a place takes its chapter's
                    sc = plan["scenes"][i]
                    if not sc.get("place_en") and sc.get("chapter") is not None and sc["chapter"] < len(plan["outline"]):
                        sc["place_en"] = plan["outline"][sc["chapter"]].get("place_en", "")
                    if "shot" not in sc:
                        clip_shot(plan, sc, None)
                batch = []
        for i, ru in typed.items():   # the user's words win over the writer's; the scene stays theirs, pinned
            scenes[i].update(ru=ru, ru_dirty=False, source="user", locked=True)
        from ..planner.clip import hand_held, vary_cameras
        # a written or the user's scene keeps its camera (and its shot)
        vary_cameras([scenes[i] for i in todo], prompts.formula(plan) >= 3 and _hand_ok(plan),
                     looks.delivery_of(plan)["cameras"] if looks.active(plan) else None)   # «Подача»'s cameras
        await _fix_round(llm, plan, plan["seed"], only=None if first and not mine else set(todo) | set(typed))
        for i, ru in typed.items():   # the fixing round may have rewritten it
            scenes[i]["ru"] = ru
        if prompts.formula(plan) >= 3 and _hand_ok(plan):   # ...and the camera of a singing scene it sent back
            hand_held([scenes[i] for i in todo])
            check(plan)
        items.carry(plan)   # a prop not put down elsewhere: in the first hero's hands (items.unplaced)
        plan["writer"] = {"model": llm.model.name, "seconds": round(time.time() - t0, 1), "calls": llm.calls,
                          "cached": llm.cached, "clip": True}
    return plan


LOOKS_SYSTEM = """You write the English look of the people of a video for the video model MiniMax H3, from the user's Russian.
The text is pasted word for word into every scene, so it fixes how each person looks.
en: body and face only, 30-60 words: build, skin, face, eyes, hair (colour, length, style), notable features (freckles,
glasses, earrings, makeup). outfit_en: clothes, shoes and accessories, 10-30 words, colours and materials. Concrete visual
words, no feelings, no names. Keep everything the user wrote; add only plausible visual detail the Russian leaves open.
""" + LOOK_RULE

LOOKS_SYSTEM_GENERIC = LOOKS_SYSTEM.replace("for the video model MiniMax H3, from", "for an AI video model, from")
assert LOOKS_SYSTEM_GENERIC != LOOKS_SYSTEM


def _who_line(c: dict, k: int) -> str:
    if c.get("kind") in ("animal", "robot", "creature"):   # rules_v 4
        return f"{c['kind'].capitalize()} {k + 1}.\n"
    if c.get("kind") and not c.get("age"):   # rules_v 4: a person the user described, age not said
        return f"Person {k + 1}: {c.get('gender', '')}.\n"
    return f"Person {k + 1}: {c.get('gender', '')}, {c.get('age', '')} years old.\n"


def looks_system(plan: Optional[dict]) -> str:
    """The system text the user's own words about the people are put into English with: rules_v 2 without LOOK_RULE's
    «feminine, attractive»."""
    s = LOOKS_SYSTEM_GENERIC if generic(plan) else LOOKS_SYSTEM
    s = s.replace(LOOK_RULE, LOOK_RULE_V2) if plan and int(plan.get("rules_v") or 0) >= 2 else s
    if plan and int(plan.get("rules_v") or 0) >= 4:   # an entry may be an animal: its look is the species, fur and marks
        s += (" An entry that is an animal, a robot or a creature is not a person: its en is the species / breed or the kind of "
              "machine or being, size or shape, fur / feathers / scales or materials, colours, eyes or lights and marks (no "
              "human words); its outfit_en stays empty unless the user dressed it. Open en with its body shape and how it moves (wheels, "
              'legs, wings), and say what it does not have when it matters ("no legs, no arms").')
    return s

# a small model at times starts its answer with the rule it was given: «body and face only, 30-60 words: Athletic build...»
# (a 24B model) - and fix_cast then wrote «a 28-year-old woman with body and face only, 30-60 words: ...»
_ECHO = re.compile(r"^\s*(?:(?:outfit_)?en\s*:\s*)?[^:.]{0,70}\b\d+\s*-\s*\d+\s+words\s*:\s*", re.I)

WORLD_SYSTEM = """You write the English "world" of a video without people for the video model MiniMax H3, from the user's
Russian: the place and its look (setting, materials, palette, light), 25-60 words, concrete visual words. It is pasted
word for word into every scene. No people."""

WORLD_SYSTEM_GENERIC = WORLD_SYSTEM.replace("for the video model MiniMax H3, from the user's", "for an AI video model, from the user's")
assert WORLD_SYSTEM_GENERIC != WORLD_SYSTEM


_YOUNG_PAIR = re.compile(r"\b(?:teen(?:age[rd]?)?|pre-?teen|little|small|young|juvenile|adolescent)\s+(boy|girl)s?\b", re.I)
_YEAR_OLD = re.compile(r"\b(\d{1,3})\s*-?\s*years?\s*-?\s*old\b", re.I)
_OPEN_ARTICLE = re.compile(r"^\s*(?:an?|the)\s+(?:young\s+|adult\s+)?(man|woman|male|female|person|guy|lady)\b", re.I)


def adult_look(en: str, gender: str = "", age: Optional[int] = None) -> str:
    """The studio's rule for a person's English look: an adult of 21 or older. Children's words become a young man / young
    woman, and the look opens with «a <age>-year-old ...» (the autopilot's cast does the same: prompts.MIN_AGE)."""
    en = (en or "").strip()
    if not en:
        return en
    n = max(prompts.MIN_AGE, int(age or prompts.MIN_AGE))
    en = _YOUNG_PAIR.sub(lambda m: "young man" if m.group(1).lower() == "boy" else "young woman", en)
    en = re.sub(r"\b(?:boys?|lads?)\b", "young man", en, flags=re.I)
    en = re.sub(r"\bgirls?\b", "young woman", en, flags=re.I)
    en = re.sub(r"\b(?:children|child|kids?|toddlers?|teen(?:age[rd]?)?s?|pre-?teens?|adolescents?|juveniles?|youngsters?)\b", "young adult", en, flags=re.I)
    en = re.sub(r"\byoung young\b", "young", en, flags=re.I)
    bad = [int(m.group(1)) for m in _YEAR_OLD.finditer(en) if int(m.group(1)) < prompts.MIN_AGE]
    if bad or _YEAR_OLD.search(en):
        # an age is said: raise one under 21; say nothing more
        return _YEAR_OLD.sub(lambda m: f"{max(prompts.MIN_AGE, int(m.group(1)))}-year-old", en)
    g = (gender or "").lower()
    kind = "man" if g.startswith(("m", "м")) else "woman" if g.startswith(("f", "w", "ж")) else ""
    m = _OPEN_ARTICLE.match(en)
    if m:
        who = m.group(1).lower()
        who = {"male": "man", "guy": "man", "female": "woman", "lady": "woman"}.get(who, who)
        return f"A {n}-year-old {who}" + en[m.end():]
    if not kind:
        kind = "man" if re.search(r"\b(?:he|his|man|male|beard)\b", en, re.I) else "woman" if re.search(r"\b(?:she|her|woman|female)\b", en, re.I) else "person"
    return f"A {n}-year-old {kind}. {en}"


async def translate_look(ru: str, gender: str = "", age: Optional[int] = None, model_id: Optional[str] = None, kind: str = "person") -> dict:
    """A graph's Hero written in Russian («Перевести на английский»): its English look and outfit, by the rules a
    storyboard's cast is written with (LOOKS_SYSTEM). Only by the button."""
    client.use_lang(i18n.text_name())   # the texts' language (i18n)
    schema = {"type": "object", "properties": {"en": {"type": "string"}, "outfit_en": {"type": "string"}},
              "required": ["en", "outfit_en"], "additionalProperties": False}
    who = ", ".join(x for x in (gender, f"{max(prompts.MIN_AGE, int(age))} years old" if age else "") if x) or "an adult"
    system, head = LOOKS_SYSTEM_GENERIC, f"Person 1: {who}."
    if kind not in ("animal", "robot", "creature"):
        # the studio's rule: everyone is an adult of 21 or older, whatever the words say («мальчик» -> a young man)
        system += (" Everyone is an adult of 21 or older: the en opens with «a <age>-year-old man / woman» (age 21 or more); "
                   "never boy, girl, child, kid or teen - say young man / young woman instead.")
        head = f"Person 1: {who if age else (gender + ', ' if gender else '') + '21 years old'}."
    if kind in ("animal", "robot", "creature"):   # a graph hero that is not a person (rules_v 4's wording)
        system = looks_system({"rules_v": RULES_V, "generic": True})
        head = f"{kind.capitalize()} 1."
    async with client.session(model_id) as llm:
        d = await llm.chat_json(system, f"{head}\n  look and outfit ({client.lang()}): {ru.strip()}\n\nAnswer with people in the same order.",
                                {"type": "object", "properties": {"people": {"type": "array", "items": schema, "minItems": 1, "maxItems": 1}},
                                 "required": ["people"], "additionalProperties": False}, temperature=0.3, seed=1, max_tokens=800, step="cast")
        got = (d.get("people") or [{}])[0]
        # a small model writes the outfit into the look too ("... glasses. outfit_en: Dark blue ..."): the look stops there
        en = re.split(r"\s*\boutfit(?:_en)?\s*:", str(got.get("en", "")), maxsplit=1, flags=re.I)[0].strip()
        if kind not in ("animal", "robot", "creature"):
            en = adult_look(en, gender, age)
        return {"en": en, "outfit_en": str(got.get("outfit_en", "")).strip(), "model": llm.model.name}


async def rewrite_looks(plan: dict, indices: Optional[list[int]] = None, seed: Optional[int] = None) -> dict:
    """The user edited the Russian look of some characters (or the world): the English follows it. The Russian stays as
    typed, the age and gender as set; a character from a photo is translated too when the user changed it."""
    client.use_lang(i18n.plan_lang_name(plan))   # the video's language (i18n.plan_lang)
    seed = seed if seed is not None else int(time.time()) % 100000
    t0 = time.time()
    async with client.session(plan.get("model")) as llm:
        if plan["mode"] == "none":
            w = plan.get("world") or {}
            schema = {"type": "object", "properties": {"en": {"type": "string"}}, "required": ["en"], "additionalProperties": False}
            d = await llm.chat_json(WORLD_SYSTEM_GENERIC if generic(plan) else WORLD_SYSTEM, f"Idea: {plan.get('idea', '')}\nThe world ({client.lang()}): {w.get('ru', '')}", schema,
                                    temperature=0.4, seed=seed, max_tokens=600, step="cast")
            plan["world"] = {**w, "en": str(d.get("en", "")).strip() or w.get("en", ""), "ru_dirty": False}
        else:
            cast = plan.get("cast") or []
            want = [i for i in (indices if indices is not None else range(len(cast))) if 0 <= i < len(cast)]
            item = {"type": "object", "properties": {"en": {"type": "string"}, "outfit_en": {"type": "string"}},
                    "required": ["en", "outfit_en"], "additionalProperties": False}
            schema = {"type": "object", "properties": {"people": {"type": "array", "items": item, "minItems": len(want), "maxItems": len(want)}},
                      "required": ["people"], "additionalProperties": False}
            user = (f"Idea ({client.lang()}): {plan.get('idea', '')}\nStyle: {plan.get('style_en', '')}\n\n"
                    + "\n".join(_who_line(cast[i], k) +
                                f"  look ({client.lang()}): {cast[i].get('ru', '')}\n  outfit ({client.lang()}): {cast[i].get('outfit_ru', '')}"
                                for k, i in enumerate(want))
                    + "\n\nAnswer with people in the same order.")
            d = await llm.chat_json(looks_system(plan), user, schema, temperature=0.4, seed=seed, max_tokens=500 * len(want) + 200, step="cast")
            for i, got in zip(want, d.get("people", [])):
                cast[i].update(en=_ECHO.sub("", str(got.get("en", ""))).strip() or cast[i].get("en", ""),
                               outfit_en=_ECHO.sub("", str(got.get("outfit_en", ""))).strip(), ru_dirty=False)
            prompts.fix_cast(plan)
            _full_looks(plan)
            looks.apply(plan)   # «Вид»: style_en from the look, the heroes by its rules
            items.dress(plan)   # the video's clothes items (plan["items"]) on the first hero
        check(plan)
        for s in plan["scenes"]:
            s["status"] = "check" if s["problems"] else "ok"
        plan["writer"] = {"model": llm.model.name, "seconds": round(time.time() - t0, 1), "calls": llm.calls, "cached": llm.cached}
    return plan


async def rewrite_scenes(plan: dict, indices: list[int], how: str = "variant", seed: Optional[int] = None,
                         note: str = "", folder: Optional[Path] = None) -> dict:
    """The scene buttons. how: "improve" (keep the meaning, make it better), "variant" (a different version: a new answer
    seed), "unlocked" (every scene that is not locked, the locked ones as fixed context), "fill" (empty scenes the user
    added), "translate" (the user rewrote the Russian text: the English follows it, the Russian stays as typed), "frame"
    (the scene got a start photo: read it, then write the scene so it starts from that picture)."""
    client.use_lang(i18n.plan_lang_name(plan))   # the video's language (i18n.plan_lang)
    if how == "unlocked":
        indices = [s["index"] for s in plan["scenes"] if not s.get("locked")]
    indices = [i for i in indices if 0 <= i < len(plan["scenes"])]
    if not indices:
        return plan
    seed = seed if seed is not None else int(time.time()) % 100000
    ask = {"improve": "Improve these scenes: more concrete and visual, motion the video model can show well; keep what each is about.",
           "variant": "Write a different version of these scenes: another action and angle that still fits the video.",
           "unlocked": "Write these scenes anew; they must fit with the scenes that stay.",
           "fill": "Write these new scenes so they fit between the scenes that stay.",
           "translate": _in_lang(TRANSLATE_ASK),
           "frame": ("These scenes start from the user's photo (see STARTS FROM THE USER'S PHOTO above): write them so second 0 "
                     "is exactly that picture and the action grows out of it, while the scene still fits the video.")}[how]
    if note:
        ask += f"\nThe user's wish ({client.lang()}): {note}"
    typed = {i: plan["scenes"][i].get("ru", "") for i in indices} if how == "translate" else {}
    t0 = time.time()
    async with client.session(plan.get("model")) as llm:
        if folder:
            await describe_starts(llm, plan, folder, set(indices), again=how == "frame")
        await _rewrite(llm, plan, indices, {i: plan["scenes"][i].get("problems") or [] for i in indices}, ask, seed,
                       different=how in ("variant", "unlocked"), ru_only=how == "translate")
        for i, ru in typed.items():   # the user's words: the scene stays theirs, pinned
            plan["scenes"][i].update(ru=ru, ru_dirty=False, source="user", locked=True)
        await _fix_round(llm, plan, seed, only=set(indices))
        for i, ru in typed.items():   # the fixing round may have rewritten it: the user's words win
            plan["scenes"][i]["ru"] = ru
        plan["writer"] = {"model": llm.model.name, "seconds": round(time.time() - t0, 1), "calls": llm.calls, "cached": llm.cached}
    return plan


# ---------- «Обновить сюжет от этой сцены» ----------
# The user changed one scene; the rest of the story may no longer agree with it (who is where, what was found, how a
# chain ends). The writer names the scenes that must change and why, then only those are rewritten - not the whole
# storyboard as «Пересоздать незакреплённые» does (on 120 scenes that throws every shot away). A locked scene and
# one with the user's own prompt are never touched. What they were is kept (plan["propagated"]["before"]): one
# «Вернуть как было» puts every one of them back.
PROPAGATE_MAX = 6
PROPAGATE_TOKENS = 2400
PROPAGATE_KEYS = ("ru", "beats_en", "place_en", "to_en", "who", "framing", "camera", "sound_en", "source")


def _story_lines(plan: dict) -> str:
    """Every scene in a line - what happens (its text in the video's language, else its actions): a long video too,
    the writer must see the whole story to know what no longer fits."""
    return "\n".join(f"scene {s['index'] + 1} ({s['kind']}{', locked' if s.get('locked') else ''}): "
                     + (s.get("ru") or " ".join(s.get("beats_en") or []))[:240] for s in plan["scenes"])


def _propagate_ask(plan: dict, index: int) -> tuple[str, dict]:
    """The question of propagate(): the user's text and the answer's schema."""
    src = plan["scenes"][index]
    # strings "N: reason": a number and its reason can't come apart (the plainest shape for a small model)
    schema = {"type": "object", "properties": {"other_scenes": {"type": "array", "maxItems": PROPAGATE_MAX,
                                                                "items": {"type": "string", "maxLength": 320}}},
              "required": ["other_scenes"], "additionalProperties": False}
    changed = json.dumps({k: src.get(k) for k in ("ru", "beats_en", "place_en", "to_en", "who") if src.get(k)}, ensure_ascii=False)
    user = (_brief(plan) + "\n" + _locks_text(plan) + "\n\nThe whole story, scene by scene:\n" + _story_lines(plan)
            + f"\n\nThe user has just changed scene {index + 1}. It is now:\n{changed}\n\n"
            "Which OTHER scenes no longer agree with it - the people, the place, an object, what happened before or after, "
            "how a chain of scenes continues? Name only scenes that really contradict it now, at most "
            f"{PROPAGATE_MAX}; none is a fine answer. Never name a locked scene or scene {index + 1} itself. "
            f"Each item is one line: the scene's number, a colon, the reason in one English sentence "
            f"(e.g. \"9: they embrace, but in scene {index + 1} she has left\").")
    return user, schema


async def propagate(plan: dict, index: int, seed: Optional[int] = None) -> dict:
    """Scene `index` as the user left it: the scenes it makes wrong rewritten to agree with it. -> the plan, with
    plan["propagated"] = {from: scene id, n: its number, scenes: [{index, id, reason}], before: {id: fields}}."""
    client.use_lang(i18n.plan_lang_name(plan))
    if not 0 <= index < len(plan["scenes"]):
        return plan
    src = plan["scenes"][index]
    seed = seed if seed is not None else int(time.time()) % 100000
    free = [s["index"] for s in plan["scenes"] if s["index"] != index and not s.get("locked") and not prompts.is_raw(s)]
    plan["propagated"] = {"from": src.get("id"), "n": index + 1, "scenes": [], "before": {}}
    if not free:
        return plan
    user, schema = _propagate_ask(plan, index)
    t0 = time.time()
    async with client.session(plan.get("model")) as llm:
        # gemma-4 thinks this question over though thinking is off (reasoning_content, ~800 tokens) before it answers:
        # 900 tokens cut 4 answers of 6 (2026-10-28) - the budget holds the thinking and the answer
        d = await llm.chat_json(_system(plan), user, schema, temperature=0.3, seed=seed, max_tokens=PROPAGATE_TOKENS)
        why: dict[int, str] = {}
        for x in d.get("other_scenes") or []:
            m = re.match(r"\s*(?:scene\s*)?(\d+)\s*[:.\-–—)]\s*(.+)", str(x), re.I)
            i = int(m.group(1)) - 1 if m else -1
            if i in free and i not in why and m.group(2).strip():
                why[i] = m.group(2).strip()
        if why:
            plan["propagated"]["before"] = {plan["scenes"][i]["id"]: {k: plan["scenes"][i].get(k) for k in PROPAGATE_KEYS if k in plan["scenes"][i]}
                                            for i in why}
            # the old text as what not to repeat: shown as "now", gemma handed the same embrace back (2026-10-28, the
            # second try) - these scenes must change
            await _rewrite(llm, plan, sorted(why), {i: [f"it must agree with scene {index + 1} as the user changed it: {r}"] for i, r in why.items()},
                           f"The user changed scene {index + 1} (shown above among the scenes that stay). Rewrite these scenes so the "
                           "story agrees with it: what the reason says can no longer happen must not happen; keep the people, "
                           "the place and the mood.", seed + 1, different=True)
            await _fix_round(llm, plan, seed + 2, only=set(why))
        plan["propagated"]["scenes"] = [{"index": i, "id": plan["scenes"][i]["id"], "reason": r} for i, r in sorted(why.items())]
        plan["writer"] = {"model": llm.model.name, "seconds": round(time.time() - t0, 1), "calls": llm.calls, "cached": llm.cached}
    return plan


def unpropagate(plan: dict) -> bool:
    """«Вернуть как было»: the scenes the last propagation rewrote get their fields back. -> whether anything was."""
    p = plan.get("propagated") or {}
    before = p.get("before") or {}
    if not before:
        return False
    for s in plan["scenes"]:
        if s.get("id") in before:
            for k in PROPAGATE_KEYS:
                s.pop(k, None)
            s.update(before[s["id"]])
    plan.pop("propagated", None)
    return True


# ---------- spoken lines («Придумать реплики», only by the button) ----------
LINES_SYSTEM = """You write what the people in one scene of a short video say aloud. The video model MiniMax H3 speaks the lines itself, in Russian, with lip movement, so every line is natural spoken Russian.

Rules:
- A scene is 5 seconds: all lines of the scene together have at most 10 words; one line has at most 8.
- Only the people listed for the scene speak, each at most once; usually one or two of them.
- The line grows out of what happens in the scene and in the story around it; no stage directions, no names of the characters inside the line, no quotes.
- how: the manner of speaking, one of the given words; "plain" when nothing special.
- Silence is fine: return an empty list when words do not suit the scene (a fight, a long look, nobody near)."""


# a range for who and "plain" for the plain manner: an integer enum and an empty string in an enum made llama.cpp's
# grammar loop on whitespace until the token limit (2026-10-22)
HOW_LLM = ["plain" if k == "" else k for k in prompts.HOW]


def _lines_schema(people: list[int]) -> dict:
    return {"type": "object", "properties": {"lines": {"type": "array", "maxItems": 2, "items": {
        "type": "object", "properties": {"who": {"type": "integer", "minimum": min(people), "maximum": max(people)},
                                         "text": {"type": "string", "maxLength": 120}, "how": {"type": "string", "enum": HOW_LLM}},
        "required": ["who", "text", "how"]}}}, "required": ["lines"]}


LINES_SYSTEM_GENERIC = LINES_SYSTEM.replace("The video model MiniMax H3 speaks", "The video model speaks")
assert LINES_SYSTEM_GENERIC != LINES_SYSTEM


def _lines_system(seconds: int, plan: Optional[dict] = None, old: bool = False) -> str:
    """The rules for a scene of this length: 2 words a second (5 s: 10, as for the storyboard). A plan from before
    SYSTEM_GENERIC keeps the text naming H3 (its answers in the LLM cache); a prompt without a plan takes the generic one."""
    base = LINES_SYSTEM if old and not generic(plan) else LINES_SYSTEM_GENERIC
    if seconds == SCENE_SECONDS:
        return base
    words = 2 * seconds
    return base.replace("A scene is 5 seconds: all lines of the scene together have at most 10 words; one line has at most 8.",
                                f"A scene is {seconds} seconds: all lines of the scene together have at most {words} words; "
                                f"one line has at most {max(4, words - 2)}.")


async def lines_for_prompt(llm, text: str, speakers: list[str], seconds: int, seed: int) -> list[dict]:
    """«Придумать реплики» for the graph's «Промт»: the writer reads the prompt itself (there is no story around it)
    and gives the people it names a line or two. -> [{who: the speaker as named, text, how}] (may be empty)."""
    people = list(range(1, len(speakers) + 1))
    who = "\n".join(f"{i}: {s}" for i, s in enumerate(speakers, 1))
    user = (f"THIS SCENE, as the prompt for the video model (English):\n{text}\n\n"
            f"People in it (number: how the prompt names them):\n{who}\n\nManner words for how: {', '.join(HOW_LLM)}.")
    d = await llm.chat_json(_lines_system(seconds), user, _lines_schema(people), temperature=0.8, seed=seed, max_tokens=700, step="lines")
    return [{"who": speakers[int(x["who"]) - 1], "text": str(x.get("text", "")).strip().strip('"«»“” '),
             "how": x.get("how") if x.get("how") in prompts.HOW else ""}
            for x in (d.get("lines") or [])[:2] if int(x.get("who", 0)) in people and str(x.get("text", "")).strip()]


async def write_lines(plan: dict, indices: list[int], seed: Optional[int] = None) -> dict:
    """«Придумать реплики»: for each scene, a line or two for the people in it (the writer sees the story, the scene,
    who is there and the lines just before). The lines replace the scene's; the user edits them after. A scene whose
    answer breaks (the model loops past its limit) keeps its lines and the others go on (`lines_failed` in the
    writer's note): one stuck scene of 18 lost every line before it (2026-10-23)."""
    client.use_lang(i18n.plan_lang_name(plan))   # the video's language (i18n.plan_lang)
    if plan.get("mode") == "none":
        return plan
    seed = seed if seed is not None else int(time.time()) % 100000
    cast = plan.get("cast") or []
    t0 = time.time()
    failed: list[int] = []
    async with client.session(plan.get("model")) as llm:
        for i in [i for i in indices if 0 <= i < len(plan["scenes"])]:
            s = plan["scenes"][i]
            people = [k + 1 for k, _ in prompts.scene_cast(plan, s)] if len(cast) > 1 else [1]
            who = "\n".join(f"{n}: {(cast[n - 1].get('ru') or cast[n - 1].get('en') or '')[:160]}" for n in people if n - 1 < len(cast))
            story = "\n".join(f"{x['index'] + 1}. {x.get('ru', '')}" for x in plan["scenes"][max(0, i - 3): i + 3])
            before = "\n".join(f"{ln['who']}: «{ln['text']}»" for x in plan["scenes"][max(0, i - 2): i] for ln in prompts.lines_of(plan, x))
            user = (f"Idea ({client.lang()}): {plan.get('idea', '')}\nTitle: {plan.get('title_ru', '')}\n\nThe story around this scene:\n{story}\n\n"
                    f"THIS SCENE ({i + 1}): {s.get('ru', '')}\nWhat is seen (English): {' '.join(s.get('beats_en') or [])}\n\n"
                    f"People in it (number: who):\n{who}\n" + (f"\nThe last lines before it:\n{before}\n" if before else "")
                    + f"\nManner words for how: {', '.join(HOW_LLM)}.")
            try:
                d = await llm.chat_json(_lines_system(max(2, round(grid_seconds(s))), plan, old=True), user, _lines_schema(people), temperature=0.8,
                                        seed=seed + i, max_tokens=700, step="lines")
            except client.LLMError:
                if len(indices) == 1:
                    raise
                failed.append(i + 1)
                continue
            s["lines"] = [{"who": int(x["who"]), "text": str(x.get("text", "")).strip().strip('"«»“” '), "how": x.get("how") if x.get("how") in prompts.HOW else ""}
                          for x in (d.get("lines") or [])[:2] if int(x.get("who", 0)) in people and str(x.get("text", "")).strip()]
        plan["writer"] = {"model": llm.model.name, "seconds": round(time.time() - t0, 1), "calls": llm.calls, "cached": llm.cached,
                          **({"lines_failed": failed} if failed else {})}
    return plan


# ---------- the beat clip's shot pool (the code side is planner/beat.py) ----------
POOL_GENRES = {"techno": "hard techno: concrete, lasers, strobes, machines", "dnb": "drum and bass: speed, city lights, motion blur",
               "hardstyle": "hardstyle: a huge festival stage, pyro, crowds", "pop": "pop: bright, clean, playful light"}
POOL_RULES = """You plan a POOL of {n} short standalone shots for a music video cut to the beat (every shot is a 3-second picture that comes alive, no timeline). Answer with place_en, light_en and shots.
place_en: ONE place for the whole video, one short phrase. light_en: the colours of its light, one short phrase, no place in it, naming the colours in plain words ("molten orange and white sparks", "icy blue and white"). If the message gives Colours, use exactly those; if not, CHOOSE the colours that fit the idea (fire is orange, ice is blue) - not neon pink or purple by default.
Each shot: title (1-3 English words with underscores, e.g. "laser_fan"), framing (macro, close, medium or wide), role, picture_en (the still, 20-45 words), motion_en (what moves, then the camera, 10-25 words).
Roles - at least {hero_min} "hero" (the hero in a shot), at least {atmos_min} "atmos" (the place, light, crowd, machines - NO hero), exactly one "close" (an extreme close-up of the hero's head: the mask), exactly one "impact" (the sharpest, strongest shot of the hero), exactly one "riser" (a point-of-view flight forward through a tunnel).
Rules:
- In every picture_en with the hero write the marker [HERO] once, where the hero is named, and describe nothing about the hero's look: the marker is replaced by the exact words. In shots without the hero never mention a person.
- close and macro shots show ONE thing filling the frame (the mask, a speaker cone, water drops, a rotary knob) and name NO place: no room, street, stage, tunnel or crowd.
- A person does ONE concrete, moderate movement - never "hard", "wild" or "frantic". The energy comes from light, smoke, sparks, water, fabric and the camera.
- Never any text, signs, letters, logos, numbers or screens with writing in a picture.
- Vary the framing; mix macros, wides and mediums. motion_en: movement first, then the camera ("Static camera", "Slow push-in", "Fast forward flight")."""


# the hero from the user's own words (the home's «Опиши героя»): added to the rules and the schema only when there are words
POOL_HERO_RULES = """
The user described the hero in their own words (any language). Also answer hero_en and head_en:
hero_en: the hero's LOOK in English, 15-35 words, only what can be seen: clothes, mask or helmet, colours, props. No place, no action, no body or beauty words, never "feminine", "beautiful" or "sexy". Follow the user's words, add nothing of your own.
head_en: the same hero as an extreme close-up of the head only, 8-20 words: the mask, helmet, hood or head, its colours and materials.{hidden}"""
POOL_HERO_HIDDEN = " The hero's face is HIDDEN: a mask, visor, hood or shadow covers it; never write eyes, lips, smile, nose or a face."
POOL_HERO_SHOWN = " The face may be seen; describe the hair and the clothes, not the beauty."


def pool_schema(n: int, hero: bool = False) -> dict:
    shot = {"type": "object", "properties": {
        "title": {"type": "string", "maxLength": 40}, "framing": {"type": "string", "enum": list(beat.FRAMINGS)},
        "role": {"type": "string", "enum": list(beat.ROLES)}, "picture_en": {"type": "string", "maxLength": 420},
        "motion_en": {"type": "string", "maxLength": 260}},
        "required": ["title", "framing", "role", "picture_en", "motion_en"], "additionalProperties": False}
    props = {"place_en": {"type": "string", "maxLength": 160}, "light_en": {"type": "string", "maxLength": 160},
             "shots": {"type": "array", "items": shot, "minItems": 6, "maxItems": n + 4}}
    if hero:
        props = {"hero_en": {"type": "string", "maxLength": 320}, "head_en": {"type": "string", "maxLength": 200}, **props}
    return {"type": "object", "properties": props, "required": [*props], "additionalProperties": False}


class Pool(list):
    """write_pool's answer: the shots (a list of {title, framing, role, picture_en, motion_en}) and what goes with them -
    `palette` {a, b, tint} (BGR), `place_en`, `light_en`, `style` / `mstyle` (the place's and the place-free style
    prompts, planner/beat.styles), `repaired` (the code had to fill or reassign roles), `model`, `seconds`."""
    palette: dict
    palette_auto: bool = False   # the palette was derived from light_en (the look was «auto»), not taken from a look
    place_en: str = ""
    light_en: str = ""
    style: str = ""
    mstyle: str = ""
    repaired: bool = False
    model: str = ""
    seconds: float = 0.0
    hero_en: str = ""      # the hero's line the pool was written with (set when the user described the hero: write_pool's hero_text)
    head_en: str = ""
    hero_fallback: bool = False   # the writer's hero line was empty or banned: the preset's / generic line stands


def pool_brief(idea: str, hero_line: str, palette: Optional[dict], chorus_words: str, genre: str, hero_text: str = "", base_line: str = "") -> str:
    """The user message of write_pool: short, so that a 24B local model answers a 16-shot pool in a minute or two."""
    chorus = " / ".join(dict.fromkeys(x.strip() for x in re.split(r"[\n/]+", chorus_words or "") if x.strip()))[:220]
    return "\n".join(x for x in (
        f"Idea: {idea.strip()}", f"Genre: {POOL_GENRES.get(genre, genre or POOL_GENRES['techno'])}",
        f"Colours: {beat.palette_words(palette)}" if palette else "",   # no palette (the look is «auto»): the writer picks light_en from the idea
        f"The hero, in the user's words (the marker [HERO] stands for them): {hero_text.strip()}" if hero_text.strip() else "",
        f"The hero's base look, keep its mask / helmet / hood exactly and add the user's details to it: {base_line}" if hero_text.strip() and base_line else "",
        "" if hero_text.strip() else f"The hero (the marker [HERO] stands for): {hero_line}",
        f"The chorus (for mood only, never write it): {chorus}" if chorus else "") if x)


def _pool_reply_ok(d) -> bool:
    return isinstance(d, dict) and isinstance(d.get("shots"), list) and sum(isinstance(x, dict) for x in d["shots"]) >= 4


async def write_pool(idea: str, hero_line: str, look_or_palette=None, chorus_words: str = "", genre: str = "techno", n: int = 16,
                     lang: Optional[str] = None, model_id: Optional[str] = None, seed: int = 1, head_line: str = "",
                     hero_text: str = "", hero_base: str = "", face_hidden: bool = True, hero_keep: tuple = ()) -> Pool:
    """The beat clip's pool (planner/beat.py is the code that makes it right): `n` shots {title, framing, role,
    picture_en, motion_en}. One compact call (a second one when the first answer is unusable); then beat.fix_pool fills the
    roles, puts the hero's words in, takes the place out of the close-ups. The palette comes from the look (looks.LOOKS
    tint) or is the one given. Only by the user's button (the writer's actions are explicit). `hero_line`: the faceless
    preset's line (hero.faceless_line), `head_line`: its close-up (hero.faceless_head).
    `hero_text`: the user's own words about the hero (any language) - the writer then also gives `hero_en` / `head_en` (the
    hero's look and its head close-up in English) and beat.fix_hero checks them in code (empty or banned: `hero_line` /
    `head_line` stand, which are the preset's or the generic figure's; face hidden: no face words). `hero_base`: the preset's
    line when the words are details of a preset (its mask stays; `hero_keep` are the words one of which must stay).
    The result's hero_en / head_en are the lines [HERO] and the close-ups carry."""
    client.use_lang(lang or i18n.text_name())   # the language of the titles (picture and motion stay English)
    auto = look_or_palette in (None, "", "auto")   # no look picked: no colours for the writer, the palette comes from its light_en
    palette = None if auto else beat.palette_of(look_or_palette)
    hero_text = (hero_text or "").strip()
    system = POOL_RULES.format(n=n, hero_min=beat.MIN_HERO, atmos_min=beat.MIN_ATMOS)
    if hero_text:
        system += POOL_HERO_RULES.format(hidden=POOL_HERO_HIDDEN if face_hidden else POOL_HERO_SHOWN)
    user = pool_brief(idea, hero_line, palette, chorus_words, genre, hero_text, hero_base)
    d: dict = {}
    t0 = time.time()
    async with client.session(model_id) as llm:
        for attempt in range(2):
            try:
                d = await llm.chat_json(system, user, pool_schema(n, bool(hero_text)), temperature=0.7 if attempt == 0 else 0.4, seed=seed + attempt,
                                        max_tokens=3600, step="script")
            except client.LLMError:
                if attempt:
                    raise
                d = {}
            if _pool_reply_ok(d):
                break
        name = llm.model.name
    raw = d.get("shots") if isinstance(d, dict) else []
    place, light = str((d or {}).get("place_en") or "").strip(), str((d or {}).get("light_en") or "").strip()
    if beat._PLACE.search(light):   # the light carries no place: it goes into the place-free style
        light = beat.strip_place(light)
    head_line = head_line or hero_line
    fixed = None
    if hero_text:   # the user's words -> the hero's look: checked in code, the fallback when the writer's line is no good
        fixed = beat.fix_hero((d or {}).get("hero_en"), (d or {}).get("head_en"), hero_line, head_line, face_hidden, tuple(hero_keep))
        hero_line, head_line = fixed["hero"], fixed["head"]
    shots = beat.fix_pool(raw or [], hero_line, head_line, place, light, n)
    pool = Pool(shots)
    pool.palette_auto = auto
    if auto:   # the colour words of the writer's light (night_neon when it names none)
        palette = beat.palette_from_light(light) or beat.palette_of("night_neon")
    pool.palette, pool.place_en, pool.light_en = palette, place, light
    pool.style, pool.mstyle = beat.styles(place, light)
    pool.repaired = [(s["role"], s["framing"]) for s in beat._normalise(raw or [], hero_line, head_line)] != [(s["role"], s["framing"]) for s in shots]
    pool.model = name
    if fixed:
        pool.hero_en, pool.head_en, pool.hero_fallback = hero_line, head_line, fixed["fallback_hero"]
    pool.seconds = round(time.time() - t0, 1)
    return pool


# ---------- the screenplay («Сценарий» node: «Написать сценарий», «Добавить в "Ранее"») ----------
SCREENPLAY_SYSTEM = """You write a short screenplay for an animated or live-action mini-series episode, in Russian. It is shot one line at a time: every line of dialogue and every action becomes its own shot of 3-10 seconds, and the video model speaks the line itself with lip movement.

Rules:
- The scenes: 1-4, each in one place (place: a short Russian phrase with the time of day, e.g. "Берег моря, закат"; place_en: the same place in English, visual, 6-20 words).
- items, in order: who = 0 for an action (one visible thing a person does, one short Russian sentence, no inner thoughts; en: the same action in English, present tense), who = k for a line of the k-th character of the list.
- Lines are short, natural spoken Russian: at most 10 words (about 4 seconds), most are 3-7 words. Two people may answer each other; never two people in one line. No names of the characters inside the line, no stage directions inside it.
- how: the manner of the line, one of the given words; "plain" when nothing special. Use it only where it matters.
- Only the listed characters speak. Keep their way of speaking the same in every scene and consistent with the series bible.
- The episode is about the number of items asked for; a story with a beginning, a turn and an end, not a list of events.
- When the series bible has "Ранее" (what happened before), continue from it; never retell it."""


def _screenplay_schema(n_cast: int) -> dict:
    item = {"type": "object", "properties": {
        "who": {"type": "integer", "minimum": 0, "maximum": max(1, n_cast)},
        "text": {"type": "string", "maxLength": 140},
        "how": {"type": "string", "enum": HOW_LLM},
        "en": {"type": "string", "maxLength": 200}}, "required": ["who", "text", "how", "en"]}
    scene = {"type": "object", "properties": {
        "place": {"type": "string", "maxLength": 80}, "place_en": {"type": "string", "maxLength": 200},
        "items": {"type": "array", "maxItems": 14, "items": item}}, "required": ["place", "place_en", "items"]}
    return {"type": "object", "properties": {"title": {"type": "string", "maxLength": 80},
                                             "scenes": {"type": "array", "minItems": 1, "maxItems": 4, "items": scene}},
            "required": ["title", "scenes"]}


MAX_LINE_WORDS = 12


async def screenplay_for(llm, idea: str, cast: list[dict], series: str, seconds: int, seed: int) -> dict:
    """«Написать сценарий»: the idea, the characters' looks (cast: [{name, gender, look}]) and the series bible -> the
    writer's JSON {title, scenes: [{place, place_en, items: [{who, text, how, en}]}]}; screenplay.render makes the
    text of it. Lines are cut to MAX_LINE_WORDS words."""
    client.use_lang(i18n.text_name())   # the texts' language (i18n)
    who = "\n".join(f"{i}: {c['name']} ({c.get('gender') or '?'}) - {(c.get('look') or '')[:200]}" for i, c in enumerate(cast, 1)) or "(none)"
    items = max(4, round(seconds / 4.5))
    user = (f"IDEA: {idea}\n\nCHARACTERS (number: name, gender, look):\n{who}\n\n"
            + (f"SERIES BIBLE:\n{series}\n\n" if series.strip() else "")
            + f"Write an episode of about {items} items ({seconds} seconds of film).\nManner words for how: {', '.join(HOW_LLM)}.")
    d = await llm.chat_json(SCREENPLAY_SYSTEM, user, _screenplay_schema(len(cast)), temperature=0.8, seed=seed,
                            max_tokens=min(3000 + 250 * max(0, items - 8), 9000), step="script")   # a thinking model reasons first
    for sc in d.get("scenes") or []:
        for it in sc.get("items") or []:
            words = str(it.get("text", "")).split()
            if int(it.get("who") or 0) and len(words) > MAX_LINE_WORDS:
                it["text"] = " ".join(words[:MAX_LINE_WORDS]).rstrip(",;:")
    return d


RECAP_SYSTEM = """You keep the series bible of a mini-series. Given the screenplay of the episode just written and the "Ранее" so far, write what the next episode's writer must remember about THIS episode: one or two short Russian sentences, past tense, plain facts (who did what, what changed between the characters). No title, no quotes, no list."""


async def recap_for(llm, screenplay: str, series: str, seed: int) -> str:
    """«Добавить в "Ранее"»: one or two sentences of this episode for the series bible."""
    client.use_lang(i18n.text_name())   # the texts' language (i18n)
    user = (f"SERIES BIBLE SO FAR:\n{series}\n\n" if series.strip() else "") + f"THE EPISODE'S SCREENPLAY:\n{screenplay}"
    d = await llm.chat_json(RECAP_SYSTEM, user, {"type": "object", "properties": {"recap": {"type": "string", "maxLength": 400}},
                                                 "required": ["recap"]}, temperature=0.5, seed=seed, max_tokens=1500, step="script")   # room for a thinking model
    return str(d.get("recap", "")).strip()


TRANSLATE_SP_SYSTEM = """You translate short pieces of a screenplay into English for a video model's prompt. Each item has a kind:
- place: a filming location with the time of day -> a visual English phrase, 6-20 words, no names of films or people;
- action: what the characters do -> one plain English sentence in the present tense, the characters named as they are in the text (they, he, she, the man, the woman) - nothing added;
- manner: how a line is spoken -> one or two English words;
- style: the look of the film -> a short English phrase of the visual style.
Keep the meaning, add nothing, no quotes. Answer with the translations in the same order, one for every item."""


async def translate_screenplay(llm, items: list[tuple[str, str]], seed: int = 1) -> dict[str, str]:
    """Places, actions, free remarks and the series' style of a screenplay written in Russian -> English for the H3
    prompt. `items`: [(kind, text)]; -> {text: English} (an item the model did not answer is left out)."""
    if not items:
        return {}
    user = "\n".join(f"{i}. [{k}] {t}" for i, (k, t) in enumerate(items, 1))
    d = await llm.chat_json(TRANSLATE_SP_SYSTEM, user,
                            {"type": "object", "properties": {"en": {"type": "array", "items": {"type": "string"}, "minItems": len(items), "maxItems": len(items)}},
                             "required": ["en"], "additionalProperties": False},
                            temperature=0.2, seed=seed, max_tokens=1500 + 120 * len(items), step="translate")
    en = [str(x).strip() for x in d.get("en") or []]
    return {t: e for (_, t), e in zip(items, en) if e and not re.search(r"[А-Яа-яЁё]", e)}
