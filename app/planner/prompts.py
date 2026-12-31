"""The final H3 prompt is put together by code, from what the writer filled in; and the scene validator.

The formula (what held up in the first long H3 test runs):
  style  ·  the lock (the hero's look word for word, or the world)  ·  the place: "Scene: …" on a new scene,
  "Scene continues …" on a continuation (a new place inside one gives a hard cut)  ·  camera  ·  timeline [0s-2s] …
  ·  Audio: …  ·  the tail (keep the face and outfit / No people; never text in the frame).
A continuation is shot from the previous scene's last frame, so it opens with "Continue seamlessly from <Picture 1>."

The formula has a version (`prompt_v` on the plan, formula()): every save composes every scene again and an H3 shot's
key is a hash of its prompt, so a plan keeps the formula it was written with - a change of it would reshoot every
scene of every video. Version 2 (new plans since 2026-10-30, the video-quality audit of that day):
  - a scene that names nobody (an insert: waves on the sand, the empty chair) gets no look and no face to keep - the
    look drew the heroine or a stranger into it; its tail says there are no people;
  - a new scene from a picture holds the picture instead of describing the style, the look and the place again - H3
    left the picture for the described place (as translate.H3_FRAME_RULE does for the graph);
  - a clip's scene that does not sing keeps the lips closed: H3 makes the picture and the sound in one latent, and the
    writer's "her voice singing" opened the mouth out of sync with the song.
Version 3 (new plans since 2026-10-30, the same audit, items 9 and «руки»): the formula of 2, and around it - a clip's
singing close and medium scenes get the handheld camera (clip.vary_cameras; LTX from a frame with a static camera
was an almost still picture), the writer is told one body movement in time, hands below the shoulders and empty
(waving arms and a pair of shoes in the hands smeared), and hand_problems sends such beats back.
Version 4 (new plans since 2026-12-10, the night tests of that day): the formula of 3, and
  - the things a person carries (a wand, a satchel: split_outfit) are said as that person's own, apart from the clothes,
    and with several people in a scene each keeps only their own (test 05: a wand in the other hero's hand);
  - a scene with people in the background (a crowded market, passers-by: crowd_line) says they are strangers with their
    own faces, not the hero (test 04: two passers-by with the hero's face).
"""
from __future__ import annotations

import re
from typing import Optional

from .. import looks
from ..i18n import LANGS, L, plan_lang_name, text_name
from .grid import SCENE_SECONDS

# The shot sizes, wide to tight (writer._hold_framing reads the order). The three first ones (wide, medium, close) are
# every plan's; the other four (2026-12-11, «шесть крупностей») the user's pick in the inspector and the writer's from
# rules_v 9 (writer.framings). A size's words for the old three stay word for word: they are in the shots' keys.
FRAMING = {"extreme_wide": "Extreme wide establishing shot", "wide": "Wide shot", "full": "Full shot, the whole figure head to toe",
           "medium": "Medium shot", "medium_close": "Medium close-up, from the chest up", "close": "Close-up",
           "detail": "Extreme close-up detail shot"}
# the three sizes the older code reads a framing as (shots_timeline's turn, checks' lines): each size's nearest
BASE_FRAMING = {"extreme_wide": "wide", "wide": "wide", "full": "wide", "medium": "medium", "medium_close": "close",
                "close": "close", "detail": "close"}


def base_framing(framing: Optional[str]) -> str:
    return BASE_FRAMING.get(framing or "", "medium")


# «Объектив» and «Диафрагма» of a scene (optional): words only when chosen - nothing
# by default, so no scene's prompt (and key) changes. No film stock, no «16mm» / «35mm film» (looks.ungrain: a start frame's
# grain freezes in the video) and no «anamorphic» (black bars inside LTX 2.5's frame). The depth words avoid the bare
# «shallow depth of field» (a writer's rule keeps blur words out of the beats): the subject sharp, the background soft.
LENSES = {
    "wide_24": "24mm wide-angle lens, the space opening wide around the subject",
    "lens_35": "35mm lens, a natural, slightly wide view",
    "lens_50": "50mm lens, a natural perspective like the eye's",
    "portrait_85": "85mm portrait lens, gentle compression, the face crisp",
    "tele_135": "135mm telephoto lens, the background pulled close behind the subject",
    "macro": "macro lens, a small detail large and razor-sharp, fine texture visible",
}
APERTURES = {
    "deep": "deep focus, everything sharp from the foreground to the far background",
    "normal": "the subject sharp, the background slightly soft but readable",
    "shallow": "the subject in crisp focus against a softly blurred background",
    "bokeh": "the subject in crisp focus, the background melting into soft round bokeh lights",
}
# «Эмоция сцены»: a short line of the face and the mood; none by default (a scene's key stays)
EMOTIONS = {
    "joy": "a warm genuine smile, bright eyes, a joyful expression",
    "anxiety": "an anxious expression, tense brows, a restless glance",
    "tenderness": "a tender expression, soft eyes, a faint gentle smile",
    "sadness": "a sad expression, lowered eyes, a quiet heaviness in the face",
    "resolve": "a determined expression, a steady gaze, the jaw set",
    "surprise": "a surprised expression, the eyes widening, the brows raised",
    "calm": "a calm, relaxed expression, easy steady breathing",
    "rage": "a furious expression, a hard glare, the jaw clenched",
}


def optics(plan: dict, scene: dict, frame: bool = False) -> str:
    """The scene's lens and depth words ("" when neither is chosen). A drawn or stylised look gets no depth words (bokeh is
    a photograph's). In a video prompt only for a scene that starts from its words (`frame` False): a scene from a picture
    or a continuation has its lens in the picture already - the words go into the frame's prompt (frames.py) instead."""
    if not frame and (is_raw(scene) or scene.get("kind") == "continue" or starts_from_photo(scene)):
        return ""
    lens = LENSES.get(scene.get("lens") or "")
    ap = APERTURES.get(scene.get("aperture") or "")
    if ap and (looks.stylised(plan) or looks.needs_frame(plan)):
        ap = None
    return ", ".join(x for x in (lens, ap) if x)


def camera_asked(scene: dict) -> bool:
    """The user asked this scene for a camera of its own: a lens picked («Объектив»), or the shot size picked by hand in
    the inspector (`framing_set`; the writer's own size is every scene's and does not count). Such a scene shot from its
    words alone came out in one framing (GPU test 2026-12-11): its first frame is drawn by these settings (frames.cam_due)."""
    return scene.get("lens") in LENSES or (bool(scene.get("framing_set")) and scene.get("framing") in FRAMING)


def cam_frame(scene: dict) -> bool:
    """A new scene that starts from a frame drawn by its camera settings (frames.draw_one marks it `frame.cam`)."""
    return starts_from_photo(scene) and str(scene.get("start_photo") or "").startswith("frame_") \
        and bool((scene.get("frame") or {}).get("cam"))


# The video holds the framing of a frame drawn by the camera settings: from a drawn close-up or detail, H3 and LTX 2.5
# drifted back to a medium shot within 1-2 s (GPU test 2026-12-11). Each model's own wording (model_prompts.py): H3's
# Camera line, LTX's flowing sentences, WAN's short tags. A pull-back asks for the move: no line. A push-in only tightens.
KEEP_FRAMING = {
    "h3": {"hold": "the shot size of <Picture 1> holds to the last frame, the camera does not zoom out or widen",
           "push": "the camera only moves closer, it never zooms out or widens",
           "detail": "the detail fills the frame to the last frame, no face or figure comes into view"},
    "ltx": {"hold": "The shot size stays exactly as in the picture until the end; the camera never zooms out or reveals more of the scene.",
            "push": "The camera only moves closer; it never zooms out or reveals more of the scene.",
            "detail": "The small detail keeps filling the whole frame; no face or body comes into view."},
    "wan": {"hold": "Fixed framing, the same shot size to the end, no zoom out.",
            "push": "No zoom out, the frame only tightens.",
            "detail": "The detail fills the frame throughout."},
}


def keep_framing(scene: dict, family: str) -> str:
    """The `family`'s (h3 / ltx / wan) words that keep a camera frame's shot size ("" for any other scene, or one whose
    camera pulls back)."""
    if not cam_frame(scene):
        return ""
    cam = scene.get("camera") if scene.get("camera") in HOLD_CAMERAS else "push_in"   # as hold_camera says it
    if cam == "pull_back":
        return ""
    w = KEEP_FRAMING[family]
    out = [w["push" if cam == "push_in" else "hold"]]
    if scene.get("framing") == "detail":
        out.append(w["detail"])
    return ("; " if family == "h3" else " ").join(out)


def emotion_text(plan: dict, scene: dict) -> str:
    """The scene's chosen emotion as words of the face ("" when none, or nobody is in the scene)."""
    em = EMOTIONS.get(scene.get("emotion") or "")
    if not em or plan.get("mode") == "none" or no_cast(plan, scene) or nobody(plan, scene):
        return ""
    return em
CAMERAS = {
    "static": "static camera",
    "push_in": "slow push-in",
    "pull_back": "slow pull-back",
    "track_side": "smooth tracking shot alongside",
    "track_front": "leading shot, the camera stays ahead as they walk toward it",   # no "backward": it made people walk backward
    "follow": "the camera follows from behind",
    "orbit": "slow orbit",
    "pan": "slow pan",
    "rise": "the camera slowly rises",
    # a singer from her frame: LTX 2.3 with a static camera or a slow push-in made an almost still picture (a test
    # clip's singing scenes moved 1.8-5.2 against H3's 3.6-11.9)
    "handheld": "handheld camera close to the face, a gentle natural sway",
}
HAND_FREE = "handheld camera, a gentle natural sway"   # the handheld words of a size that is not a face's


def camera_words(scene: dict) -> str:
    """The scene's camera in words. The handheld one stays «close to the face» for the sizes of a face (close, medium_close,
    medium and a scene without a size: the words as they were); a wide, full, extreme wide or detail shot keeps its own size
    and only sways."""
    cam = scene.get("camera")
    if cam == "handheld" and scene.get("framing") in ("extreme_wide", "wide", "full", "detail"):
        return HAND_FREE
    return CAMERAS.get(cam, CAMERAS["static"])


CYRILLIC_LANGS = ("Russian", "Ukrainian", "Belarusian", "Kazakh")   # the languages written in Cyrillic
TAIL_PEOPLE = "Keep {who} face, hair and outfit exactly the same. No text, subtitles, logos or watermarks."
TAIL_NONPERSON = "Keep its {keep} exactly the same. No text, subtitles, logos or watermarks."
TAIL_NONE = "No text, subtitles, logos, watermarks or people."
TAIL_EMPTY = "There are no people and no faces anywhere in this shot. No text, subtitles, logos or watermarks."
# the hero not in the scene, yet someone else is (no_cast: a memory's woman, a passer-by): nothing of the hero's to keep
TAIL_PLAIN = "No text, subtitles, logos or watermarks."
FRAME_HOLD = "Everything stays as in <Picture 1>: the same people, place, light, colours and framing."
FRAME_HOLD_EMPTY = "Everything stays as in <Picture 1>: the same place, light, colours and framing."
# from a picture the camera only eases in or across: a tracking or orbiting move makes H3 invent what the picture lacks
HOLD_CAMERAS = ("static", "push_in", "pull_back", "pan", "handheld")
MIN_AGE = 21
PROMPT_V = 4   # the formula of new plans (formula())


def _v5(plan: dict) -> bool:
    """rules_v 5 (writer.RULES_V): the cleaner grain stripping and the non-person cast check."""
    return int(plan.get("rules_v") or 0) >= 5


def _v6(plan: dict) -> bool:
    """rules_v 6 (writer.RULES_V): no film grain and no «shot on film» in the words an image or a video model reads."""
    return int((plan or {}).get("rules_v") or 0) >= 6


def _v8(plan: dict) -> bool:
    """rules_v 8 (writer.RULES_V): a clip's singer sings where the voice is strong, in varied framings (test 04)."""
    return int((plan or {}).get("rules_v") or 0) >= 8


def _v14(plan: dict) -> bool:
    """rules_v 14 (writer.RULES_V): the timeline keeps every action, a voiceless model keeps the actions of a scene with
    lines, only explicit signage becomes lights."""
    return int((plan or {}).get("rules_v") or 0) >= 14


def style_of(plan: dict) -> str:
    """The plan's style_en as the models read it: a plan of rules_v 6 loses a film grain the writer (or the user) put in
    it - an image-to-video scene freezes the grain the image model drew. An older plan: as it is (its shots' keys)."""
    st = plan.get("style_en", "") or ""
    return looks.ungrain(st) if _v6(plan) else st


def style_in(plan: dict, scene: Optional[dict]) -> str:
    """style_of for one scene: from rules_v 13 an indoor scene says the look's weather outside the windows
    (looks.indoors). Where it happens: its own place, else its chain's; a scene that moves on (`to_en`) out of the
    room keeps the look's words. An older plan: as style_of (its shots' keys)."""
    st = style_of(plan)
    if int((plan or {}).get("rules_v") or 0) < 13 or not scene:
        return st
    place = scene.get("place_en") or (opener_of(plan, scene) or {}).get("place_en") or ""
    to = scene.get("to_en") or ""
    return looks.indoors(st) if looks.is_indoor(place) and (not to or looks.is_indoor(to)) else st


def ungrain_for(plan: dict, text: str) -> str:
    """`text` (a hero's look) without film grain for a plan of rules_v 6; as it is for an older one."""
    return looks.ungrain(text) if _v6(plan) else text


def formula(plan: dict) -> int:
    """The prompt formula this plan was written with: `prompt_v`, a plan from before versions - 1 (its prompts, and so
    its shots' keys, stay as they were)."""
    v = plan.get("prompt_v")
    return v if isinstance(v, int) and not isinstance(v, bool) else 1


_STYLIZED = re.compile(r"\banime\b|\bmanga\b|cel[- ]?shad|cartoon|\b[23]d\b|\banimat(?:ed|ion)\b|pixar|\bcgi?\b|illustrat|"
                       r"claymation|stop[- ]motion|ghibli|\btoon", re.I)


def stylized(plan: dict) -> bool:
    """A drawn or animated picture by the video's style (style_en: anime, cel-shading, cartoon, 3D animation, an
    illustration), not live action: a handheld camera there jumps and pulls the drawing away, and flat fills move few
    pixels (checks.still_line). Not used in any prompt."""
    st = str(plan.get("style_en") or "")
    return bool(_STYLIZED.search(st)) and not re.search(r"live[- ]action|photoreal", st, re.I)


def beats_timeline(beats: list[str], seconds: int = SCENE_SECONDS, even: bool = False) -> str:
    """1-3 beats over the scene: 3 beats of a 5 s scene -> [0s-2s] [2s-4s] [4s-5s], as in the tested prompts. `even`
    (a 10 s grid's scene): 3 beats share any other length evenly too - a clip's scenes keep the 2-4-5 they were shot with."""
    beats = [b.strip() for b in beats if b and b.strip()][:3] or ["The scene holds, everything gently alive."]
    n = len(beats)
    fixed = n == 3 and not (even and seconds != SCENE_SECONDS)
    cuts = [0] + [(2, 4, 5)[i] if fixed else round(seconds * (i + 1) / n) for i in range(n)]
    return "\n".join(f"[{cuts[i]}s-{cuts[i + 1]}s] {b}" for i, b in enumerate(beats))


# ---------- spoken lines: under each person of a scene, what they say (Russian, said in Russian) ----------
# A line is {"who": the character's number (1 in a one-hero video), "text": the Russian words, "how": a key of HOW}.
# In the prompt it is a timeline line of its own, in the format tested in the lab:
#   [1s-4s] Character 2 says softly, in Russian: "Я обещал."
# The speaker is named the way the lock names them (The heroine / Character N), so the lips move on the right face.
HOW = {"": "says", "calm": "says calmly", "soft": "says softly", "whisper": "whispers", "loud": "says loudly",
       "shout": "shouts", "laugh": "says with a laugh", "smile": "says with a smile", "angry": "says angrily",
       "sad": "says sadly", "scared": "says fearfully", "thoughtful": "says thoughtfully", "tender": "says tenderly",
       "sing": "sings"}   # phase 10: a line sung (H3 and LTX make the voice themselves; LTX 2.3 to a track - the song's own)
HOW_SUNG = {**HOW, "sing": "sings the words, the lips moving with them"}   # rules_v 8, a clip's sung line (scene_timeline)
LINE_WORDS = 10          # what fits a 5 s scene with a moment for a look: about 10 words, 2-3 a second
WORDS_PER_SECOND = 2.5


def lines_of(plan: dict, scene: dict) -> list[dict]:
    """The scene's spoken lines that have words, of people who are in it (none in a video without people)."""
    if plan.get("mode") == "none":
        return []
    out = []
    for ln in scene.get("lines") or []:
        text = (ln.get("text") or "").strip().strip('"«»“”„ ').strip()
        if text:
            out.append({"who": int(ln.get("who") or 1), "text": text.replace('"', "”"), "how": ln.get("how") or ""})
    return out


def speaker(plan: dict, n: int) -> str:
    cast = plan.get("cast") or []
    if len(cast) <= 1:
        g = (cast[0] if cast else {}).get("gender")
        return "The heroine" if g == "female" else "The hero" if g == "male" else "The main character"
    return f"Character {n}"


def scene_timeline(plan: dict, scene: dict, seconds: Optional[int] = None) -> str:
    """The timeline: the beats alone (as before, word for word), or with the spoken lines. Over the scene's own
    length (a clip's scene, phase 11), in whole seconds; a storyboard scene's 5."""
    if seconds is None:
        from .grid import seconds_of
        seconds = max(2, round(seconds_of(scene)))
    lines = lines_of(plan, scene)
    if not lines:
        return beats_timeline(scene.get("beats_en") or [], seconds, bool(plan.get("scene_seconds")))
    # rules_v 8: a clip's sung line says the lips move with the words - a singer walking toward the camera was shot
    # walking with a closed mouth (2026-12-10, test 04)
    how = HOW_SUNG if plan.get("clip") and _v8(plan) else None
    return lines_timeline(scene.get("beats_en") or [], [(speaker(plan, ln["who"]), ln["how"], ln["text"]) for ln in lines], seconds,
                          spoken_lang_name(plan, lines), how, keep_all=_v14(plan))


def spoken_lang_name(plan: dict, lines: list[dict]) -> str:
    """The language the lines are in: a clip's sung words are the song's (clip.lang, recognised), whatever the
    storyboard's texts are in (an English song in a Russian storyboard); the rest the video's (i18n.plan_lang)."""
    sung = bool(plan.get("clip")) and all(ln["how"] == "sing" for ln in lines)
    if sung and plan["clip"].get("lang") in LANGS:
        return text_name(plan["clip"]["lang"])
    return plan_lang_name(plan)


def lines_timeline(beats: list[str], lines: list[tuple[str, str, str]], seconds: int, spoken: str = "Russian",
                   how_words: Optional[dict] = None, keep_all: bool = True) -> str:
    """Beats with spoken lines [(who, how, text)]: the first beat, the lines, the rest of the beats. A line gets the
    seconds its words need (2.5 words a second, at least 2); the beats share what is left, at least a second each.
    Every action stays, once and in order: one without a second of its own shares a line's interval, lines past the
    seconds are grouped. `keep_all` False - a plan before rules_v 14 (its shots' keys): beats past three, and past two
    when there is no room, are dropped. `how_words`: the words for each how (HOW when not given)."""
    if not keep_all:
        return _lines_timeline_13(beats, lines, seconds, spoken, how_words)
    words_of = how_words or HOW
    beats = [b.strip() for b in beats if b and b.strip()]
    speech = [f"{who} {words_of.get(how, 'says')}, in {spoken}: \"{text}\"" for who, how, text in lines]   # spoken: the video's language (i18n.plan_lang)
    if not speech:
        if len(beats) > seconds:
            beats = [" ".join(_sentence(b) for b in g) for g in _groups(beats, seconds)]
        return "\n".join(_timed([(b, seconds // len(beats) + (k < seconds % len(beats))) for k, b in enumerate(beats)]))
    need = [max(2, -(-len(text.split()) * 2 // 5)) for _, _, text in lines]   # ceil(words / 2.5)
    if len(speech) > seconds:
        speech, need = [" ".join(g) for g in _groups(speech, seconds)], [1] * seconds
    lead = int(bool(beats) and len(speech) < seconds)   # the first beat's own second, when the lines leave one
    while sum(need) + lead > seconds:   # long lines on a short scene: squeeze them evenly
        need[need.index(max(need))] -= 1
    free = seconds - sum(need)
    own = min(len(beats), free)   # the beats with seconds of their own: the first and the last ones
    if not beats:   # no action: the lines take the whole scene
        need[-1] += free
    beat_secs = [free // own + (k < free % own) for k in range(own)]
    tail = len(beats) - max(0, own - 1)
    items = list(zip(beats[:lead], beat_secs))
    for actions, line, sec in zip(_groups(beats[lead:tail], len(speech)), speech, need):
        items.append((" ".join([*map(_sentence, actions), line]), sec))
    items += list(zip(beats[tail:], beat_secs[1:]))
    return "\n".join(_timed(items))


def _groups(rows: list[str], slots: int) -> list[list[str]]:
    """`rows` in `slots` runs of near-equal length, in order; the longer runs (and the only rows) first."""
    at = [-(-i * len(rows) // slots) for i in range(slots + 1)]
    return [rows[a:b] for a, b in zip(at, at[1:])]


def _timed(items: list[tuple[str, int]]) -> list[str]:
    out, t = [], 0
    for text, sec in items:
        out.append(f"[{t}s-{t + sec}s] {text}")
        t += sec
    return out


def _lines_timeline_13(beats: list[str], lines: list[tuple[str, str, str]], seconds: int, spoken: str,
                       how_words: Optional[dict]) -> str:
    """lines_timeline as it was up to rules_v 13, word for word."""
    words_of = how_words or HOW
    beats = [b.strip() for b in beats if b and b.strip()][:3]
    need = [max(2, -(-len(text.split()) * 2 // 5)) for _, _, text in lines]   # ceil(words / 2.5)
    while beats and sum(need) + len(beats) > seconds and len(beats) > 1:
        beats.pop(1 if len(beats) > 2 else len(beats) - 1)
    while sum(need) + len(beats) > seconds and max(need) > 1:   # long lines on a short scene: squeeze them evenly
        need[need.index(max(need))] -= 1
    spare = seconds - sum(need) - len(beats)
    beat_secs = [1 + spare // len(beats) + (1 if k < spare % len(beats) else 0) for k in range(len(beats))] if beats else []
    if not beats:   # no action: the lines take the whole scene
        need[-1] += seconds - sum(need)
    items = []
    if beats:
        items.append((beats[0], beat_secs[0]))
    for (who, how, text), sec in zip(lines, need):
        items.append((f"{who} {words_of.get(how, 'says')}, in {spoken}: \"{text}\"", sec))
    items += list(zip(beats[1:], beat_secs[1:]))
    return "\n".join(_timed(items))


# «Склейки внутри сцены»: H3 follows shot markup in its prompt - «[Shot 2] 00:04.000 -
# hard cut to a close-up …» gave a cut at 3.88 s (on its latent grid, 3 frames early) on 2 seeds of 2, the same woman,
# light and place; the same beats as our timeline gave one continuous shot (2026-10-28). Each beat becomes a shot, the
# framing turning wide -> medium -> close from the scene's own; the first keeps the scene's (a continuation starts on it).
SHOT_ORDER = ("wide", "medium", "close")


def shots_timeline(plan: dict, scene: dict) -> str:
    """The scene's beats as shots with hard cuts between them, when the scene asks for it (`cuts`) and has 2-3 beats and
    no spoken lines (a line across a cut moves to another face); "" otherwise - the timeline as it always was."""
    beats = [b.strip() for b in scene.get("beats_en") or [] if b and b.strip()][:3]
    if not scene.get("cuts") or len(beats) < 2 or lines_of(plan, scene):
        return ""
    from .grid import seconds_of
    seconds = max(2, round(seconds_of(scene)))
    n = len(beats)
    fixed = n == 3 and not (plan.get("scene_seconds") and seconds != SCENE_SECONDS)
    at = [0] + [(2, 4, 5)[i] if fixed else round(seconds * (i + 1) / n) for i in range(n)]
    k0 = SHOT_ORDER.index(base_framing(scene.get("framing"))) if scene.get("framing") in FRAMING else 1
    cam = camera_words(scene)
    if opt := optics(plan, scene):   # the lens of the first shot (the cuts after it are the model's)
        cam = f"{cam}, {opt}"
    out = []
    for i, b in enumerate(beats):
        # the first shot at the scene's own size (any of the seven), the cuts after it turning wide -> medium -> close
        framing = (FRAMING.get(scene.get("framing")) or FRAMING["medium"] if i == 0 else FRAMING[SHOT_ORDER[(k0 + i) % 3]]).lower()
        how = f"{framing}, {cam}" if i == 0 else f"hard cut to a {framing}, static camera"
        out.append(f"[Shot {i + 1}] 00:{at[i]:02d}.000 - {how}: {b}")
    return "\n".join(out)


def voices(plan: dict, scene: dict) -> str:
    """What the audio line says about the voices of a scene with lines ("" without)."""
    lines = lines_of(plan, scene)
    if not lines:
        return ""
    who = {ln["who"] for ln in lines}
    sung = bool(plan.get("clip")) and all(ln["how"] == "sing" for ln in lines)   # a clip's singing scene (phase 11); a storyboard's prompts stay as they were
    spoken = spoken_lang_name(plan, lines)
    if len(who) > 1:
        return f"Their clear voices singing in {spoken}." if sung else f"Their clear voices speaking {spoken}."
    cast = plan.get("cast") or []
    g = cast[min(who.pop(), len(cast)) - 1].get("gender") if cast else None
    return _voice(g, sung, spoken)


def _voice(gender: Optional[str], sung: bool = False, spoken: str = "Russian") -> str:
    return {"female": "Her", "male": "His"}.get(gender or "", "Their") + (f" clear voice singing in {spoken}." if sung else f" clear voice speaking {spoken}.")


# ---------- spoken lines in a prompt written by hand (the graph's «Промт» node) ----------
# A line there is {"who": how the prompt names the speaker ("The heroine", "Character 2", "The old man"), "text",
# "how"}. weave_lines puts them into the prompt the way compose does for a storyboard scene: so a storyboard scene's
# prompt composed without its lines and woven with them is its prompt with them, word for word.
TIME_TAG = re.compile(r"^\s*\[\s*\d+(?:[.,]\d+)?\s*s?\s*[-–]\s*\d+(?:[.,]\d+)?\s*s?\s*\]\s*")
SPEAKER = re.compile(r"\b(The (?:heroine|hero|main character)|Character \d+)\b")
_FEMALE = re.compile(r"\b(heroine|woman|lady|girl|she|her|female|mother|grandmother|wife|sister|daughter)\b", re.I)
_MALE = re.compile(r"\b(hero|man|guy|boy|he|his|him|male|father|grandfather|husband|brother|son)\b", re.I)


def clean_line(ln: dict) -> Optional[dict]:
    text = (ln.get("text") or "").strip().strip('"«»“”„ ').strip()
    who = (ln.get("who") or "").strip() if isinstance(ln.get("who"), str) else ""
    if not text:
        return None
    out = {"who": who or "The main character", "text": text.replace('"', "”"), "how": ln.get("how") if ln.get("how") in HOW else ""}
    own = ln.get("audio")   # the line's own sound (a graph's «Промт»: an uploaded or recorded file of the project; a scene is drawn under it)
    if isinstance(own, str) and own.strip() and "/" not in own and "\\" not in own and not own.startswith("."):
        out["audio"] = own.strip()
    return out


PERSON = re.compile(r"\b(?:an?|the)\s+(?:[\w-]+\s+){0,3}?(woman|man|lady|person)\b", re.I)


def speakers_in(text: str) -> list[str]:
    """Who may speak in a prompt: the people it names the way the storyboard does, in order of their first mention;
    without such names - "The woman", "The man"... for the people it mentions."""
    out: list[str] = []
    for m in SPEAKER.finditer(text or ""):
        if m.group(1) not in out:
            out.append(m.group(1))
    if not out:
        for m in PERSON.finditer(text or ""):
            who = "The " + m.group(1).lower()
            if who not in out:
                out.append(who)
    return out


def gender_of(who: str, text: str) -> Optional[str]:
    """Whose voice: the speaker's own word ("The heroine", "the old man"), or the first word for a person in the
    sentence that introduces them in the prompt ("Character 2 (the same in every shot): a 40-year-old man ...")."""
    for s in (who, *(m.group(0) for m in re.finditer(re.escape(who) + r"[^.\n]{0,160}", text or "", re.I))):
        f, m = _FEMALE.search(s), _MALE.search(s)
        if f or m:
            return "female" if f and (not m or f.start() < m.start()) else "male"
    return None


def split_lines(plan: dict, scene: dict) -> tuple[str, list[dict]]:
    """A storyboard scene -> a «Промт» node's text and lines: its prompt without the lines, the lines with their
    speakers named (woven back, they give its prompt word for word - the same cache key)."""
    lines = [] if is_raw(scene) else lines_of(plan, scene)
    if not lines:
        return scene.get("prompt") or compose(plan, scene), []
    bare = {k: v for k, v in scene.items() if k != "lines"}
    return compose(plan, bare), [{"who": speaker(plan, ln["who"]), "text": ln["text"], "how": ln["how"]} for ln in lines]


def weave_lines(text: str, lines: list[dict], seconds: int = SCENE_SECONDS, spoken: str = "Russian", keep_all: bool = True) -> str:
    """A prompt and its spoken lines -> the prompt H3 gets: the lines go into its Timeline among the beats
    (lines_timeline; a prompt without a Timeline gets one), the voices first in its Audio line (one is added after the
    timeline when there is none). No lines: the text as it is. `keep_all` False: as woven before rules_v 14 (a shot
    made then is found by it, graph.earlier_texts)."""
    lines = [x for x in (clean_line(ln) for ln in lines or []) if x]
    if not lines:
        return text
    rows = (text or "").strip().split("\n")
    head = next((i for i, r in enumerate(rows) if r.strip().lower().startswith("timeline:")), None)
    if head is None:   # no timeline: one before the audio line, or at the end
        at = next((i for i, r in enumerate(rows) if r.strip().lower().startswith("audio:")), None)
        if at is None:
            rows += ["", "Timeline:"]
            head = len(rows) - 1
        else:
            rows[at:at] = ["Timeline:", ""]
            head = at
    end = head + 1
    while end < len(rows) and TIME_TAG.match(rows[end]):
        end += 1
    beats = [TIME_TAG.sub("", r).strip() for r in rows[head + 1:end]]
    timeline = lines_timeline(beats, [(x["who"], x["how"], x["text"]) for x in lines], seconds, spoken,
                              keep_all=keep_all).split("\n")
    rows[head + 1:end] = timeline
    who = {x["who"] for x in lines}
    voice = f"Their clear voices speaking {spoken}." if len(who) > 1 else _voice(gender_of(next(iter(who)), text), spoken=spoken)
    audio = next((i for i, r in enumerate(rows) if r.strip().lower().startswith("audio:")), None)
    if audio is None:
        at = head + 1 + len(timeline)
        rows[at:at] = ["", f"Audio: {voice}"]
    else:
        rest = rows[audio].strip()[6:].strip()
        rest = rest[:1].upper() + rest[1:]   # a sentence of its own after the voice
        if rest.lower().startswith("no music"):
            rows[audio] = f"Audio: {voice} {rest}"
        else:
            rows[audio] = f"Audio: {voice} {rest} Everything else stays quiet under the voices." if rest else f"Audio: {voice}"
    return re.sub(r"\n{3,}", "\n\n", "\n".join(rows)).strip()


def _sentence(s: str) -> str:
    s = (s or "").strip()
    return s if not s or s[-1] in ".!?" else s + "."


def _lower_first(s: str) -> str:
    """'Dark waterproof jacket' -> 'dark waterproof jacket' inside a sentence; 'NASA' and 'I' stay."""
    s = (s or "").strip()
    return s[0].lower() + s[1:] if len(s) > 1 and s[0].isupper() and not s[1].isupper() else s


def _wearing(c: dict) -> str:
    return f" Wearing {_sentence(_lower_first(c['outfit_en']))}" if c.get("outfit_en") else ""


# Formula 4: the things a person carries, told apart from what they wear. An actor's card lists them in the outfit
# («a worn leather coat, leather gloves, a satchel, a pale bone wand»); pasted as one «Wearing ...» line next to another
# person's, H3 handed a wand to whoever had free hands (2026-12-10, test 05). A piece is a carried thing when it says
# so («holding a wand») or names one and nothing worn («a satchel»); «a belt with a dagger» stays clothing.
CARRY_VERB = re.compile(r"^(?:and\s+)?(?:holding|holds|carrying|carries|clutching|gripping)\s+(?:(?:her|his|their)\s+)?", re.I)
PROPS = re.compile(r"\b(wands?|staffs?|swords?|sabres?|sabers?|daggers?|knives|knife|blades?|guns?|pistols?|revolvers?|rifles?|"
                   r"arrows|quiver|spears?|axes?|hammers?|shields?|umbrellas?|parasols?|canes?|walking sticks?|sticks?|"
                   r"books?|notebooks?|journals?|diary|phones?|smartphones?|cameras?|guitars?|violins?|ukuleles?|microphones?|"
                   r"cups?|mugs?|glass|bottles?|flasks?|bouquets?|flowers|lanterns?|torch|torches|flashlights?|candles?|"
                   r"suitcases?|briefcases?|satchels?|backpacks?|rucksacks?|handbags?|purses?|tote bags?|bags?|baskets?|"
                   r"boxes|box|maps?|scrolls?|letters?|envelopes?|keys?|leash|skateboards?|surfboards?|balls?|balloons?|"
                   r"brooms?|orbs?|crystal balls?|lutes?|drums?|tablets?|laptops?|folders?)\b", re.I)
WORN = re.compile(r"\b(dressed|clad|coats?|jackets?|blazers?|dress(es)?|gowns?|skirts?|shirts?|blouses?|"
                  r"t-shirts?|tops?|hoodies?|sweaters?|jumpers?|cardigans?|trousers|pants|jeans|shorts|"
                  r"leggings|boots|shoes|sneakers|heels|sandals|socks|tights|stockings|fleece|waders|uniform|suit|"
                  r"robes?|bikini|lingerie|scarf|scarves|hat|cap|hood|cloak|cape|mantle|corset|vest|apron|tie|"
                  r"belt|gloves?|pendant|necklace|choker|earrings?|bracelets?|rings?|watch|glasses|sunglasses|"
                  r"mask|crown|tiara|veil|headband|harness|holster|sheath|scabbard|strap)\b", re.I)


def _outfit_pieces(text: str) -> list[str]:
    return [p.strip(" .") for p in re.split(r",\s*|;\s*|\s+and\s+(?=(?:a|an|the|her|his|their)\b)", text or "") if p and p.strip(" .")]


def split_outfit(text: str) -> tuple[str, list[str]]:
    """An outfit -> (what is worn, [the things carried]); nothing carried: the text as it is and []."""
    pieces = _outfit_pieces(text)
    worn, items = [], []
    for p in pieces:
        bare = CARRY_VERB.sub("", p).strip()
        if (bare != p and bare) or (PROPS.search(p) and not WORN.search(p)):
            items.append(re.sub(r"^with\s+", "", bare, flags=re.I) or p)
        else:
            worn.append(p)
    if not items:
        return (text or "").strip(), []
    return ", ".join(worn), items


def _and(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def own_items_line(who: str, items: list[str]) -> str:
    """«Character 2's own items: a slim dark wooden wand.» / «Her own items: ...» (who: a possessive or a name)."""
    whose = who if who.lower() in ("her", "his", "their", "its") else f"{who}'s"
    whose = whose[:1].upper() + whose[1:]
    return f"{whose} own items: {_sentence(_and([_lower_first(x) for x in items]))}"


EACH_OWN = "Each person keeps only their own items; nobody holds another person's things."


def _wearing4(c: dict, who: str) -> str:
    """Formula 4's outfit of one character: the clothes as «Wearing ...», the things carried as their own items."""
    worn, items = split_outfit(c.get("outfit_en") or "")
    if not items:
        return _wearing(c)
    out = f" Wearing {_sentence(_lower_first(worn))}" if worn else ""
    return out + " " + own_items_line(who, items)


def _pos(c: dict) -> str:
    return "its" if is_nonperson(c) else {"female": "her", "male": "his"}.get(c.get("gender"), "their")


def from_of(plan: dict, scene: dict) -> Optional[dict]:
    """The scene whose last frame a continuation starts from: its `from` (the id of any earlier scene), else the
    scene just before it. None for a new scene."""
    if scene.get("kind") != "continue":
        return None
    scenes, i = plan["scenes"], scene["index"]
    if scene.get("from"):
        src = next((s for s in scenes[:i] if s.get("id") == scene["from"]), None)
        if src:
            return src
    return scenes[i - 1] if i > 0 else None


def opener_of(plan: dict, scene: dict) -> Optional[dict]:
    """The "new" scene this scene goes on from, through the frames it starts from (the scene itself when it is new)."""
    s, steps = scene, 0
    while s is not None and s["kind"] != "new" and steps <= len(plan["scenes"]):
        s, steps = from_of(plan, s), steps + 1
    return s


def scene_cast(plan: dict, scene: Optional[dict] = None) -> list[tuple[int, dict]]:
    """[(index in cast, character)] in this scene. With several people a scene says who is in it (`who`, numbers from 1);
    a continuation that says nothing keeps the people of the scene that opened its chain; none said = everyone.
    A look in the prompt draws that person, so only the people of the scene go in."""
    cast = plan.get("cast") or []
    everyone = list(enumerate(cast))
    if plan["mode"] != "several" or scene is None:
        return everyone
    said = scene.get("who") or (opener_of(plan, scene) or {}).get("who") or []
    who = sorted({n for n in said if isinstance(n, int) and 1 <= n <= len(cast)})
    return [(n - 1, cast[n - 1]) for n in who] or everyone


def has_photo(c: dict) -> bool:
    """A character with a photo of their own (`photo`, a file in the project), or the hero described from the photo of
    the idea screen (`from_photo`: the project's photo)."""
    return bool(c.get("photo") or c.get("from_photo"))


def photo_people(plan: dict, scene: dict) -> list[int]:
    """The cast indices of the people in this scene who have a photo, in cast order: Ref2VA gets their photos as
    <Picture 1>, <Picture 2>... in exactly this order. A scene that lists its `faces` (cast numbers from 1; a storyboard
    made from a graph) gets those, in its own order."""
    cast = plan.get("cast") or []
    if scene.get("faces") is not None:
        return [n - 1 for n in scene["faces"] if isinstance(n, int) and 1 <= n <= len(cast) and has_photo(cast[n - 1])]
    if no_cast(plan, scene):
        return []   # no hero's photo for Ref2VA, a drawn frame or the face check: the hero isn't in it
    if len(cast) == 1:
        return [0] if has_photo(cast[0]) else []
    return [i for i, c in scene_cast(plan, scene) if has_photo(c)]


# who may be in the frame by role or by name (the writer names the heroine «Alisa»): with PEOPLE, has_people's words
ROLES = re.compile(r"\b(heroine|hero|singer|dancer|character|protagonist|performer|musician|guitarist|drummer|band|couple|crowd)\b", re.I)
_NAME = re.compile(r"\b[A-ZА-ЯЁ][a-zа-яё]{2,}\b")
_SMALL = re.compile(r"\b[a-zа-яё]+\b")   # the words written small (no re.I)


# rules_v 4: a cast entry is a person (no `kind` = a person: older plans), an animal, a robot or a creature (a fantasy /
# cartoon being, a toy); what a picture must keep the same for each
KIND_KEEP = {"animal": "fur, markings and face", "robot": "shape, materials and lights", "creature": "body, skin and markings",
             "faceless": "mask or hood, clothes and silhouette"}   # faceless: the beat clip's hero (hero.FACELESS_PRESETS)


def kind_of(c: Optional[dict]) -> str:
    k = (c or {}).get("kind")
    return k if k in KIND_KEEP else "person"


def is_nonperson(c: Optional[dict]) -> bool:
    """A cast entry that is not a person (rules_v 4: `kind` animal / robot / creature)."""
    return kind_of(c) != "person"


def faces_apply(plan: dict, i: Optional[int] = None) -> bool:
    """Whether a face detector can judge the cast: false for a hero that is an animal, a robot or a creature (character i), or
    when the cast has no person at all. An older plan (no `kind`) and an empty cast: as before, true."""
    cast = plan.get("cast") or []
    if i is not None:
        return not (0 <= i < len(cast) and is_nonperson(cast[i]))
    return not cast or any(not is_nonperson(c) for c in cast)


def has_people(scene: dict, plan: Optional[dict] = None) -> bool:
    """Whether the scene's actions name someone in the frame: a person, a pronoun, a hand, a role, or a hero by the name
    their look uses (a capitalised word of the actions found in a hero's look); a scene without actions is taken as
    having its people. A clip's insert of the empty coat on the chair names nobody: no portrait goes to it."""
    beats = " ".join(b for b in scene.get("beats_en") or [] if b)
    if not beats.strip() or PEOPLE.search(beats) or ROLES.search(beats):
        return True
    if any(is_nonperson(c) for c in (plan or {}).get("cast") or []):   # «the kitten» / «it» name no one by PEOPLE: the scene's `who` says who is absent
        return True
    looks = " ".join(f"{c.get('en') or ''} {c.get('ru') or ''}" for c in (plan or {}).get("cast") or [])
    # a name is never written small: «The» starting a sentence of the actions and of a look is no one's name
    small = set(_SMALL.findall(f"{beats} {looks}"))
    return any(w.lower() not in small and re.search(rf"\b{re.escape(w)}\b", looks) for w in _NAME.findall(beats))


def uses_refs(plan: dict, scene: dict) -> bool:
    """Ref2VA for this scene: the plan says `ref_photo` and someone in the scene has a photo. A new scene that is not
    started from a photo; with `ref_all` (an experiment, off by default) every scene - a continuation and a scene from
    a photo too, their start frame anchored on top (graphs.scene's guide), so the face is checked against the photo
    every 5 s instead of drifting. Tried 2026-10-22: the face at 15 s stayed closer to the photo, but the framing
    suffered (the head out of the frame, the photo's surroundings in it). A scene with its own `faces` - any kind, as
    the graph shoots it."""
    if not plan.get("ref_photo") or plan["mode"] == "none" or not photo_people(plan, scene) or not has_people(scene, plan):
        return False
    if cam_frame(scene) and scene.get("faces") is None:
        # a frame drawn by the camera settings: its face is drawn from the photo already, and Ref2VA on top of it (`ref_all`)
        # left the frame - an extreme wide started as a medium shot, a detail cut to another place (GPU test 2026-12-11)
        return False
    return bool(plan.get("ref_all")) or scene.get("faces") is not None or (scene["kind"] == "new" and not starts_from_photo(scene))


def lock_text(plan: dict, scene: Optional[dict] = None) -> str:
    """The part that must stay word for word the same in every scene (with several people: in every scene of theirs)."""
    if plan["mode"] == "none":
        return _sentence(plan.get("world", {}).get("en", ""))
    cast = plan.get("cast") or []
    v4 = formula(plan) >= 4   # the things carried are the person's own (_wearing4)
    if len(cast) == 1:
        c = cast[0]
        who = "The heroine" if c.get("gender") == "female" else "The hero" if c.get("gender") == "male" else "The main character"
        out = f"{who} (the same {kind_of(c)} in every shot): {_sentence(c['en'])}{_wearing4(c, _pos(c)) if v4 else _wearing(c)}"
        out = looks.ungrain(out) if _v6(plan) else out
        return looks.unphoto(out, _v5(plan)) if looks.stylised(plan) else out
    people = scene_cast(plan, scene)
    text = " ".join(f"Character {i + 1} (the same in every shot): {_sentence(c['en'])}"
                    f"{_wearing4(c, f'Character {i + 1}') if v4 else _wearing(c)}" for i, c in people)
    if v4 and len(people) > 1 and any(split_outfit(c.get("outfit_en") or "")[1] for _, c in people):
        text += " " + EACH_OWN
    if _v6(plan):
        text = looks.ungrain(text)
    if looks.stylised(plan):
        text = looks.unphoto(text, _v5(plan))
    if len(people) < len(cast):
        names = " and ".join(f"Character {i + 1}" for i, _ in people)
        text += f" Only {names} {'is' if len(people) == 1 else 'are'} in this scene, nobody else."
    return text


def _whose(plan: dict, scene: Optional[dict] = None) -> str:
    people = scene_cast(plan, scene)
    if len(people) != 1:
        return "everyone's"
    if is_nonperson(people[0][1]):
        return "its"
    return {"female": "her", "male": "his"}.get(people[0][1].get("gender"), "their")


# Formula 4: people in the background who are not the cast - a crowd, passers-by, a market's vendors. With the hero's
# face as the only face in the prompt (and in Ref2VA's pictures) the video model gave it to them too (2026-12-10, test 04:
# two passers-by with the hero's beard and hair). Said only where the scene has such people.
CROWD = re.compile(r"\b(crowd\w*|throngs?|passers?-?by|passersby|bystanders?|onlookers?|pedestrians?|commuters?|shoppers?|"
                   r"customers?|vendors?|merchants?|stallholders?|street sellers?|audience|spectators?|guests?|revell?ers?|"
                   r"partygoers?|strangers?|(?:other|many|several|some|few|more) (?:people|men|women|faces|figures|dancers|"
                   r"travell?ers|passengers|guests)|people (?:walk|pass|hurr|mill|danc|sit|stand|gather|mov|queue|chat)\w*|"
                   r"bustl\w*|packed|busy (?:street|market|square|station|platform|caf\w*|road|crossing|sidewalk|pavement))\b", re.I)
CROWD_PLACES = re.compile(r"\b(market\w*|bazaars?|festivals?|fairgrounds?|carnivals?|nightclubs?|dance floors?|concerts?|parade|"
                          r"rush hour)\b", re.I)
NOBODY_AROUND = re.compile(r"\b(empty|deserted|abandoned|nobody|no one|no other people|alone|lonely|closed)\b", re.I)


def has_crowd(text: str) -> bool:
    """Other people around in these words: named (a crowd, passers-by, vendors), or a crowded kind of place (a market, a
    festival) that nothing says is empty."""
    return bool(CROWD.search(text or "") or (CROWD_PLACES.search(text or "") and not NOBODY_AROUND.search(text or "")))


def crowd_line(plan: dict, scene: dict) -> str:
    """Formula 4: «The people in the background are strangers with their own different faces, not the hero.» for a
    scene of the cast with other people around (CROWD in its words, or a crowded kind of place that nothing says is
    empty); "" otherwise (an older plan, nobody of the cast in it, no one else around)."""
    if formula(plan) < 4 or plan.get("mode") == "none":
        return ""
    place = scene.get("place_en") or (opener_of(plan, scene) or {}).get("place_en") or ""
    if not has_crowd(" ".join([*(b for b in scene.get("beats_en") or [] if b), place, scene.get("sound_en") or "", scene.get("start_en") or ""])):
        return ""
    cast = plan.get("cast") or []
    if len(cast) == 1:
        if is_nonperson(cast[0]):
            return ""
        who = "the heroine" if cast[0].get("gender") == "female" else "the hero" if cast[0].get("gender") == "male" else "the main character"
    else:
        people = [i for i, c in scene_cast(plan, scene) if not is_nonperson(c)]
        if not people:
            return ""
        who = " or ".join(f"Character {i + 1}" for i in people)
    return f"The people in the background are strangers with their own different faces and hair; none of them looks like {who}."


def place_line(plan: dict, scene: dict) -> str:
    if scene["kind"] == "new":
        place = scene.get("place_en", "").strip()
        if plan["mode"] == "none" and (not place or place in plan.get("world", {}).get("en", "")):
            return ""   # the world line already says where it starts
        return "Scene: " + _sentence(place or "the same place as before")
    if plan["mode"] == "none":
        prev = from_of(plan, scene)
        return "Scene continues: " + _sentence(_lower_first((prev or {}).get("to_en") or "the previous moment"))
    place = (opener_of(plan, scene) or {}).get("place_en", "")
    return "Scene continues in the same place" + (f": {_sentence(place)}" if place else ".")


def is_raw(scene: dict) -> bool:
    """The user writes this scene's prompt by hand (`raw`, maybe still empty): it goes to H3 as it is - no formula,
    no look, no validator, and the writer never touches the scene."""
    return scene.get("raw") is not None


def starts_from_photo(scene: dict) -> bool:
    """A new scene with a start photo (`start_photo`, a file in the project): H3 starts from that picture (i2v), the
    way a continuation starts from the previous last frame. A continuation ignores it."""
    return scene.get("kind") == "new" and bool(scene.get("start_photo"))


def no_cast(plan: dict, scene: dict) -> bool:
    """A one-hero video's scene the hero is not in: its `who` is [] (a landscape, a detail, a memory without the hero;
    a new scene's own, a continuation's own or else its opener's, as the inspector shows it), and nobody sings or
    speaks in it. Its prompt carries nothing of the hero - no look, no face to keep, no «his lips stay closed»
    (2026-11-01, a clip's inserts: H3 drew a man of the hero's look into the empty shots) - and the hero's face is
    never checked in it. With several people [] stays «not said» (scene_cast: everyone): the writer's who filtered to
    nothing is [] too."""
    if plan.get("mode") != "one" or lines_of(plan, scene):
        return False
    own = scene.get("who")
    if own:
        return False
    if scene.get("kind") != "continue":
        return isinstance(own, list)
    said = (opener_of(plan, scene) or {}).get("who")
    return isinstance(said, list) and not said


def nobody(plan: dict, scene: dict, steps: int = 0) -> bool:
    """A people video's scene with nobody in it: its actions name no one, nobody speaks, and the frame it starts from
    is empty too - a continuation's source names nobody, a start picture is a frame drawn empty (frames._draw_empty;
    the user's photo may show anyone), or the scene says the hero isn't in it (no_cast)."""
    if plan["mode"] == "none" or lines_of(plan, scene) or has_people(scene, plan):
        return False
    if no_cast(plan, scene):
        return True
    # rules_v 10: an insert / detail shows objects only. GPU trial 2026-12-12 on the canvas (its frames carry no `empty`
    # flag): the insert's prompt got the heroine's outfit and «her lips stay closed», and LTX put a stranger in the puddle
    if int(plan.get("rules_v") or 0) >= 10 and _insert_scene(scene):
        return True
    if scene.get("kind") == "continue":
        src = from_of(plan, scene)
        return src is None or (steps <= len(plan["scenes"]) and nobody(plan, src, steps + 1))
    if starts_from_photo(scene):
        return bool((scene.get("frame") or {}).get("empty"))
    return True


def held(plan: dict, scene: dict) -> bool:
    """Formula 2: a new scene shot from its picture without Ref2VA - the picture is the place, the people, the light
    and the style, the prompt only what happens from it on."""
    if formula(plan) < 2 or uses_refs(plan, scene):
        return False
    # a look drawn by every frame (looks.needs_frame): a continuation too - its picture is the last frame, in the look;
    # the style or the place said again turned a drawn look into a live photo (2026-11-03)
    return starts_from_photo(scene) or (scene.get("kind") == "continue" and looks.needs_frame(plan))



def hold_camera(scene: dict) -> str:
    """The camera of a scene held on its picture: the scene's own when it is calm, else a slow push-in."""
    cam = scene.get("camera") if scene.get("camera") in HOLD_CAMERAS else "push_in"
    return camera_words({**scene, "camera": cam})


def is_written(scene: dict) -> bool:
    return bool((scene.get("raw") or "").strip()) if is_raw(scene) else bool(scene.get("beats_en"))


def compose(plan: dict, scene: dict) -> str:
    if is_raw(scene):
        return scene["raw"].strip()
    cam = camera_words(scene)
    framing = FRAMING.get(scene.get("framing"), "Medium shot")
    parts = []
    refs = uses_refs(plan, scene)
    hold = held(plan, scene)
    bare = no_cast(plan, scene)   # the hero is not in it: none of the hero's words, whatever the formula
    empty = (formula(plan) >= 2 or bare) and nobody(plan, scene)   # formula 2: no look, no face to keep where nobody is
    if (scene["kind"] == "continue" or starts_from_photo(scene)) and not refs:
        # i2v: the start frame is <Picture 1>. With Ref2VA the pictures are the faces and the start frame is anchored
        # in the latent (graphs.scene's guide), so it is not named
        parts.append("Continue seamlessly from <Picture 1>.")
    if hold:
        # the picture is the style, the people and the place: their words again made H3 cut to the described place
        # (2026-10-28, a café instead of the street of the picture); a shot with nobody holds only its place (rules_v 12)
        parts.append(FRAME_HOLD_EMPTY if int(plan.get("rules_v") or 0) >= 12 and nobody(plan, scene) else FRAME_HOLD)
        if looks.stylised(plan) and not looks.needs_frame(plan) and (st := looks.unphoto(style_of(plan), _v5(plan))):
            parts.append(_sentence(st))   # a stylised look says its style in the frame scene too
        if tech := looks.tech(plan):   # a look drawn by every frame: one phrase of the technique, nothing more
            parts.append(tech)
        if (scene.get("frame") or {}).get("empty") and not empty and not bare and (lock := lock_text(plan, scene)):
            parts.append(lock)   # a frame drawn empty that the scene's people come into: only the look shows them
        elif not empty and not bare and any(is_nonperson(x) for _, x in scene_cast(plan, scene)) and (lock := lock_text(plan, scene)):
            parts.append(lock)   # an animal, a robot, a creature has no face reference: its look stays in the words
        if not empty and not bare:
            parts.append(crowd_line(plan, scene))   # formula 4: the people around are not the hero (no place words)
            if not any(p_ and "Wearing" in p_ for p_ in parts):
                parts.append(outfit_hold(plan, scene))   # rules_v 11: the outfit's words, the feet the frame may not show
    else:
        parts.append(_sentence(looks.unphoto(style_of(plan), _v5(plan)) if looks.stylised(plan) else style_in(plan, scene)))
        if refs:
            # Ref2VA (render.py gives the photos as <Picture 1>, <Picture 2>... in this order): name who each photo is,
            # in the words of the lock below
            cast = plan.get("cast") or []
            for k, i in enumerate(photo_people(plan, scene)):
                who = (("The heroine" if cast[0].get("gender") == "female" else "The hero" if cast[0].get("gender") == "male" else "The main character")
                       if len(cast) == 1 else f"Character {i + 1}")
                if is_nonperson(cast[i]):
                    parts.append(f"{who} is the {kind_of(cast[i])} in <Picture {k + 1}>: exactly the same {KIND_KEEP[kind_of(cast[i])]} as in <Picture {k + 1}>.")
                    continue
                parts.append(f"{who} is the person in <Picture {k + 1}>: exactly the same face and hair as in <Picture {k + 1}>.")
        if not empty and not bare and (lock := lock_text(plan, scene)):
            parts.append(lock)
        if not empty and not bare:
            parts.append(crowd_line(plan, scene))   # formula 4: the people around are not the hero
        if not cam_frame(scene):   # a camera frame (Ref2VA on top of it, `ref_all`): its place is the picture's, not words
            parts.append(place_line(plan, scene))
    if shots := shots_timeline(plan, scene):
        parts.append("Shots:\n" + shots)
    else:
        opt = optics(plan, scene)   # the lens and the depth, when chosen and the scene starts from its words
        keep = keep_framing(scene, "h3")   # a frame drawn by the camera settings: its size held ("" otherwise: keys stay)
        keep = f"; {keep}" if keep else ""
        parts.append(f"Camera: the framing of <Picture 1>, {hold_camera(scene)}{keep}." if hold
                     else f"Camera: {framing.lower()}, {cam}{', ' + opt if opt else ''}{keep}.")
        parts.append("Timeline:\n" + scene_timeline(plan, scene))
    if mood := emotion_text(plan, scene):   # «Эмоция сцены», when chosen
        parts.append(f"Mood: {mood}.")
    if audio := audio_text(plan, scene):
        parts.append("Audio: " + audio)
    if anchor := looks.medium_anchor(plan):
        parts.append(anchor)   # rules_v 4, a stylised look: the medium again at the end of every scene
    parts.append(TAIL_NONE if plan["mode"] == "none" else TAIL_EMPTY if empty else TAIL_PLAIN if bare
                 else TAIL_NONPERSON.format(keep=KIND_KEEP[kind_of(scene_cast(plan, scene)[0][1])]) if _whose(plan, scene) == "its" else TAIL_PEOPLE.format(who=_whose(plan, scene)))
    return "\n\n".join(p for p in parts if p)


def audio_text(plan: dict, scene: dict) -> str:
    """What the scene's sound is, after "Audio: ": the voices first, then the music (or none: the user's own track
    plays over the video) and the scene's own sound under them."""
    sound = _sentence(scene.get("sound_en", ""))
    voice = voices(plan, scene)   # "" without spoken lines: the audio line stays as it was
    # formula 2: a clip's scene that does not sing (its sound is off, the song plays over it) keeps the lips closed -
    # H3 opened them for "her voice singing" out of time with the song
    closed = ""
    if not voice and plan.get("clip") and scene.get("shot") != "sing" and formula(plan) >= 2 and plan["mode"] != "none" \
            and not nobody(plan, scene) and not no_cast(plan, scene):
        closed = f"No singing and no speech: {_whose(plan, scene)} lips stay closed."
    if plan.get("clip") and plan["mode"] != "none" and nonperson_singer(plan, scene) and (voice or closed):
        # rules_v 5: a robot or an animal has no lips - no singing voice, no «its lips stay closed»; the song plays over it
        voice, closed = "", "No singing and no speech."
    if plan.get("no_music"):
        # the user's own track plays over the video: the scenes make only their natural sound, no music of their own
        natural = "the natural sound of the scene" + (f": {_lower_first(sound)}" if sound else ", quiet ambience.")
        head = voice or closed
        return f"{head} No music, only {natural}" if head else f"no music, only {natural}"
    if sound and sound.rstrip(".").lower() in plan.get("audio_en", "").lower():
        sound = ""
    music = _sentence(plan.get("audio_en", ""))
    # the voices first; whatever the video's sound is (music or a soundscape), it stays under them
    under = "Everything else stays quiet under the voices." if voice and (music or sound) else ""
    return " ".join(x for x in (voice, closed, music, sound, under) if x)


# ---------- the validator ----------

CYRILLIC = re.compile(r"[А-Яа-яЁё]")
NEW_PLACE = re.compile(r"\b(arriv\w*|enters?|entering|walks? (in)?to (a|an|another|the next)|steps? (in)?to (a|an|another)|"
                       r"(in|at|to) (a|an) (new|different|another) (place|room|location|street|world)|moves? to (a|another)|"
                       r"cut(s)? to|transitions? to (a|an|another)|suddenly|teleport\w*|now (in|at|on) (a|an|another)|"
                       r"(the )?scene (changes|shifts))\b", re.I)
TEXT_IN_FRAME = re.compile(r"\b(text|captions?|subtitles?|logos?|watermarks?|lettering|letters|typography|title card|"
                           r"(sign|banner|screen|poster|note) (that )?(reads?|says?|reading|saying)|writ(es|ing) (on|in)|the words)\b", re.I)
# «strip lights» undress nobody: lighting words are put aside for that one check
STRIP_LIGHT = re.compile(r"\b(?:strip[-\s]+light(?:s|ing)?|strips? of (?:led )?lights?|"
                         r"(?:led|light)[-\s]+strips?(?!\s+(?:off|out|down|to|naked|his|her|their)\b))\b", re.I)
OUTFIT_CHANGE = re.compile(r"\b(takes? off|taking off|puts? on|putting on|chang\w* (into|clothes|outfit)|undress\w*|"
                           r"removes? (her|his|their)|strips?|unbutton\w*|gets? dressed|slips? out of)\b", re.I)
PEOPLE = re.compile(r"\b(she|he|her|his|him|woman|women|man|men|girl|boy|person|people|crowd|figure|hand|hands|"
                    r"silhouette|someone|anyone)\b", re.I)
MINOR = re.compile(r"\b(teen\w*|adolescen\w*|child\w*|kids?|minors?|school ?(girl|boy)s?|underage|juvenile|young girl|"
                   r"little (girl|boy)|baby|toddler)\b", re.I)
CLOTHING = re.compile(r"\b(dressed|clad|coats?|jackets?|blazers?|dress(es)?|gowns?|skirts?|shirts?|blouses?|"
                      r"t-shirts?|hoodies?|sweaters?|jumpers?|cardigans?|trousers|pants|jeans|shorts|leggings|boots|shoes|"
                      r"sneakers|heels|fleece|waders|uniform|suit|robe|bikini|lingerie|scarf|hat|cap)\b", re.I)
PLACEHOLDER_RU = re.compile(r"^\s*(сцена|scene)\s*\d*\s*\.?\s*$", re.I)
# Walking without a direction to the camera: H3 keeps the faces to the camera and moves people away - they walk backward
# (2026-10-22, «Прогулка в парке»: "walks forward slowly" + "move deeper into the path").
VAGUE_WALK = re.compile(r"\b(walk(s|ing)?|stroll(s|ing)?|mov(e|es|ing)|step(s|ping)?|head(s|ing)?|go(es|ing)?)\s+"
                        r"(forward|forwards|ahead|on|onward|deeper|further|farther|along|down|up)\b", re.I)
CAMERA_DIRECTION = re.compile(r"\b(toward|towards|away from|to|past)\s+(the\s+)?(camera|lens|viewer)\b|\bfrom behind\b|\bfacing\b", re.I)
TOWARD = re.compile(r"\btowards?\s+(the\s+)?(camera|lens|viewer)\b", re.I)
AWAY = re.compile(r"\baway from\s+(the\s+)?(camera|lens|viewer)\b|\b(deeper|further|farther) (into|down|along)\b|\binto the distance\b", re.I)
# Cast guard: people the cast does not have. Only words that can't name a cast member - a role
# noun ("the soldier", "a figure") is how the writer often names the hero (2026-10-28, «Неоновый киборг»: 40 of 120
# scenes would have been flagged for nothing), so no role nouns here. A look the prompt does not carry draws a random face.
INVENTED = re.compile(r"\b(strangers?|crowds?|passers?-?by|bystanders?|onlookers?|pedestrians|spectators|"
                      r"other (people|dancers|guests|men|women)|a group of (people|men|women|friends)|"
                      r"another (man|woman|person|girl|guy)|someone else)\b", re.I)
SEQUENCE = re.compile(r"\b(then|after that|afterwards|and finally)\b", re.I)   # "they" / "before" are not: shards fly, she stops before the gate
BEAT_WORDS = (3, 40)
# Formula 3, a clip's singer and performer: waving arms and a pair of shoes in her hands smeared - the hands and what
# they held swam (the user, 2026-10-30). The hands stay empty and below the shoulders, she doesn't spin
_HIS = r"(?:her|his|their|both)"
HANDS = re.compile(rf"\b(wav(?:es|ing) {_HIS} (?:arms?|hands?)|waves? (?:goodbye|at)|"
                   rf"(?:rais|lift|throw|stretch|reach|fling|swing)(?:es|s|ing)? {_HIS} (?:arms?|hands?)|"
                   rf"(?:arms?|hands?) (?:raised|up high|in the air|over {_HIS} head)|above {_HIS} head|"
                   # «holds the last note», «holds still», «holding back tears», «holds her gaze» hold nothing
                   rf"hold(?:s|ing)?\b(?!\s+(?:still|back|steady|on\b|{_HIS}\s+(?:gaze|breath|pose|position|stare|note|head|chin)|"
                   r"(?:the|a|that|this)\s+(?:\w+\s+)?(?:note|gaze|look|pose|moment|beat|line|silence)))|clutch(?:es|ing)?|"
                   r"grip(?:s|ping)?|carr(?:y|ies|ying)|"
                   # the wind spins her hair, a scarf twirls: not her spinning (and see hand_problems: «the wind spins»)
                   rf"(?:spin(?:s|ning)?|twirl(?:s|ing)?|whirl(?:s|ing)?)\b(?!\s+(?:{_HIS}\s+|the\s+)?(?:hair|dress|skirt|scarf|coat|cape|veil|ribbon)s?\b)|pirouett\w*|"
                   # «turns around to face the camera» is what the writer is asked for (SING_FIRST_BEAT, SING_BODY)
                   r"(?:turns?|turning|circles?|circling) around\b(?!\s+(?:to\s+(?:face|look)|toward|towards|to\s+the\s+(?:camera|lens|viewer))))\b", re.I)
HAND_SHOTS = ("sing", "perform")
_NOT_HER = re.compile(r"\b(?:wind|breeze|gust|snow|snowflakes|leaves|petals|confetti|lights?|dust|sparks|smoke|camera|water|mist|fog|"
                      r"hair|dress|skirt|scarf|coat|cape|veil|ribbons?)\b[^.;,]{0,30}$", re.I)


def _hands_in(beat: str) -> Optional[str]:
    """The first hands' or spinning words of a beat that are the singer's (not «the wind spins…», «snow whirls…»)."""
    for m in HANDS.finditer(beat):
        w = m.group(0).lower()
        if w.startswith(("spin", "twirl", "whirl")) and (n := _NOT_HER.search(beat[:m.start()])) \
                and not re.search(r"\b(?:she|he|they|i|we)\b", n.group(0)[len(n.group(0).split()[0]):], re.I):   # «her hair flies as she spins»: hers
            continue
        return m.group(0)
    return None


def hand_problems(plan: dict, scene: dict) -> list[str]:
    """Formula 3: a clip's singing or performing scene whose beats wave, raise or fill the hands, or spin."""
    if formula(plan) < 3 or not plan.get("clip") or plan["mode"] == "none" or scene.get("shot") not in HAND_SHOTS:
        return []
    out = []
    for i, b in enumerate(x for x in scene.get("beats_en") or [] if x.strip()):
        if m := _hands_in(b):
            out.append(f"beat {i + 1}: '{m}' - in a sing or perform scene the hands stay empty and below the shoulders: "
                       "no waving, no arms raised or above the head, nothing held, no spinning; move with a sway, a turn of the "
                       "head, the shoulders, the hair in the wind or a step toward the camera")
    return out


def insert_problem(plan: dict, scene: dict) -> Optional[str]:
    """rules_v 7: a clip with someone in the cast shows them in at least two scenes of three - an insert the writer chose
    (not one fixed beforehand, shot_user) that comes right after or before another insert, or past one scene in three
    (or past the inserts fixed beforehand, when there are more of those), is sent back (2026-12-10, tests 06 and 09p:
    the singer in 5 scenes of 11, three inserts in a row at the start)."""
    if int(plan.get("rules_v") or 0) < 7 or not plan.get("clip") or plan.get("mode") == "none" or not plan.get("cast"):
        return None
    if scene.get("shot") != "insert" or scene.get("shot_user") or scene.get("source") == "user" or scene.get("locked"):
        return None
    scenes = plan.get("scenes") or []
    i = scene.get("index", 0)
    prev = scenes[i - 1] if 0 < i <= len(scenes) else None
    nxt = scenes[i + 1] if 0 <= i < len(scenes) - 1 else None
    # after any insert; before one fixed beforehand (that one stays where it is)
    if (prev and prev.get("shot") == "insert") or (nxt and nxt.get("shot") == "insert" and nxt.get("shot_user")):
        return ("two inserts in a row: show character 1 in this scene - shot \"sing\" where the voice is, else \"perform\" "
                "(at most one scene in three is an insert)")
    fixed = sum(1 for x in scenes if x.get("shot") == "insert" and x.get("shot_user"))
    mine = [x for x in scenes if x.get("shot") == "insert" and not x.get("shot_user") and x.get("source") != "user" and not x.get("locked")]
    allowed = max(0, max(fixed, len(scenes) // 3) - fixed)
    if any(x is scene for x in mine[allowed:]):
        return ("too many inserts: show character 1 in this scene - shot \"sing\" where the voice is, else \"perform\" "
                "(at most one scene in three is an insert)")
    return None


# rules_v 10 (a trial): an insert / detail shot shows objects and surroundings only. «Close-up of her high
# heels stepping on wet pavement» drew a HAND holding the shoe on the asphalt, «her hands adjust the dress strap» drew
# strangers' hands: the video model breaks anatomy in a body-part close-up. The writer is told (writer.CLIP_INSERT_V10) and
# a scene that still names a body part is sent back (insert_body_problem); what the round leaves is decided in code
# (insert_object, writer._settle_inserts).
BODY_PARTS = re.compile(r"\b(hands?|fingers?|fingertips?|thumbs?|palms?|wrists?|arms?|elbows?|shoulders?|feet|foot|toes?|ankles?|"
                        r"legs?|knees?|thighs?|lips?|mouth|eyes?|eyelashes|skin|heels?|stilettos?|"
                        # GPU trial 2026-12-12 (a clip trial): «a lock of her short, dark hair catches the light» - an
                        # insert on the heroine's hair framed her waist with no face
                        r"hair(?!\s*-?(?:clip|pin|tie|band|brush|dryer|spray))|strands? of|face|neck|cheeks?|chin|fists?|braids?|ponytail)\b", re.I)
_SHOE = re.compile(r"\b(shoes?|boots?|sneakers?|sandals?|loafers?|pumps?|slippers?)\b", re.I)
_SHOE_WORN = re.compile(r"\b(her|his|their|bare|worn|wearing)\b(?:\s+\w+){0,2}\s*$|"
                        r"^(?:\s+\w+){0,3}?\s*\b(stepp\w+|walk\w+|stomp\w+|click\w+|tapp\w+|tread\w+|strid\w+|pacing|pound\w*|on (?:her|his) feet)\b", re.I)
# an object that only has the word: «the hands of the clock», «table legs», a pair of heels dropped on the floor
_BODY_OBJECT_BEFORE = re.compile(r"\b(clock|watch|table|chair|piano|stool|bench|sofa|doll|statue|tripod|bed|desk|compass)\W*$", re.I)
_BODY_OBJECT_AFTER = re.compile(r"^\W*(?:of|on)\s+(?:the|a|an)\s+(?:\w+\s+)?(clock|watch|table|chair|piano|stool|bench|sofa|statue|tripod|bed|desk)\b", re.I)
_LEFT_BEHIND = re.compile(r"\b(dropped|abandoned|discarded|forgotten|lost|lone|empty|lying|left|kicked off)\b(?:\s+\w+){0,3}\s*$", re.I)
_LEFT_AFTER = re.compile(r"^(?:\s+\w+){0,2}?\s+(dropped|abandoned|discarded|forgotten|lost|lying|left|kicked off)\b", re.I)


def body_part_in(text: str) -> Optional[str]:
    """The first body part (or a shoe being worn) the text names - not an object that only has the word (the hands of a
    clock, a table's legs, a shoe dropped on the floor)."""
    for m in BODY_PARTS.finditer(text or ""):
        w = m.group(0).lower()
        before, after = text[:m.start()], text[m.end():]
        if _BODY_OBJECT_BEFORE.search(before[-30:]) or _BODY_OBJECT_AFTER.search(after[:40]):
            continue
        if w.startswith(("heel", "stiletto")) and (_LEFT_BEHIND.search(before[-40:]) or _LEFT_AFTER.search(after[:30])):
            continue
        return m.group(0)
    for m in _SHOE.finditer(text or ""):
        if _SHOE_WORN.search(text[max(0, m.start() - 25):m.start()]) or _SHOE_WORN.search(text[m.end():m.end() + 40]):
            return m.group(0)
    return None


def _insert_scene(scene: dict) -> bool:
    """An insert of a clip, or a detail shot of a story: a close shot of a thing, no face."""
    return scene.get("shot") == "insert" or scene.get("framing") == "detail"


def insert_body_problem(plan: dict, scene: dict) -> Optional[str]:
    """rules_v 10: the beats of an insert / detail scene name a body part (the word found), a shoe being worn or a
    person partly in frame. Scenes of the user's own words or locked are never touched. None for an older plan."""
    if int(plan.get("rules_v") or 0) < 10 or not _insert_scene(scene) or scene.get("source") == "user" or scene.get("locked"):
        return None
    beats = [b for b in scene.get("beats_en") or [] if b.strip()]
    if not (w := body_part_in(" ".join([*beats, scene.get("to_en") or ""]))):
        return None
    return (f"an insert or detail shows only objects and the surroundings, never a body part ('{w}'): the video model breaks "
            "anatomy there - show a thing instead (a neon sign in a puddle, rain on glass, a cup, the city from above, a "
            "dropped earring on the wet ground, headlights), no hands, feet, shoes being worn or lips")


# (a word of the scene's place, the insert in Russian, the insert in English): the code's last word, a thing of the place
_INSERT_OBJECTS = [
    (re.compile(r"neon|street|city|town|road|night|club|bar|avenue|alley|pavement", re.I), "Неоновая вывеска отражается в луже на мостовой",
     "A neon sign glows and reflects in a puddle on the wet pavement, ripples slowly crossing the light."),
    (re.compile(r"rain|wet|puddle|storm|drizzle", re.I), "Дождь стучит по стеклу, огни города расплываются за ним",
     "Rain runs down a window pane, the city lights blurred and glowing behind the glass."),
    (re.compile(r"sea|beach|ocean|shore|coast|lake|river|water", re.I), "Волна накатывает на песок и уходит, пена блестит на солнце",
     "A gentle wave rolls onto the sand and slides back, the foam glittering in the light."),
    (re.compile(r"forest|wood|field|meadow|garden|park|mountain|hill|trees?", re.I), "Ветер качает листья и траву, свет скользит по ним",
     "The wind sways leaves and tall grass, soft light sliding across them."),
    (re.compile(r"room|home|house|kitchen|apartment|studio|cafe|café|office|bedroom|hall", re.I), "Чашка с горячим напитком на столе у окна, пар поднимается в свете",
     "A cup of hot coffee on a table by the window, steam rising slowly in the soft light."),
]
_INSERT_DEFAULT = ("Свет медленно скользит по пустому месту, в нём плывёт пыль",
                   "Soft light moves slowly across the empty place, dust drifting through the beams.")


def insert_object(scene: dict) -> tuple[str, str]:
    """(ru, en): an object insert for a scene whose own named a body part - a thing of the scene's place (by the words of
    its place_en), else a plain light on the place."""
    place = scene.get("place_en") or ""
    for rx, ru, en in _INSERT_OBJECTS:
        if rx.search(place):
            return ru, en
    return _INSERT_DEFAULT

# rules_v 10's insert: the writer's fixing round may rewrite the English of an insert and hand the Russian back as it was -
# the board said «Снимок снизу на ноги в туфлях на каблуках» over a puddle (2026-12-11, autopilot trial). The Russian of
# an insert must not name a body part either (insert_ru_problem); what stays is replaced with the object's pair
BODY_PARTS_RU = re.compile(r"(?<![А-Яа-яЁё])(рук[аиеуо]?|руками|ладон\w*|пальц\w*|пальч\w*|ног[аиеуо]?|ногами|ножк\w*|ступн\w*|"
                           r"пят(?:к\w*|ки)|колен\w*|бедр\w*|губ[аыуе]?|губами|глаз[аау]?|глазами|запяст\w*|плеч\w*|"
                           r"волос\w*|прядь|пряд[иья]\w*|лиц[оае]|лицом|ше[яиюе]|щек\w*|щёк\w*|подбород\w*|кулак\w*|"
                           r"туфл\w*|каблук\w*|шпильк\w*|ботин\w*|сапог\w*|сапож\w*|кроссовк\w*|кед[ыа]?|босонож\w*|босиком)(?![А-Яа-яЁё])", re.I)


def insert_ru_problem(plan: dict, scene: dict) -> Optional[str]:
    """rules_v 10: an insert / detail scene whose English is clean but whose Russian still names a body part (the word)."""
    if int(plan.get("rules_v") or 0) < 10 or not _insert_scene(scene) or scene.get("source") == "user" or scene.get("locked"):
        return None
    if insert_body_problem(plan, scene) or not (m := BODY_PARTS_RU.search(scene.get("ru") or "")):
        return None
    return (f"ru still names a body part ('{m.group(0)}') that the insert does not show: ru must tell the same thing as "
            "beats_en - the object or the place only")


# rules_v 11 (2026-12-11, two GPU trials): heels in one scene, barefoot in the next; a jacket «on her shoulders» became a
# flapping cape; a brown dress instead of the blue one. One wardrobe for the whole video (writer.WARDROBE_RULE): the
# outfit has no loose or flying pieces (outfit_problem) and the beats of a scene with the hero never dress them again
# (wardrobe_problem); what the round leaves is cut from the beats in code (writer._settle_wardrobe)
_GARMENT = r"(?:jackets?|coats?|blazers?|cardigans?|hoodies?|shirts?|sweaters?|jumpers?|capes?|cloaks?|shawls?|wraps?|robes?|scarf|scarves|stoles?|ponchos?|blankets?|veils?)"
LOOSE_GARMENT = re.compile(
    r"\b(" + _GARMENT + r"\s+(?:[\w-]+\s+){0,3}?(?:over|on|around|across)\s+(?:her|his|their|one|the)\s+shoulders?"
    r"|(?:draped|slung|thrown|tossed|hanging|resting)\s+(?:loosely\s+)?(?:over|on|around|across)\s+(?:her|his|their|one|the)\s+shoulders?"
    r"|capes?|cloaks?|shawls?|ponchos?|stoles?"
    r"|(?:flapping|billowing|fluttering|flying|streaming|blowing|whipping|trailing|flowing|windblown|wind-blown)\s+(?:[\w-]+\s+){0,2}?"
    r"(?:scarf|scarves|coat|jacket|veil|fabric|cloth|cape|cloak|shawl|coattails|tails)"
    r"|(?:scarf|scarves|coat|jacket|veil|cape|cloak|shawl|coattails)\s+(?:[\w-]+\s+){0,2}?"
    r"(?:flaps?|flapping|billows?|billowing|flutters?|fluttering|flies|flying|streams?|streaming|blows?|blowing|whips?|whipping|trails?|trailing)"
    r"(?:\s+(?:in|behind)\b)?)\b", re.I)
BAREFOOT = re.compile(r"\b(barefoot(?:ed)?|bare[- ]footed|bare feet|shoeless|no shoes|without (?:her|his|their|any) shoes|"
                      r"kicks? off (?:her|his|their) shoes)\b", re.I)
BAREFOOT_ASKED = re.compile(r"(barefoot|bare feet|босик|босая|босой|босые|без обуви)", re.I)
_COLOURS = (r"(?:red|blue|light blue|pale blue|navy|green|yellow|orange|pink|purple|violet|lilac|white|black|grey|gray|brown|"
            r"beige|cream|golden|gold|silver|crimson|scarlet|burgundy|maroon|teal|turquoise|emerald|olive|khaki|ivory|tan|"
            r"coral|magenta|lavender)")
_WORN = (r"(?:dress|gown|sundress|skirt|jacket|coat|blazer|shirt|blouse|top|sweater|hoodie|trousers|pants|jeans|shorts|"
         r"heels|stilettos|shoes|boots|sneakers|trainers|sandals|loafers|pumps)")
COLOURED_GARMENT = re.compile(r"\b(" + _COLOURS + r")\s+(?:[\w-]+\s+){0,2}?(" + _WORN + r")\b", re.I)
FOOTWEAR = re.compile(r"\b(heels|stilettos|pumps|shoes|boots|sneakers|trainers|sandals|loafers|flats|slippers|flip-flops)\b", re.I)
_FOOT_FAMILY = {"heels": "heel", "stilettos": "heel", "pumps": "heel", "shoes": "", "boots": "boot", "sneakers": "sneak",
                "trainers": "sneak", "sandals": "sandal", "loafers": "loaf", "flats": "flat", "slippers": "slipper", "flip-flops": "flip"}
_FOOT_IN = {"heel": r"heel|stiletto|pump", "boot": r"boot", "sneak": r"sneaker|trainer", "sandal": r"sandal", "loaf": r"loafer",
            "flat": r"flats|ballet", "slipper": r"slipper", "flip": r"flip-flop"}


def _v11(plan: dict) -> bool:
    return int((plan or {}).get("rules_v") or 0) >= 11


def _own_outfit(c: dict) -> bool:
    """The user's own outfit (their photo, their words, a library actor): never sent back."""
    return bool(c.get("from_photo") or c.get("from_user") or c.get("from_actor"))


def outfit_problem(plan: dict) -> list[str]:
    """rules_v 11: a person's outfit with a loose or flying piece (a jacket over the shoulders, a cape, a shawl)."""
    if not _v11(plan) or plan.get("mode") == "none":
        return []
    out = []
    for i, c in enumerate(plan.get("cast") or []):
        if _own_outfit(c) or is_nonperson(c):
            continue
        if m := LOOSE_GARMENT.search(c.get("outfit_en") or ""):
            out.append(f"character {i + 1}: outfit_en has a loose or flying garment ('{m.group(0)}'): fitted clothes worn "
                       "properly - the video model turns a jacket over the shoulders, a cape or a scarf into a flapping cape")
        elif int(plan.get("rules_v") or 0) >= 12 and (c.get("outfit_en") or "").strip() and not BOTTOM.search(c["outfit_en"]):
            # night trial 2026-12-12: «a white button-down shirt and ankle boots» - each scene's model chose the legs
            # itself: black trousers in one, white shorts in the next
            out.append(f"character {i + 1}: outfit_en names no bottom: name the trousers, jeans, skirt or shorts (with "
                       "their colour), or a one-piece such as a dress or a jumpsuit - else every scene invents its own")
    return out


# what covers the legs: a bottom or a one-piece (outfit_problem, rules_v 12)
BOTTOM = re.compile(r"\b(trousers|pants|jeans|skirt|shorts|slacks|leggings|chinos|joggers|overalls|dungarees|culottes|"
                    r"dress|gown|jumpsuit|romper|playsuit|robe|kimono|sari|hanbok|qipao|cheongsam|kilt|tracksuit|suit|"
                    r"uniform|wetsuit|bodysuit|swimsuit|leotard|habit|cassock|toga)\b", re.I)


def _hero_scene(plan: dict, scene: dict) -> bool:
    """A scene the cast's people are in, written by the writer (not an insert, not the user's)."""
    return (plan.get("mode") != "none" and not nonperson_cast(plan) and not _insert_scene(scene)
            and scene.get("source") != "user" and not scene.get("locked") and not nobody(plan, scene))


def wardrobe_problem(plan: dict, scene: dict) -> Optional[str]:
    """rules_v 11: the beats of a scene with the hero dress them again - a loose or flying garment, bare feet the idea
    did not ask for, a garment of a colour or a footwear the outfit does not have."""
    if not _v11(plan) or not _hero_scene(plan, scene):
        return None
    text = " ".join([*(b for b in scene.get("beats_en") or [] if b.strip()), scene.get("to_en") or ""])
    outfits = " ".join(c.get("outfit_en") or "" for _, c in scene_cast(plan, scene))
    tail = " - the outfit is pasted into every scene by code; the beats never dress the hero again"
    if m := LOOSE_GARMENT.search(text):
        return f"no loose or flying garments ('{m.group(0)}'): one fitted outfit for the whole video" + tail
    asked = (plan.get("idea") or "") + " " + outfits
    if (m := BAREFOOT.search(text)) and not BAREFOOT_ASKED.search(asked):
        return f"the hero is not barefoot ('{m.group(0)}'): the same footwear as the outfit in every scene" + tail
    for m in COLOURED_GARMENT.finditer(text):
        if outfits and not re.search(r"\b" + re.escape(m.group(1)) + r"\b", outfits, re.I):
            return f"the outfit has no {m.group(1).lower()} {m.group(2).lower()} ('{m.group(0)}'): the same clothes as the outfit" + tail
    worn = FOOTWEAR.findall(outfits)
    for m in FOOTWEAR.finditer(text):
        fam = _FOOT_FAMILY.get(m.group(1).lower(), "")
        if worn and fam and not re.search(_FOOT_IN[fam], outfits, re.I):
            return f"the outfit's footwear is not {m.group(1).lower()} ('{m.group(0)}'): the same footwear in every scene" + tail
    return None


def wardrobe_cut(text: str, ru: bool = False) -> str:
    """The text without its sentences that dress the hero again (writer._settle_wardrobe): a loose or flying garment,
    bare feet. `ru`: the Russian of the scene (its own words)."""
    rx = WARDROBE_RU if ru else re.compile(LOOSE_GARMENT.pattern + "|" + BAREFOOT.pattern, re.I)
    parts = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    return " ".join(x for x in parts if x and not rx.search(x))


WARDROBE_RU = re.compile(r"(на плеч\w*|наброш\w*|накинут\w*|накидк\w*|плащ\w*|мантию|мантия|шал[ьи]\w*|палантин\w*|пончо|"
                         r"развева\w*|трепещ\w*|босиком|босая|босой|без обуви)", re.I)


# rules_v 11 (2026-12-11, graph trial): a singer framed from the waist up who «walks briskly toward the camera» in a 2 s
# scene: the model pulls the camera back to fit the walk and she shrinks to half her size in a second - a jump inside
# the shot that no cut detector sees (it is not a cut). A slow step, a sway, a turn of the head instead
FAST_WALK = re.compile(r"\b((?:walks?|walking|strides?|striding|marches|marching)\s+(?:[\w-]+\s+){0,1}?(?:briskly|quickly|fast|rapidly|"
                       r"hurriedly|purposefully|confidently|energetically|swiftly)|strides?|striding|hurr(?:y|ies|ying)|runs?|running|"
                       r"rush(?:es|ing)?|jogs?|jogging|sprints?|sprinting|marches|marching|dashes|dashing)\b", re.I)
ANY_WALK = re.compile(r"\b(walks?|walking|strolls?|strolling)\b", re.I)
WALK_SHORT = 3.0   # s: a scene shorter than this has no time to walk


def walk_problem(plan: dict, scene: dict) -> Optional[str]:
    """rules_v 11: a clip's "sing" scene framed medium or closer walks fast (or walks at all in a scene under WALK_SHORT)."""
    if not _v11(plan) or not _singer_clip(plan) or nonperson_cast(plan) or scene.get("shot") != "sing":
        return None
    if scene.get("framing") not in ("close", "medium_close", "medium") or scene.get("source") == "user" or scene.get("locked"):
        return None
    beats = " ".join(b for b in scene.get("beats_en") or [] if b.strip())
    m = FAST_WALK.search(beats) or (ANY_WALK.search(beats) if float(scene.get("seconds") or 9) < WALK_SHORT else None)
    if not m:
        return None
    return (f"a singer framed {scene.get('framing')} does not walk fast or, in a short scene, at all ('{m.group(0)}'): the "
            "video model pulls the camera back to fit the walk and the face shrinks - a slow step, a sway or a turn of the "
            "head instead")


def walk_calm(beat: str) -> str:
    """A singer's beat with its walk made a slow step (writer._settle_walk)."""
    out = re.sub(r"\b(?:walks?|walking|strides?|striding|marches|marching|hurr(?:y|ies|ying)|runs?|running|rush(?:es|ing)?|"
                 r"jogs?|jogging|sprints?|sprinting|dashes|dashing|strolls?|strolling)(?:\s+(?:briskly|quickly|fast|rapidly|hurriedly|"
                 r"purposefully|confidently|energetically|swiftly|slowly|steadily|calmly))?\b", "takes a slow step", beat, count=1, flags=re.I)
    return re.sub(r",?\s*with (?:a|her|his|their) (?:\w+\s+)?stride\b", "", out, flags=re.I)


# rules_v 11: a scene held on its picture said only «keep her outfit»: a frame cropped at the waist has no shoes, and a
# shot that then showed the feet got white boots, bare feet, another dress. The outfit's words go with it (outfit_hold)
def outfit_hold(plan: dict, scene: dict) -> str:
    """rules_v 11: the outfit of the people in a scene held on its picture, word for word ("" before, or nobody)."""
    if not _v11(plan) or plan.get("mode") == "none":
        return ""
    people = [(i, c) for i, c in scene_cast(plan, scene) if (c.get("outfit_en") or "").strip() and not is_nonperson(c)]
    if not people:
        return ""
    cast = plan.get("cast") or []
    rows = []
    for i, c in people:
        who = (("The heroine" if c.get("gender") == "female" else "The hero" if c.get("gender") == "male" else "The main character")
               if len(cast) == 1 else f"Character {i + 1}")
        outfit = _outfit_in_frame(c["outfit_en"], scene.get("framing"))
        if outfit:
            rows.append(f"{who} wears the same outfit in the whole shot: {_lower_first(_sentence(outfit))}")
    out = " ".join(rows)
    return looks.ungrain(out) if _v6(plan) else out


# GPU trial 2026-12-12: the footwear's words in a waist-up / close scene made LTX tilt the camera down to the feet (two
# scenes of only legs in boots, the head cut off) - the same pull frames.visible_outfit keeps out of the pictures. A scene
# framed from the waist up names the outfit without its footwear; full and wide shots keep it.
NO_FEET_FRAMINGS = ("close", "medium_close", "medium")


def _outfit_in_frame(outfit: str, framing: Optional[str]) -> str:
    """The outfit's words a scene of this framing may say: without the footwear from the waist up (sentence by sentence,
    then piece by piece as frames.visible_outfit drops shoes)."""
    if framing not in NO_FEET_FRAMINGS:
        return outfit
    from ..frames import visible_outfit   # lazy: frames imports this module
    # GPU night trial 2026-12-12: «dark khaki trousers, and scuffed, sturdy leather work boots» in a medium close-up left
    # «trousers, and scuffed.» - LTX tilted from the face down to the trousers in 3 s. A close-up drops the bottom too
    # (as its picture does), and a piece left dangling before a dropped one («and scuffed») goes with it.
    level = framing if framing in ("close", "medium_close") else "medium"
    kept = []
    for s in (x.strip().rstrip(".") for x in re.split(r"(?<=\.)\s+", outfit.strip())):
        if not s:
            continue
        pieces = [x.strip() for x in s.split(",") if x.strip()]
        shown = [visible_outfit(x, level) for x in pieces]
        changed = any(a != b for a, b in zip(pieces, shown))
        out = []
        for i, v in enumerate(shown):
            gone_next = i + 1 < len(shown) and not shown[i + 1]
            if not v or (changed and _FEET_LEFT.search(v)):
                continue
            if gone_next and _DANGLING.match(v) and len(v.split()) <= 3:   # «and scuffed» before the boots
                continue
            out.append(v)
        if out:
            out[-1] = _DANGLING.sub("", out[-1]) if len(out) > 1 else out[-1]
            kept.append(", ".join(out))
    return ". ".join(kept)


_DANGLING = re.compile(r"^(and|or|with|plus)\s+", re.I)


_FEET_LEFT = re.compile(r"\b(ankles?|heels?|laces?|laced|soles?|toes?|feet|foot|calf|calves|knee-high|platform)\b", re.I)


# rules_v 8 (2026-12-10, test 04): rules 7's «"sing" where the voice is, "perform" in the instrumental parts» next to
# «"perform": ... walking toward the camera» let the writer make walking scenes "perform" over a fully sung piece - the
# singer sang in 1 scene of 6, the rest walked with closed lips (a "perform" scene's prompt closes them). A scene sung
# through most of the shot (song.singing's «through most of the shot») is "sing" unless it is an insert.
SING_STRONG = 0.6
PERFORMER_SHOTS = ("sing", "perform")
SING_FRAMINGS = ("close", "medium")   # the face big enough for the lips (CLIP_RULES' "sing")
SING_FRAMINGS_V9 = ("close", "medium_close", "medium")   # rules_v 9: the seven sizes, the chest-up one between


def sing_framings(plan: dict) -> tuple[str, ...]:
    """The framings a singing scene may have: close or medium; from rules_v 9 the medium close-up too."""
    return SING_FRAMINGS_V9 if int((plan or {}).get("rules_v") or 0) >= 9 else SING_FRAMINGS


def _writers(scene: dict) -> bool:
    """The writer chose this scene's shot (not fixed beforehand, not the user's)."""
    return not (scene.get("shot_user") or scene.get("source") == "user" or scene.get("locked"))


def _singer_clip(plan: dict) -> bool:
    return _v8(plan) and bool(plan.get("clip")) and plan.get("mode") != "none" and bool(plan.get("cast"))


def sing_problem(plan: dict, scene: dict) -> Optional[str]:
    """rules_v 8: a "perform" scene the voice sings through (voice >= SING_STRONG, words sung in it) - the singer would
    walk or dance with closed lips over her own words. A cast that is not a person sings in its own way: not asked."""
    if not _singer_clip(plan) or nonperson_cast(plan) or scene.get("shot") != "perform" or not _writers(scene):
        return None
    if float(scene.get("voice") or 0) < SING_STRONG or not any((x.get("text") or "").strip() for x in scene.get("sung") or []):
        return None
    return ("the voice sings through this scene: make it shot \"sing\" - character 1 sings the words, the lips moving "
            "with them, the face clear (framing close or medium); walking or dancing while singing is still \"sing\"")


def _performers_around(plan: dict, scene: dict) -> tuple[Optional[dict], Optional[dict]]:
    """The scenes of the singer before and after this one (inserts between them skipped)."""
    scenes = plan.get("scenes") or []
    i = scene.get("index", 0)
    prev = next((x for x in reversed(scenes[:i]) if x.get("shot") in PERFORMER_SHOTS), None)
    nxt = next((x for x in scenes[i + 1:] if x.get("shot") in PERFORMER_SHOTS), None)
    return prev, nxt


def framing_problem(plan: dict, scene: dict) -> Optional[str]:
    """rules_v 8: two scenes of the singer in a row (inserts between them don't count) with the same framing - test 04's
    clip was one medium-wide walking shot after another. Only a new scene (a continuation keeps its source's framing)."""
    if not _singer_clip(plan) or scene.get("shot") not in PERFORMER_SHOTS or scene.get("kind") != "new" or not _writers(scene):
        return None
    prev, _ = _performers_around(plan, scene)
    if prev is None or not scene.get("framing") or prev.get("framing") != scene.get("framing"):
        return None
    return (f"the same framing as scene {prev['index'] + 1} before it ('{scene['framing']}'): the singer's scenes in a row "
            "change the framing - a close-up after a medium shot, a medium or wide shot after a close-up - and the angle "
            "(low angle, from the side, eye level) or the spot of the place")


def other_framing(plan: dict, scene: dict) -> str:
    """A framing for a scene of the singer that differs from the singer's scenes around it: a close or medium one for
    "sing", any for "perform" (wide first). The scene's own when nothing else fits."""
    prev, nxt = _performers_around(plan, scene)
    order = sing_framings(plan) if scene.get("shot") == "sing" else ("wide", "medium", "close")
    around = [x.get("framing") for x in (prev, nxt) if x is not None]
    for f in order:
        if f not in around:
            return f
    return next((f for f in order if f != (prev or {}).get("framing")), scene.get("framing") or order[0])


def _words(s: str) -> int:
    return len(re.findall(r"[A-Za-z']+", s or ""))


GENDER_WORDS = {
    "female": re.compile(r"\b(she|her|hers|herself|woman|girl|lady|daughter|mother|wife|sister)\b", re.I),
    "male": re.compile(r"\b(he|him|his|himself|man|guy|son|father|dad|husband|brother)\b", re.I),
}


def _absent_mentioned(plan: dict, scene: dict, text: str) -> int:
    """With several people: a character left out of the scene whose gender no one present shares, yet the beats speak
    of a person of that gender - the look is missing from the prompt, so that person won't be drawn. Its number or 0."""
    cast = plan.get("cast") or []
    present = {i for i, _ in scene_cast(plan, scene)}
    present_genders = {cast[i].get("gender") for i in present}
    for i, c in enumerate(cast):
        g = c.get("gender")
        if i not in present and g in GENDER_WORDS and g not in present_genders and GENDER_WORDS[g].search(text):
            return i + 1
    return 0


# no pronouns or female/male: an animal's beats say «he flicks his tail», and an animal may keep its sex
HUMAN = re.compile(r"\b(woman|women|man|men|girl|girls|boy|boys|lady|ladies|guy|guys|person|people|singer|human|humans|"
                   r"freckles|sunglasses|lipstick|makeup|dress|skirt|blouse)\b", re.I)


def nonperson_cast(plan: dict) -> bool:
    """A cast with entries and none of them a person (rules_v 4's kinds): a robot's, an animal's or a creature's video."""
    cast = plan.get("cast") or []
    return bool(cast) and plan.get("mode") in ("one", "several") and all(is_nonperson(c) for c in cast)


def nonperson_singer(plan: dict, scene: dict) -> bool:
    """rules_v 5: every voice of the scene's lines belongs to an animal, a robot or a creature - it has no lips to sing
    with (no voice, no closed lips, no lips check; its frame is its own first beat)."""
    cast = plan.get("cast") or []
    who = {ln["who"] for ln in lines_of(plan, scene)} or {i + 1 for i, _ in scene_cast(plan, scene)}
    return _v5(plan) and bool(cast) and all(1 <= w <= len(cast) and is_nonperson(cast[w - 1]) for w in who)


def human_in_nonperson_cast(plan: dict, text: str) -> Optional[str]:
    """rules_v 5: the text brings a person into a video whose cast has none (the word found) - the writer took a song's
    words literally and turned the singing robot into a woman. None for an older plan."""
    if int(plan.get("rules_v") or 0) < 5 or not nonperson_cast(plan):
        return None
    m = HUMAN.search(text)
    return m.group(0) if m else None


def _other_gender(plan: dict, text: str) -> Optional[tuple[str, str]]:
    """One hero: the beats speak of a person of a gender the hero is not (a man in a heroine's video) - someone the
    writer made up. (the gender's word, the word found) or None."""
    have = {c.get("gender") for c in plan.get("cast") or []}
    for g, rx in GENDER_WORDS.items():
        if g not in have and "other" not in have and (m := rx.search(text)):
            return ("a woman" if g == "female" else "a man"), m.group(0)
    return None


def scene_problems(plan: dict, scene: dict) -> list[str]:
    """English problems, said so the writer can fix them (they are sent back to it as they are)."""
    out = []
    beats = [b for b in scene.get("beats_en") or [] if b.strip()]
    en = " ".join([*beats, scene.get("place_en", ""), scene.get("to_en", ""), scene.get("sound_en", "")])
    if CYRILLIC.search(en):
        out.append("the English fields contain Cyrillic: write them in English only")
    if not 1 <= len(beats) <= 3:
        out.append(f"beats_en must have 1 to 3 beats, it has {len(beats)}")
    for i, b in enumerate(beats):
        w = _words(b)
        if not BEAT_WORDS[0] <= w <= BEAT_WORDS[1]:
            out.append(f"beat {i + 1} has {w} words, keep each beat {BEAT_WORDS[0]}-{BEAT_WORDS[1]} words")
        if SEQUENCE.search(b):
            out.append(f"beat {i + 1} chains several actions ('{SEQUENCE.search(b).group(0)}'): one action per beat")
        if (m := VAGUE_WALK.search(b)) and not CAMERA_DIRECTION.search(b):
            out.append(f"beat {i + 1}: '{m.group(0)}' has no direction to the camera - say 'toward the camera' or "
                       "'away from the camera, seen from behind' (otherwise people walk backward)")
    toward = [i + 1 for i, b in enumerate(beats) if TOWARD.search(b)]
    away = [i + 1 for i, b in enumerate(beats) if AWAY.search(b)]
    if toward and away:
        out.append(f"beats {toward[0]} and {away[0]} walk toward the camera and away from it in one scene: "
                   "keep one direction (a turn around between them looks like walking backward)")
    if scene["kind"] == "continue" and (m := NEW_PLACE.search(" ".join(beats + [scene.get("to_en", "")]))):
        out.append(f"a continuation stays in the same place and moment - no new location ('{m.group(0)}')")
    if scene["kind"] == "new" and plan["mode"] != "none" and _words(scene.get("place_en", "")) < 4:
        out.append("a new scene needs place_en: one sentence about the place")
    if scene["kind"] == "new" and plan["mode"] == "several" and not scene.get("who"):
        out.append("a new scene needs who: the numbers of the characters in it")
    if plan["mode"] != "none" and (m := INVENTED.search(" ".join(beats))):
        out.append(f"only the cast is in the video: no other people ('{m.group(0)}') - the model would draw a random face")
    if (h := human_in_nonperson_cast(plan, " ".join([*beats, scene.get("place_en", ""), scene.get("to_en", "")]))):
        out.append(f"the cast has no person, but the scene shows one ('{h}'): the character is the cast's {kind_of(plan['cast'][0])}, "
                   "the sung words are only a mood - no human, no human body or clothes in any scene")
    if plan["mode"] == "one" and (g := _other_gender(plan, " ".join(beats))):
        out.append(f"the only character is not {g[0]} ('{g[1]}'): no other person in the video")
    if plan["mode"] == "several" and (missing := _absent_mentioned(plan, scene, " ".join(beats))):
        out.append(f"the beats show character {missing} ('{GENDER_WORDS[(plan.get('cast') or [])[missing - 1].get('gender')].search(' '.join(beats)).group(0)}'), "
                   f"but who does not list them: add {missing} to who or leave them out of the beats")
    if m := TEXT_IN_FRAME.search(en):
        out.append(f"no text, signs or writing in the frame ('{m.group(0)}')")
    if plan["mode"] != "none" and (m := OUTFIT_CHANGE.search(STRIP_LIGHT.sub("lighting", en))):
        out.append(f"the outfit never changes ('{m.group(0)}')")
    if plan["mode"] == "none" and (m := PEOPLE.search(en)):
        out.append(f"no people at all in this video ('{m.group(0)}')")
    if plan["mode"] == "none" and _words(scene.get("to_en", "")) < 3:
        out.append("to_en must say in a few words what the frame shows at the end of the scene")
    if m := MINOR.search(en):
        out.append(f"only adults ('{m.group(0)}')")
    out += hand_problems(plan, scene)
    if p := insert_problem(plan, scene):
        out.append(p)
    if p := insert_body_problem(plan, scene):
        out.append(p)
    if p := insert_ru_problem(plan, scene):
        out.append(p)
    if p := wardrobe_problem(plan, scene):
        out.append(p)
    if p := walk_problem(plan, scene):
        out.append(p)
    if p := sing_problem(plan, scene):
        out.append(p)
    if p := framing_problem(plan, scene):
        out.append(p)
    ru, lang = scene.get("ru", ""), plan_lang_name(plan)   # ru: the scene told in the video's language (i18n.plan_lang)
    short = len(ru.strip()) < 12 if lang in ("Chinese", "Japanese", "Korean") else len(ru.split()) < 5
    script = bool(CYRILLIC.search(ru)) == (lang in CYRILLIC_LANGS)   # written in the alphabet of its language
    if PLACEHOLDER_RU.match(ru) or short or not script:
        out.append(f"ru must tell the user in {lang}, in 1-2 sentences, what happens in the scene (not 'Scene N')")
    return out


def line_problems(plan: dict, scene: dict) -> list[str]:
    """The spoken lines are the user's (or «Придумать реплики»): their problems are shown, never sent to the writer's
    fixing round, which does not write lines."""
    out = []
    lines = lines_of(plan, scene)
    words = sum(len(ln["text"].split()) for ln in lines if not (plan.get("clip") and ln["how"] == "sing"))   # a clip's sung line is as long as it is sung
    from .grid import seconds_of
    secs = round(seconds_of(scene)) if plan.get("scene_seconds") else SCENE_SECONDS   # a 10 s grid's scene holds twice as many
    limit = round(LINE_WORDS * secs / SCENE_SECONDS)
    if words > limit:
        out.append(f"the spoken lines have {words} words: about {limit} fit in a {secs} s scene")
    if plan["mode"] == "several":
        present = {i + 1 for i, _ in scene_cast(plan, scene)}
        for ln in lines:
            if ln["who"] not in present:
                out.append(f"a line of character {ln['who']}, who is not in the scene")
    return out


def style_problems(plan: dict) -> list[str]:
    w = _words(plan.get("style_en", ""))
    hint = "light, lens, colour; no film grain, no \"shot on film\" words" if _v6(plan) else "light, lens, colour, grain"
    return [] if 12 <= w <= 50 else [f"style_en has {w} words: write 15-40 words about the look (realism or genre, {hint})"]


def cast_problems(plan: dict) -> list[str]:
    if plan["mode"] == "none":
        return [] if _words(plan.get("world", {}).get("en", "")) >= 8 else ["world.en must describe the place and look in a sentence or two"]
    out = []
    for i, c in enumerate(plan.get("cast") or []):
        if c.get("from_photo") or (c.get("from_actor") and (c.get("en") or "").strip()):   # a library actor's look is theirs
            continue
        if _words(c.get("en", "")) < 15:
            out.append(f"character {i + 1}: describe the look in more detail ("
                       + ({"animal": "species, size, fur colour and pattern, eyes, marks", "robot": "shape, materials, colours, lights, wear",
                          "creature": "body, skin or fur, colours, eyes, distinctive features"}.get(kind_of(c), "build, skin, face, eyes, hair")) + ")")
        if m := CLOTHING.search(c.get("en", "")):
            out.append(f"character {i + 1}: en is the body and face only, clothing goes to outfit_en ('{m.group(0)}')")
        if (m := MINOR.search(c.get("en", ""))) and not is_nonperson(c):   # a kitten, a baby bird: not a minor
            out.append(f"character {i + 1}: only adults ('{m.group(0)}')")
    return out + outfit_problem(plan)


NOUN = {"female": "woman", "male": "man", "other": "person"}
_GENDER_WORD = re.compile(r"^([\w,-]+\s+){0,5}(woman|man|person|lady|guy|female|male)\b", re.I)


def fix_cast(plan: dict) -> None:
    """Fixed parts of the formula, not filters: "a <age>-year-old <woman / man>" at the start of every description,
    the age 21 or more; a "wearing ..." clause that slipped into the look is cut (the outfit has its own field)."""
    for c in plan.get("cast") or []:
        if c.get("from_actor"):   # a library actor's look stays word for word (actors.cast_member)
            continue
        if is_nonperson(c):   # no age, no «woman with»: the species / the kind of machine is in the look; only a «wearing» clause is cut
            c["age"] = 0
            c["en"] = re.sub(r",?\s*(?<![a-z])(wearing|dressed in|clad in)(?![a-z])[^.]*", "", c.get("en", ""), flags=re.I).strip()
            continue
        c["age"] = max(MIN_AGE, int(c.get("age") or MIN_AGE))
        en = c.get("en", "")
        if not c.get("from_photo"):
            en = re.sub(r",?\s*(?<![a-z])(wearing|dressed in|clad in)(?![a-z])[^.]*", "", en, flags=re.I)
        # every age at the start, in digits or words: "a 24-year-old twenty-four-year-old female" was seen (2026-10-22)
        en = re.sub(r"^\s*(an?|the)?\s*((\d+|[a-z]+(-[a-z]+)?)[- ]year[- ]old,?\s*)*", "", en, flags=re.I)
        en = re.sub(r"\s+in (her|his|their) (early |mid-?|late )?\d0s(?![a-z])", "", en, flags=re.I)   # the number says it
        en = re.sub(r"^(young|adult)\s+", "", en.strip(), flags=re.I)
        # a name or role in front, «Singer - lean build», also once made into «woman with singer - lean build» (2026-10-29)
        en = re.sub(r"^((?:woman|man|person)\s+with\s+)?[a-z]+\s+[-–—:]\s+", r"\1", en, flags=re.I)
        if not _GENDER_WORD.match(en):   # "Slim build, fair skin..." -> "woman with slim build, fair skin..."
            noun = NOUN.get(c.get("gender"), "person")
            en = f"{noun} with {_lower_first(en)}" if en else noun
        c["en"] = f"a {c['age']}-year-old {_lower_first(en)}"


# The problems are written for the writer (English, sent back to it as they are); the user reads them in the interface's language.
_RU = [
    (r"^the English fields contain Cyrillic", "В английском промте есть русские буквы",
     "The English prompt has Russian letters"),
    (r"^beats_en must have 1 to 3 beats, it has (\d+)", r"Нужно 1–3 действия, а их \1",
     r"1–3 actions are needed, there are \1"),
    (r"^beat (\d+) has (\d+) words", r"Действие \1: \2 слов — слишком коротко или длинно",
     r"Action \1: \2 words, too short or too long"),
    (r"^beat (\d+) chains several actions \('(.+)'\)", r"Действие \1 — это несколько действий подряд («\2»)",
     r"Action \1 is several actions in a row («\2»)"),
    (r"^a continuation stays in the same place.*\('(.+)'\)", r"Продолжение уходит в другое место («\1») — H3 сделает склейку",
     r"The continuation goes to another place («\1»): H3 will make a cut"),
    (r"^a new scene needs place_en", "У новой сцены не описано место",
     "The new scene's place is not described"),
    (r"^a new scene needs who", "Не сказано, кто в сцене",
     "It is not said who is in the scene"),
    (r"^beat (\d+): '(.+?)' has no direction to the camera", r"Действие \1: «\2» без направления к камере — люди могут пойти назад",
     r"Action \1: «\2» has no direction to the camera, people may walk backwards"),
    (r"^beat (\d+): '(.+?)' - in a sing or perform scene the hands", r"Действие \1: «\2» — у поющей и танцующей героини руки "
     "пустые и ниже плеч: без взмахов, без рук над головой, без предметов в руках, без кружения (руки и предмет поплывут)",
     r"Action \1: «\2» — a singing or performing heroine keeps her hands empty and below the shoulders: no waving, no "
     "arms above the head, nothing in the hands, no spinning (the hands and the thing will smear)"),
    (r"^two inserts in a row: show character 1", "Две вставки подряд — здесь лучше показать исполнителя (не больше одной вставки на три сцены)",
     "Two inserts in a row: better show the performer here (at most one insert in three scenes)"),
    (r"^an insert or detail shows only objects.*\('(.+?)'\)", r"Во вставке или детали есть часть тела («\1») — видеомодель ломает анатомию: "
     "покажите предмет или место (вывеска в луже, дождь на стекле, чашка, город сверху)",
     r"The insert or detail names a body part («\1»): the video model breaks anatomy - show an object or the place "
     "(a sign in a puddle, rain on glass, a cup, the city from above)"),
    (r"^ru still names a body part \('(.+?)'\)", r"Русский текст вставки ещё называет часть тела («\1»), а в кадре её нет: "
     "опишите тот же предмет или место, что и в английском", r"The insert's text still names a body part («\1») the shot does not show: "
     "tell the same object or place as the English"),
    (r"^character (\d+): outfit_en has a loose or flying garment \('(.+?)'\)", r"Персонаж \1: в одежде свободная или летящая вещь («\2») — "
     "видеомодель превращает её в развевающийся плащ: нужна облегающая одежда, надетая как следует",
     r"Character \1: the outfit has a loose or flying piece («\2») - the video model turns it into a flapping cape: fitted clothes, worn properly"),
    (r"^no loose or flying garments \('(.+?)'\)", r"Свободная или летящая одежда («\1»): одна облегающая одежда на весь ролик",
     r"A loose or flying garment («\1»): one fitted outfit for the whole video"),
    (r"^the hero is not barefoot \('(.+?)'\)", r"Герой не босиком («\1»): во всех сценах та же обувь, что в образе",
     r"The hero is not barefoot («\1»): the same footwear as the outfit in every scene"),
    (r"^the outfit has no .+? \('(.+?)'\)", r"В образе нет такой вещи («\1»): во всех сценах та же одежда",
     r"The outfit has no such piece («\1»): the same clothes in every scene"),
    (r"^the outfit's footwear is not .+? \('(.+?)'\)", r"Обувь не та, что в образе («\1»): во всех сценах та же обувь",
     r"Not the outfit's footwear («\1»): the same footwear in every scene"),
    (r"^a singer framed \w+ does not walk fast.*?\('(.+?)'\)", r"Поющая героиня крупно не идёт быстро («\1»): модель отъезжает камерой "
     "и лицо резко уменьшается — лучше медленный шаг, покачивание, поворот головы",
     r"A singer close up does not walk fast («\1»): the model pulls the camera back and the face shrinks - a slow step, a sway, a turn of the head"),
    (r"^too many inserts: show character 1", "Слишком много вставок — здесь лучше показать исполнителя (не больше одной вставки на три сцены)",
     "Too many inserts: better show the performer here (at most one insert in three scenes)"),
    (r"^the voice sings through this scene: make it shot \"sing\"", "Здесь звучит голос, а в кадре не поют — сделайте сцену "
     "«поёт»: исполнитель поёт слова, губы двигаются (можно на ходу или в танце)",
     "The voice is heard here, but nobody sings in the frame: make the scene «sings»: the performer sings the words, the "
     "lips move (walking or dancing is fine)"),
    (r"^the same framing as scene (\d+) before it", r"Тот же план, что в сцене \1 перед ней — смените план, ракурс или "
     r"место, чтобы сцены исполнителя не были одинаковыми",
     r"The same framing as scene \1 before it: change the framing, the angle or the spot so the performer's scenes don't "
     r"look alike"),
    (r"^beats (\d+) and (\d+) walk toward the camera and away", r"Действия \1 и \2: к камере и от камеры в одной сцене — получится ходьба назад",
     r"Actions \1 and \2: toward the camera and away in one scene, that gives walking backwards"),
    (r"^the beats show character (\d+) \('(.+?)'\)", r"В действиях есть герой \1 («\2»), а в составе сцены его нет — его не будет в кадре",
     r"The actions have hero \1 («\2»), but the scene's cast does not: they won't be in the frame"),
    (r"^only the cast is in the video: no other people \('(.+?)'\)", r"В сцене чужие люди («\1») — их нет среди героев, модель нарисует случайные лица",
     r"Strangers in the scene («\1»): they are not among the heroes, the model will draw random faces"),
    (r"^the only character is not (a woman|a man) \('(.+?)'\)", r"В действиях кто-то другой («\2»), а герой в ролике один — модель нарисует случайного человека",
     r"Someone else in the actions («\2»), but the video has one hero: the model will draw a random person"),
    (r"^no text, signs or writing in the frame \('(.+)'\)", r"В кадре будет текст или надпись («\1»)",
     r"There will be text or writing in the frame («\1»)"),
    (r"^the outfit never changes \('(.+)'\)", r"Одежда меняется («\1»)",
     r"The outfit changes («\1»)"),
    (r"^no people at all in this video \('(.+)'\)", r"В ролике без людей появился человек («\1»)",
     r"A person appeared in a video without people («\1»)"),
    (r"^to_en must say", "Не сказано, чем заканчивается сцена — следующей не с чего начаться",
     "It is not said how the scene ends: the next one has nothing to start from"),
    (r"^only adults \('(.+)'\)", r"Только взрослые («\1»)",
     r"Adults only («\1»)"),
    (r"^ru must tell the user", "Нет описания сцены по-русски",
     "The scene has no description in your language"),
    (r"^the spoken lines have (\d+) words: about (\d+) fit in a (\d+) s scene", r"Реплики: \1 слов — в сцену \3 с помещается около \2, сократите",
     r"Spoken lines: \1 words, about \2 fit in a \3 s scene, shorten them"),
    (r"^a line of character (\d+), who is not in the scene", r"Реплика героя \1, а его нет в сцене — отметьте его в «Кто в сцене»",
     r"A line of hero \1, who is not in the scene: tick them in «Who is in the scene»"),
    (r"^the prompt is empty", "Промт пуст — напишите его сами",
     "The prompt is empty: write it yourself"),
    (r"^the scene starts from a photo the writer has not seen", "Сцена начинается с фото, но сценарист его не видел — "
     "текст про другое место и позу, H3 уйдёт от фото к нему. Нажмите «Переписать под фото»",
     "The scene starts from a photo the writer has not seen: the text is about another place and pose, H3 will drift from the photo to it. Press «Rewrite for the photo»"),
    (r"^style_en has (\d+) words", r"Стиль ролика описан слишком коротко или длинно (\1 слов)",
     r"The video's style is described too briefly or too long (\1 words)"),
    (r"^world\.en must describe", "Мир описан слишком коротко",
     "The world is described too briefly"),
    (r"^character (\d+): describe the look in more detail", r"Герой \1: внешность описана слишком коротко — лицо может меняться",
     r"Hero \1: the look is described too briefly, the face may change"),
    (r"^character (\d+): en is the body and face only.*\('(.+)'\)", r"Герой \1: одежда попала в описание внешности («\2»)",
     r"Hero \1: the outfit got into the look («\2»)"),
    (r"^character (\d+): only adults \('(.+)'\)", r"Герой \1: только взрослые («\2»)",
     r"Hero \1: adults only («\2»)"),
]


def problem_ru(text: str) -> str:
    for pat, ru, en in _RU:
        if re.search(pat, text):
            return re.sub(pat + r".*$", L(ru, en), text, count=1)
    return text
