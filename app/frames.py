"""«Кадр сцены»: a new scene's start frame drawn by FLUX.2 Klein from the photos of the people
in it (picture.edit) - the hero with the face from their photo in the scene's own place, framing and first action. The
picture becomes the scene's start photo (it is shot i2v from it, like «Начать с фото»), and `start_en` says what is on
it, so the writer needn't look. The face on the frame is checked against the photo (SFace); below the aim of its
framing (FACE_AIM) another seed is tried, the best of them stays and the scene is told when none passed FACE_MIN. One model load for a batch of scenes.
A scene in a place with a picture («Места», places.py) gets it as the last reference: the same set on every scene of
that place, from the scene's own camera.
"""
from __future__ import annotations

import random
import re
import time
from pathlib import Path
from typing import Optional

from . import checks, config, i18n, items as items_lib, jobs, looks, photo_extend, picture, places, projects, render
from .engine.comfy import EngineError
from .planner import check, prompts

# config.FRAME_FACE_MIN: SFace cosine frame ↔ photo below this - not her (a wide shot's small face scores ~0.3 while hers);
# config.FRAME_TRIES: seeds tried for a face that doesn't pass («Настройки» → FLUX.2 Klein → Параметры)
SEED_STEP = 7919
# how big the person is on the frame: the action («she stands amidst the leaves») made a close-up scene's frame a
# full figure with a small face that FLUX.2 Klein drew less like her (2026-10-29)
FRAMES = {"close": "Close-up: head and shoulders fill the frame, the face large, sharp and in full view",
          "medium": "Medium shot: from the waist up, the face clear", "wide": "Wide shot: the whole figure in the place",
          # the seven sizes (2026-12-11, prompts.FRAMING): the chest-up one, head to toe, the figure small, a detail
          "extreme_wide": "Extreme wide shot: the place fills the frame, the figure small and far in it",
          "full": "Full shot: the whole figure from head to feet, filling the height of the frame",
          "medium_close": "Medium close-up: from the chest up, the face large and clear",
          "detail": "Extreme close-up detail"}
# the face the tries aim for: a close or medium frame takes more seeds while its face is only somewhat like hers
# (0.55 read as another actress), the best stays; FRAME_FACE_MIN still says what is a miss
FACE_AIM = {"close": 0.65, "medium": 0.6, "wide": 0.4, "medium_close": 0.62, "full": 0.45, "extreme_wide": 0.0, "detail": 0.0}
# the sizes that crop above the waist: no prop held below, no hands below the shoulders, no bottom
TIGHT = ("close", "medium_close")
# the sizes where a frame's face is not judged (FACE_AIM 0): too small, or only hands
UNJUDGED = ("extreme_wide", "detail")
# GPU test 2026-12-11: every frame after «Развернуть в сцены» came out full length although its prompt said «Medium shot» /
# «Close-up» - the framing was one clause near the end, after the outfit word for word with its shoes («black heels») and
# the shoes' picture, which FLUX.2 Klein shows by drawing the whole figure. Now the shot is said first, where the frame
# ends is said after the action, and what that frame cannot show (shoes, the legs) is left out of the words and pictures.
FRAME_LEAD = {"close": "A tight close-up portrait: the face fills the upper half of the frame, cropped just below the shoulders.",
              "medium": "A medium shot cropped at the waist: the head near the top of the frame, nothing below the waist.",
              "wide": "A wide shot, the whole figure in the place.",
              "extreme_wide": "An extreme wide establishing shot: the place fills the frame, the person small and far away in it.",
              "full": "A full-length shot: the whole figure from head to feet, filling the height of the frame.",
              "medium_close": "A medium close-up cropped at the chest: the head and shoulders large in the frame, nothing below the chest.",
              "detail": "An extreme close-up detail shot: one small detail fills the whole frame."}
FRAME_CUT = {"close": "The frame ends just below the shoulders; the body below the chest, the legs and the feet are out of the picture.",
             "medium": "The frame ends at the waist; the legs and the feet are out of the picture.", "wide": "",
             "extreme_wide": "", "full": "The head and the feet are both inside the frame.",
             "medium_close": "The frame ends at the chest; the waist, the legs and the feet are out of the picture.",
             "detail": "Only this detail is in the picture, large and sharp; the rest of the person is out of the frame."}
# a close-up of a detail named in an older plan's insert (bare feet, hands on the rail): the detail fills the frame, not the
# face. Since rules_v 10 the writer makes inserts of objects only (prompts.insert_body_problem) - body parts break anatomy
DETAIL = re.compile(r"\b(feet|foot|toes|ankles?|legs?|knees?|hands?|fingers?|palms?|wrists?|shoes|heels|boots|sneakers|sandals)\b", re.I)
FACE_WORDS = re.compile(r"\b(face|eyes?|lips|mouth|smiles?|smiling|gaze|looks?|looking|sings?|singing|head|cheeks?)\b", re.I)
FRAME_DETAIL = "Close-up detail shot: only {what} fill the frame, seen up close; the face is out of the picture"
DETAIL_CUT = "Only this detail is in the picture, large and sharp; no face, no full figure."
# «Деталь» (the user's size): a true macro, not a close-up of a hand (GPU test 2026-12-11: the hero's photos as
# references drew him, and «his fingers hold tweezers over a watch» came out as a hand). The object of the moment fills
# the frame, shot from a few centimetres, no person's pictures given; at most a fingertip or a tool's tip at the edge.
MACRO_LEAD = ("A macro photograph taken with a macro lens a few centimetres away: {what} fills the entire frame from edge to "
              "edge, extreme close focus, razor-sharp fine texture and tiny details, the background a soft blur.")
MACRO_CUT = ("No face, no head, no body and no person in the picture; at most a fingertip or the tip of a tool at the very "
             "edge of the frame.")
# where the object of a detail's action is: the words after its last «over / on / into ...» («over the open movement of
# a brass pocket watch»), else after its verb («opens its petals»)
_OBJ_AT = re.compile(r"\b(?:over|on|onto|into|inside|in|at|across|against|under)\s+((?:the|a|an|his|her|their|its)\s+[^,.;]+)", re.I)
_POSS = re.compile(r"\b(his|her|their)\b", re.I)
# what a person's verb acts on: «She places a red ribbon on the table» -> «a red ribbon»
_OBJ_DIRECT = re.compile(r"^(?:he|she|they|(?:his|her|their)\s+[\w-]+)\s+(?:slowly\s+|gently\s+|carefully\s+)?[a-z]+s?\s+"
                         r"((?:the|a|an|his|her|their)\s+[^,.;]+?)(?=\s+(?:to|with|and|over|on|onto|into|in|at|from|toward|towards)\b|[,.;]|$)", re.I)
# a sentence whose subject is a thing: «A large white flower» before its verb
_THING_FIRST = re.compile(r"^((?:a|an|the)\s+(?:[\w-]+\s+){0,4}?[\w-]+?)\s+(?:slowly\s+|gently\s+|softly\s+|quietly\s+)?[a-z]+s\b", re.I)
# the outfit's pieces a frame does not show: shoes below the waist, the bottom too in a close-up
_SHOES = r"heels|shoes|boots|sneakers|trainers|sandals|loafers|pumps|\bflats\b|stilettos|slippers|socks"
_HIDDEN = {"close": re.compile(_SHOES + r"|stockings|tights|trousers|jeans|skirt|shorts|pants|leggings|slacks", re.I),
           "medium": re.compile(_SHOES, re.I)}
_HIDDEN["medium_close"] = _HIDDEN["close"]
# the items a frame does not show (items.KINDS): shoes below the waist, a bottom too in a close-up
HIDDEN_KINDS = {"close": {"shoes", "bottom"}, "medium": {"shoes"}, "wide": set(), "medium_close": {"shoes", "bottom"}}


def visible_outfit(outfit: str, shot: str) -> str:
    """The outfit without the pieces a frame of this `shot` does not show (close / medium: no shoes; a close-up no bottom
    either, and nothing carried in the hands below the shoulders), a piece by comma."""
    rx = _HIDDEN.get(shot)
    if not rx or not outfit:
        return outfit or ""
    out = []
    for p in (x.strip() for x in outfit.split(",")):
        if shot in TIGHT and prompts.CARRY_VERB.search(p):   # a bouquet held at the waist made the close-up a medium shot
            continue
        if p and rx.search(p) and not prompts.CARRY_VERB.search(p):   # «a thin choker and black heels»: the choker stays
            p = " and ".join(x for x in re.split(r"\s+and\s+", p) if not rx.search(x)).strip()
        if p:
            out.append(p)
    return ", ".join(out)


def visible_items(things: list[dict], shot: str, s: Optional[dict] = None) -> list[dict]:
    """The items a frame of this `shot` shows: no shoes in a medium shot or a close-up, no bottom in a close-up - and in a
    close-up no prop the scene `s` does not name (the hero's own, held below the frame)."""
    hide = HIDDEN_KINDS.get(shot) or set()
    return [x for x in things or [] if x.get("kind") not in hide
            and not (shot in TIGHT and (x.get("group") or items_lib.GROUP.get(x.get("kind"))) == "props" and not (s and items_lib.mentions(x, s)))]


def frame_view(plan: dict, s: dict, names: list[str], shot: Optional[str] = None) -> str:
    """What a hero's frame shows: its framing (close, medium, wide - first_moment's) or "detail" (a close-up of feet or
    hands): visible_items hides the pieces it does not show."""
    sh, action = first_moment(plan, s, names, shot)
    return "detail" if detail_of(sh, action) else sh


def detail_of(shot: str, action: Optional[str]) -> Optional[str]:
    """A close-up whose action is about a detail of the body (feet, hands) and not the face: those words («bare feet»),
    else None. A «detail» shot (the user's size) needs no face-free action: any body word of it is the detail."""
    if shot not in ("close", "detail") or not action or (shot == "close" and FACE_WORDS.search(action)):
        return None
    m = DETAIL.search(action)
    return m.group(1).lower() if m else None
PREFIX = "frame_"     # our frames in the project folder: frame_<scene id>_<seed>.png
ORDINALS = ("first", "second", "third")
# A singing scene is shot from its frame, and LTX sings surely only from a face to the camera with the mouth open;
# the first beat drew profiles and «head thrown back, eyes closed» (a test clip's scene: SFace 0.17, the lips not
# judged). Its frame: facing the camera, singing, no wider than medium.
SING_ACTION = ("{who} sings toward the camera, mouth open mid-word, eyes open, {pos} face turned to the camera; "
               "{pos} hands are empty and relaxed below {pos} shoulders, there is no microphone anywhere")
# rules_v 3 (writer.RULES_V): «mouth open mid-word» drew a grimace on the stills; the lips only part, as on a soft word
SING_CALM = ("{who} sings softly toward the camera, the lips slightly parted as on a word, a calm relaxed face, eyes open, {pos} face "
             "turned to the camera; {pos} hands are empty and relaxed below {pos} shoulders, there is no microphone anywhere")
SING_NONPERSON = "{who} faces the camera, moving in time with the music in its own way"
# a frame whose face missed FRAME_FACE_MIN is tried again a step closer: the face bigger, drawn more like the photo
CLOSER = {"wide": "medium", "medium": "close", "full": "medium", "medium_close": "close"}   # an extreme wide: its face too small to judge
# Klein's first reference is the face cut out of the portrait (FACE_CROP times the face, FACE_PX square): the portrait
# alone is a medium close-up at the draft's size, its face a few hundred pixels of the megapixel Klein scales it to
FACE_CROP = 2.2
FACE_PX = 1024
FACES = config.DATA_DIR / "cache" / "faces"


def can_draw(plan: dict, s: dict) -> bool:
    """A new scene of a people video: with someone in the picture who has a photo (their face in the scene's place),
    or with nobody in it at all - a clip's insert of the empty coat on the chair is drawn empty (empty()). A look drawn
    by every frame (looks.needs_frame): every new scene, a video without people and a scene whose people have no photo
    too (Krea 2 from the words, _draw_words)."""
    if s.get("kind") != "new" or prompts.is_raw(s):
        return False
    if looks.needs_frame(plan):
        return True
    if plan.get("mode") == "none":
        return False
    return empty(plan, s) or bool(frame_people(plan, s))


def users_start(plan: dict, s: dict) -> bool:
    """A new scene that starts from the user's own picture: «Оживить фото»'s photo, a picture uploaded for the scene - not
    a frame drawn here, not the clip's singer (her portrait starts the singing scenes until their frames are drawn), not
    a hero's portrait. The user's photo extended to the video's shape (photo_extend, `start_ext_…`) is still theirs."""
    name = s.get("start_photo") or ""
    if s.get("kind") != "new" or not name or name.startswith(PREFIX):
        return False
    if name.startswith(photo_extend.PREFIX):
        return True
    if name == (plan.get("clip") or {}).get("photo"):
        return False
    return name not in {c.get("photo") for c in plan.get("cast") or []}


def auto_draw(plan: dict, s: dict) -> bool:
    """A scene «Кадры» draws by itself (the autopilot's stage, the frames of every scene): can_draw, and not over the
    user's own picture - «Оживить фото» drew a new first frame from the portrait and the place in place of the user's
    photo (2026-12-10, test 02). The scene's own «Нарисовать кадр» still may."""
    return can_draw(plan, s) and not users_start(plan, s)


# ---------- a first frame drawn by the camera settings ----------
# A scene with a shot size or a lens and no first frame gets one drawn by FLUX with these settings and is shot from
# it: from its words alone H3 and LTX shot one framing whatever the size and the lens.
CAM_FIELDS = ("framing", "lens", "aperture", "emotion", "place_en", "place", "who", "frame_people")


def cam_wanted(plan: dict, s: dict) -> bool:
    """A new scene that asked for a camera (prompts.camera_asked) and did not switch «Рисовать первый кадр по камере»
    off (`cam_frame` false). A continuation keeps its chain, a hand-written prompt is the user's."""
    return s.get("kind") == "new" and not prompts.is_raw(s) and s.get("cam_frame") is not False and prompts.camera_asked(s)


def cam_sig(plan: dict, s: dict) -> str:
    """What a camera frame is drawn from: the camera fields, the first action, the place, who is in it, the style. A
    frame of another signature is drawn again before shooting (cam_due); the scene's later actions do not count."""
    import hashlib
    import json
    beats = [b.strip() for b in s.get("beats_en") or [] if b and b.strip()][:1]
    parts = [[s.get(k) for k in CAM_FIELDS], beats, prompts.style_of(plan), [c.get("photo") for c in plan.get("cast") or []]]
    return hashlib.sha1(json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:12]


def cam_due(plan: dict, s: dict) -> bool:
    """A scene whose camera frame «Снять ролик» draws first: it wants one (cam_wanted), a frame can be drawn for it
    (can_draw), and it has no first picture - or only a camera frame drawn from other settings. The user's own picture,
    a frame drawn before without the camera, the hero's portrait: never drawn over."""
    if not cam_wanted(plan, s) or not can_draw(plan, s):
        return False
    name = s.get("start_photo") or ""
    if not name:
        return True
    cam = (s.get("frame") or {}).get("cam")
    return name.startswith(PREFIX) and bool(cam) and cam != cam_sig(plan, s)


def cam_todo(plan: dict) -> list[int]:
    """The scenes cam_due says yes to, in order."""
    return [s["index"] for s in plan.get("scenes") or [] if cam_due(plan, s)]


def canvas_prompt(text: str, size: Optional[str], lens: Optional[str], aperture: Optional[str], emotion: Optional[str],
                  n_people: int, drawn: bool = False, hands: str = "") -> str:
    """A canvas scene's camera frame (graph.cam_frame_of): the size said first (FRAME_LEAD), the people of the images
    (`n_people`: FLUX.2 Klein's references, the scene's «лица») with their faces, the scene's own words, its lens, depth
    and emotion, where the frame ends. A «Деталь»: the macro of the words' object, no person - but whose hand it is when
    one shows (`hands`: hands_words of the scene's «лица»). `drawn`: a drawn look - a new picture, no photograph's depth."""
    text = re.sub(r"\s+", " ", text or "").strip()
    lens_w = prompts.LENSES.get(lens or "")
    ap = None if drawn else prompts.APERTURES.get(aperture or "")
    opt = ", ".join(x for x in (lens_w, ap) if x)
    look = f"Lens and focus: {opt}." if opt else ""
    if size == "detail":
        first = re.split(r"(?<=[.!?])\s+", text)
        moment = next((x for x in first if prompts.PEOPLE.search(x) or DETAIL.search(x)), first[0] if first else "")
        return " ".join(x for x in (MACRO_LEAD.format(what=detail_subject(moment)), f"Scene: {prompts._sentence(text)}" if text else "",
                                    hands, look, MACRO_CUT, "No text, no watermark.") if x)
    refs = " ".join(f"The {ORDINALS[k] if k < 3 else 'fourth'} image shows person {k + 1}: exactly the same face, hair and clothes."
                    for k in range(n_people))
    new = (("A new picture in the same technique" if drawn else "A new photograph")
           + " with a different camera position and framing than the reference images; do not copy their backgrounds.") if n_people else ""
    em = prompts.EMOTIONS.get(emotion or "")
    return " ".join(x for x in (
        FRAME_LEAD.get(size or "", ""), refs, new,
        f"Scene: {prompts._sentence(text)}" if text else "",
        look, prompts._sentence(em[:1].upper() + em[1:]) if em and n_people else "",
        FRAME_CUT.get(size or "", ""),
        "No text, no watermark.") if x)


# a noun phrase with its article: «the open movement of a brass pocket watch», cut before the next preposition or adverb
_NP = re.compile(r"\b(?:the|a|an|his|her|their|its)\s+[^,.;]+?(?=\s+(?:to|with|and|over|on|onto|into|in|at|from|toward|towards|"
                 r"under|across|against|inside|beside|near|down|up|back|away|out|aside|while|as)\b|[,.;]|$)", re.I)
# where things stand, not what a detail is about: the workbench under the watch (GPU test 2026-12-11)
_SURFACE = re.compile(r"\b(work)?(bench|table|tabletop|desk|counter|floor|ground|shelf|shelves|wall|surface|bed|sofa|chair|"
                      r"windowsill|sill|tray|cloth|board)\b", re.I)


def detail_subject(action: str) -> str:
    """The object a detail's action is about, as a phrase: «His fingers hold fine tweezers over the open movement of a
    brass pocket watch» -> «the open movement of a brass pocket watch»; «Kofi sets the pocket watch down on the wooden
    workbench» -> «the pocket watch» (never the surface it stands on, nor the hands or the person); no such thing - the
    action itself."""
    action = (action or "").strip()
    if (own := _THING_FIRST.match(action)) and not prompts.PEOPLE.search(own.group(1)) and not DETAIL.search(own.group(1)) \
            and not _SURFACE.search(own.group(1)):
        return own.group(1)   # «A large white flower slowly opens ...»: the thing itself acts
    # every article starts a phrase, also inside a longer one: «His dark hands lift the pocket watch» has «the pocket watch»
    found = [m.group(0) for k in (x.start() for x in re.finditer(r"\b(?:the|a|an|his|her|their|its)\b", action, re.I))
             if (m := _NP.match(action, k))]
    things = [x for x in found if not prompts.PEOPLE.search(x) and not DETAIL.search(x) and not FACE_WORDS.search(x)]
    what = next((x for x in things if not _SURFACE.search(x)), things[0] if things else "") \
        or action or "the small detail of this moment"
    return _POSS.sub("the", what).strip().rstrip(".")


def macro_place(plan: dict, s: dict) -> str:
    """The scene's place behind a «Деталь» macro, soft and out of focus, its light on the object: without it the macro of
    a watch in a workshop was drawn in an open field at sunset (GPU test 2026-12-11). "" when the scene names no place."""
    place = (s.get("place_en") or "").strip() if s.get("kind") == "new" else \
        ((prompts.opener_of(plan, s) or {}).get("place_en") or "").strip()
    if not place:
        return ""
    return (f"The object is right here, in this place: {prompts._sentence(prompts._lower_first(place))} The background is this "
            "place, blurred far out of focus, and its light falls on the object; not another place.")


_SKIN = re.compile(r"\b(skin|skinned|complexion|freckl\w*|tattoo\w*)\b", re.I)


def hands_words(people: list[dict]) -> str:
    """Whose hand a «Деталь» macro shows, without a face: the first person's who (their look's first words), skin
    (the look's words about skin, freckles, tattoos) and sleeve (the outfit's first garment). The macro is drawn from
    words alone, so the hand was anyone's - a pale fingertip the video turned into the hero's dark hand (GPU test
    2026-12-11). People: cast entries or heroes ({"en", "outfit_en"}, an actor's look_en too); "" for nobody, an
    animal or a robot."""
    for c in people or []:
        if prompts.is_nonperson(c):
            continue
        look = re.sub(r"\s+", " ", c.get("en") or c.get("look_en") or "").strip().rstrip(".")
        parts = [x.strip() for x in re.split(r"[,;]", look) if x.strip()]
        if not parts:
            continue
        who = parts[0]
        skin = [x for x in parts[1:] if _SKIN.search(x)]
        outfit = re.sub(r"\s+", " ", c.get("outfit_en") or "").strip()
        garment = re.split(r",|;| over | with | and ", outfit)[0].strip().rstrip(".") if outfit else ""
        out = f"Any hand or finger in the frame belongs to {prompts._lower_first(who)}" + (f", {', '.join(skin)}" if skin else "") + "."
        if garment:
            out += f" At the wrist, the sleeve of {prompts._lower_first(garment)}."
        return out + " Only the hand, never the face."
    return ""


def macro_hands(plan: dict, s: dict) -> str:
    """hands_words of a storyboard scene's people: those in its frame (frame_people), else the scene's cast; "" when its
    actions name nobody (has_people) or the hero is not in it (no_cast)."""
    if not prompts.has_people(s, plan) or prompts.no_cast(plan, s):
        return ""
    cast = plan.get("cast") or []
    idx = frame_people(plan, s) or [i for i, _ in prompts.scene_cast(plan, s)]
    return hands_words([cast[i] for i in idx if 0 <= i < len(cast)])


def detail_prompt(plan: dict, s: dict, action: Optional[str], where: bool = False) -> str:
    """FLUX.2 Klein's / Krea 2's words for a «Деталь» frame: the video's style, the macro (MACRO_LEAD) of the action's
    object, the moment, the scene's lens and depth, no person (MACRO_CUT). `where`: the place's picture is the image -
    its colours and light only, not its framing."""
    style = prompts.style_in(plan, s).strip().rstrip(".")
    action = action or ""
    return " ".join(x for x in (
        medium(plan, style),
        MACRO_LEAD.format(what=detail_subject(action)),
        "The colours, materials and light of the place in the image, seen from a few centimetres away." if where else "",
        macro_place(plan, s),
        f"The moment: {prompts._sentence(action)}" if action else "",
        macro_hands(plan, s),
        _look_words(plan, s, False),
        MACRO_CUT, "No text, no watermark.") if x)


def frame_people(plan: dict, s: dict) -> list[int]:
    """«Кто в кадре» of the first frame: the heroes the user picked (`frame_people`, cast indices; [] - nobody), else
    the scene's people with photos (photo_people)."""
    cast = plan.get("cast") or []
    pick = s.get("frame_people")
    if isinstance(pick, list):
        return [i for i in pick if isinstance(i, int) and 0 <= i < len(cast) and prompts.has_photo(cast[i])]
    return prompts.photo_people(plan, s)


def empty(plan: dict, s: dict) -> bool:
    """A scene drawn without people: the user said nobody (`frame_people` []), or its actions name nobody, or the hero
    is not in it (prompts.no_cast: there is no one else's photo to draw)."""
    if plan.get("mode") == "none":   # a video without people (drawn only by a needs_frame look)
        return True
    pick = s.get("frame_people")
    return pick == [] if isinstance(pick, list) else prompts.no_cast(plan, s) or not prompts.has_people(s, plan)


def medium(plan: dict, style: str) -> str:
    """The frame's opening: the video's style and «Photorealistic film still»; a look drawn by every frame - its medium
    said strongly instead (looks.frame_medium: «A watercolour painting on textured paper, not a photograph: ...»)."""
    if m := looks.frame_medium(plan):
        return f"{style}. {m}" if style else m
    return f"{style}. Photorealistic film still." if style else "Photorealistic cinematic film still."


def empty_prompt(plan: dict, s: dict, place: bool, nobody: bool = True, things: Optional[list[dict]] = None) -> str:
    """The frame of a scene without people: the video's style, the place (its picture as the image when `place`), the
    framing and the first action; nobody in it. `nobody` False (a needs_frame look's scene whose people have no photo,
    _draw_words): the first action as it is, people and all. `things`: the props the scene names (items.in_frame), their
    photos the images after the place's."""
    style = prompts.style_in(plan, s).strip().rstrip(".")
    framing = prompts.FRAMING.get(s.get("framing"), "Medium shot")
    set_ = places.of_scene(plan, s) if place else None
    where = (f"The location is the place in the image: the same architecture, materials, colors and light, seen from another spot "
             f"in it that suits this shot. Scene: {prompts._sentence(set_['en'])}" if set_ else prompts.place_line(plan, s))
    beats = [b.strip() for b in s.get("beats_en") or [] if b and b.strip()]
    action = _empty_action(plan, s) if nobody else (beats[0] if beats else "the place itself")
    return " ".join(x for x in (
        medium(plan, style), where, f"{framing}: {prompts._sentence(action)}", _look_words(plan, s, not nobody),
        items_lib.frame_lines(things, 1 if place else 0, None, held=not nobody) if things else "",
        "There are no people, no faces and no hands anywhere in this picture. No text, no watermark." if nobody
        else "No text, no watermark.") if x)


def _look_words(plan: dict, s: dict, people: bool) -> str:
    """The frame's lens and depth («Объектив», «Диафрагма») and, with people in it, the emotion's face - the scene's own
    picks (prompts.optics with frame=True: a frame is where a scene from a picture keeps its lens); "" when none."""
    opt = prompts.optics(plan, s, frame=True)
    em = prompts.EMOTIONS.get(s.get("emotion") or "") if people else None
    out = f"Lens and focus: {opt}." if opt else ""
    if em:
        out += (" " if out else "") + prompts._sentence(em[:1].upper() + em[1:])
    return out


def _empty_action(plan: dict, s: dict) -> str:
    """What an empty frame shows: the scene's first action, or - when it names someone the user left out - the place."""
    beats = [b.strip() for b in s.get("beats_en") or [] if b and b.strip()]
    if beats and not prompts.has_people({"beats_en": beats[:1]}, plan):
        return beats[0]
    return "the place itself, empty, nobody in it"


def people(proj: dict, plan: dict, s: dict) -> list[tuple[str, Path, str]]:
    """[(how the prompt calls them, their photo, their outfit)] for the frame's people with photos (frame_people), in
    its order."""
    cast, folder, out = plan.get("cast") or [], projects.folder(proj["id"]), []
    for i in frame_people(plan, s):
        path = folder / cast[i]["photo"] if cast[i].get("photo") else projects.photo_path(proj)
        if path and path.exists():
            out.append((prompts.speaker(plan, i + 1), path, cast[i].get("outfit_en") or ""))
    return out[:3]


def place_photo(proj: dict, s: dict) -> Optional[Path]:
    """The picture of the scene's place, when it has one on disk and the places are on («Места», places_off)."""
    if proj["plan"].get("places_off"):
        return None
    x = places.of_scene(proj["plan"], s)
    path = projects.folder(proj["id"]) / x["photo"] if x and x.get("photo") else None
    return path if path and path.exists() else None


def first_moment(plan: dict, s: dict, names: list[str], shot: Optional[str] = None) -> tuple[str, Optional[str]]:
    """(framing, action) of the frame: the scene's framing (or `shot`, a try a step closer) and first beat (None
    without one); a singing scene's - SING_ACTION, medium at the widest."""
    beats = [b.strip() for b in s.get("beats_en") or [] if b and b.strip()]
    framing = shot if shot in FRAMES else s.get("framing") if s.get("framing") in FRAMES else "medium"
    if s.get("shot") == "sing" and names:
        cast = plan.get("cast") or []
        # the one who sings in this frame (names[0] is the frame's first person), not the cast's first: a man singing
        # in «several» got «her face» when the heroine was cast 1
        who = (frame_people(plan, s) or [0])[0]
        if int(plan.get("rules_v") or 0) >= 5 and who < len(cast) and prompts.is_nonperson(cast[who]):
            # rules_v 5: a robot or an animal has no lips, face or hands to sing with - its own first beat (it «sings» with
            # lights, a spin, a movement to the beat), facing the camera
            return _sing_size(framing), (beats[0] if beats else SING_NONPERSON.format(who=names[0]))
        pos = {"female": "her", "male": "his"}.get((cast[who] if who < len(cast) else {}).get("gender"), "their")
        act = SING_CALM if int(plan.get("rules_v") or 0) >= 3 else SING_ACTION   # rules_v 3: no wide-open mouth
        return _sing_size(framing), act.format(who=names[0], pos=pos)
    return framing, beats[0] if beats else None


def _sing_size(framing: str) -> str:
    """A singing frame is medium at the widest (the lips seen) and never a detail."""
    return "medium" if prompts.base_framing(framing) == "wide" else "close" if framing == "detail" else framing


_PLURAL = {"person": "people", "animal": "animals", "robot": "robots", "creature": "creatures", "faceless": "figures"}


def _only(kinds: list[str]) -> str:
    """«Only this one animal in the picture.» / «Only this person and this animal in the picture.» (rules_v 4): the kinds of
    the people in the frame, in order."""
    if len(set(kinds)) == 1:
        k = kinds[0]
        return f"Only this one {k} in the picture." if len(kinds) == 1 else f"Only these {len(kinds)} {_PLURAL[k]} in the picture."
    parts = [f"this {k}" if kinds.count(k) == 1 else f"these {kinds.count(k)} {_PLURAL[k]}" for k in dict.fromkeys(kinds)]
    return "Only " + " and ".join(parts) + " in the picture."


def _and(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def _wear_v7(names: list[str], outfits: list[str]) -> str:
    """rules_v 7: «X is wearing <the clothes>. X's own items: a wand.» for each, and with two or more people and anything
    carried «Each person keeps only their own items ...» (prompts.split_outfit, as the scene's prompt says it)."""
    out, carried = [], False
    for who, o in zip(names, outfits):
        worn, items = prompts.split_outfit((o or "").strip().rstrip("."))
        if worn:
            out.append(f"{who} is wearing {prompts._lower_first(worn.rstrip('.'))}.")
        if items:
            out.append(prompts.own_items_line(who, items))
            carried = True
    if carried and len(names) > 1:
        out.append(prompts.EACH_OWN)
    return " ".join(out)


def _idea_dressed(plan: dict, s: dict, names: list[str]) -> set[str]:
    """rules_v 7: the frame's people whose clothes come from the idea (`outfit_idea`, writer.take_outfits) - they keep the
    face and hair of their picture, not its clothes (an actor's sheet shows the card's outfit)."""
    cast = plan.get("cast") or []
    idx = frame_people(plan, s)[:len(names)]
    if len(idx) != len(names):
        return set()
    return {who for i, who in zip(idx, names) if i < len(cast) and cast[i].get("outfit_idea")}


def wearer(plan: dict, s: dict, names: list[str]) -> Optional[str]:
    """How the frame's prompt calls the first hero (cast[0], who wears the video's clothes items), when they are among
    the frame's people; else None."""
    idx = frame_people(plan, s)[:len(names)]
    return names[idx.index(0)] if 0 in idx and len(idx) == len(names) else None


def prompt_of(plan: dict, s: dict, names: list[str], place: bool = False, crop: bool = False,
              outfits: Optional[list[str]] = None, shot: Optional[str] = None, things: Optional[list[dict]] = None,
              first: Optional[int] = None) -> str:
    """FLUX.2 Klein's prompt: the video's style, who is in which image (the same face, hair and clothes; a new camera,
    not the photo's background) and what they wear, word for word, the scene's place - the image after the people's
    when `place` (its set, not its framing), else the scene's words - its framing (`shot`: a try a step closer) and
    first action; nobody else. `crop`: one person, the first image the face cut out of their photo (face_crop), the
    second the photo. `things`: the video's items in the frame (items.in_frame), their photos the images from `first`
    on (by default after the people's and the place's): the clothes worn by the first hero, the props in the picture."""
    style = prompts.style_in(plan, s).strip().rstrip(".")
    v7 = int(plan.get("rules_v") or 0) >= 7
    dressed = _idea_dressed(plan, s, names) if v7 else set()   # rules_v 7: the idea's clothes, not the picture's
    who0 = wearer(plan, s, names) if things else None
    if who0 and any(x.get("group") == "clothes" for x in things or []):
        dressed = dressed | {who0}   # the items' clothes, not the picture's

    def keep(who: str) -> str:
        return "face and hair; the clothes as written below, not as in the image" if who in dressed else "face, hair and clothes"

    if crop and len(names) == 1:
        refs = (f"{names[0]} is the person in the first and the second image (the first is a close-up of the face): exactly "
                f"the same {keep(names[0])}.")
    else:
        refs = " ".join(f"{who} is the person in the {ORDINALS[k]} image: exactly the same {keep(who)}." for k, who in enumerate(names))
    shot, action = first_moment(plan, s, names, shot)
    framing, action = FRAMES[shot], action or f"{names[0]} looks at the camera"
    detail = detail_of(shot, action)
    if detail:   # an older plan's insert of a detail (bare feet): the detail fills the frame - not «head and shoulders»
        framing = FRAME_DETAIL.format(what=f"the {detail}")
    if things and any(x.get("group") == "props" for x in things):   # a prop in the hands: the singer's «hands are empty» goes
        action = action.replace("hands are empty and relaxed below", "hands are relaxed below").replace(
            ", there is no microphone anywhere", ", holding only what is written here; there is no microphone anywhere")
    if shot in TIGHT and not detail:   # a close-up's singer: no hands below the shoulders to show (they widened it to the waist)
        action = re.sub(r";\s*\w+ hands are [^;]*?below \w+ shoulders(?:, holding only what is written here)?(?=[,;]|$)", "", action)
        action = action.replace(", there is no microphone anywhere", "; there is no microphone anywhere") if "; there is no" not in action else action
    # what the frame shows of the outfit: no shoes from the waist up (GPU test 2026-12-11: «black heels» drew the whole figure)
    outfits = [o if detail else visible_outfit(o, shot) for o in (outfits or [])]
    wear = " ".join(f"{who} is wearing {prompts._lower_first(o.strip().rstrip('.'))}." for who, o in zip(names, outfits) if o and o.strip())
    if v7:   # rules_v 7: the things carried are each one's own (prompts.split_outfit)
        wear = _wear_v7(names, outfits)
    only = "Only this one person in the picture." if len(names) == 1 else f"Only these {len(names)} people in the picture."
    if v7 and prompts.has_crowd(" ".join([*(s.get("beats_en") or [])[:1], s.get("place_en") or ""])):
        # people around (a crowded market): they are drawn anyway - with the hero's face, unless told (test 04)
        only = (f"{_and(names)} {'is the only one' if len(names) == 1 else 'are the only ones'} with "
                f"{'this face' if len(names) == 1 else 'these faces'}: the people in the background are strangers with different faces and hair.")
    if any(prompts.kind_of(c) != "person" for c in plan.get("cast") or []):   # a hero may be an animal (cast `kind`): the kinds are counted apart
        cast = plan.get("cast") or []
        idx = frame_people(plan, s)[:len(names)]
        kinds = [prompts.kind_of(cast[i]) for i in idx] if len(idx) == len(names) else ["person"] * len(names)
        if any(k != "person" for k in kinds):
            refs = " ".join(f"{who} is the {k} in the {ORDINALS[n]} image: exactly the same "
                            f"{prompts.KIND_KEEP.get(k, 'face, hair and clothes')}." for n, (who, k) in enumerate(zip(names, kinds)))
            only = _only(kinds)
    set_ = places.of_scene(plan, s) if place else None
    n = len(names) + (1 if crop and len(names) == 1 else 0)   # the images before the place's
    where = (f"The location is the place in the {ORDINALS[n] if n < 3 else 'fourth'} image: the same architecture, "
             f"materials, colors and light, seen from another spot in it that suits this shot. Scene: {prompts._sentence(set_['en'])}"
             if set_ else prompts.place_line(plan, s))
    drawn = looks.needs_frame(plan)   # the look's medium, and a new picture in it - not «a new photograph»
    if things:
        at = first if first is not None else n + (1 if set_ else 0)
        wear = " ".join(x for x in (wear, items_lib.frame_lines(things, at, who0)) if x)
    text = " ".join(x for x in (
        medium(plan, style),
        "" if detail else FRAME_LEAD[shot],   # the shot first: said only at the end, every frame was full length
        refs, wear,
        ("A new picture in this technique" if drawn else "A new photograph")
        + " with a different camera position and framing than the reference images; "
        + ("do not copy the people's backgrounds." if place else "do not copy their backgrounds."),
        where,
        f"{framing}: {prompts._sentence(action)}",
        _look_words(plan, s, bool(names)),   # the scene's lens, depth and emotion, when chosen
        DETAIL_CUT if detail else FRAME_CUT[shot],
        only, "No text, no watermark.") if x)
    if plan.get("rules_v"):   # a plan written since 2026-11-03: its signs drawn as lights (model_prompts.no_signs)
        from .planner.model_prompts import no_signs
        text = no_signs(text, plan)
    return text


def own_face(proj: dict, photo: Path) -> Optional[Path]:
    """The close-up of the cast member whose photo this is (`face`: a library actor's face panel, actors.cast_member),
    when there is one on disk - it is the face as it is, better than a crop of a full-length picture."""
    folder = projects.folder(proj["id"])
    for c in (proj.get("plan") or {}).get("cast") or []:
        if c.get("face") and c.get("photo") and folder / c["photo"] == photo and (folder / c["face"]).exists():
            return folder / c["face"]
    return None


def face_crop(photo: Path) -> Optional[Path]:
    """The face of a portrait cut out square (FACE_CROP times the face, FACE_PX), made once per photo (data/cache/faces);
    None when the photo has no single face."""
    try:
        dest = FACES / f"{render.file_sha(photo)[:16]}.png"
        if dest.exists():
            return dest
        box, size = checks.face_picture(photo)
        if not box or not size:
            return None
        import cv2
        img = checks.imread(photo)
        x, y, fw, fh = box
        side = min(round(max(fw, fh) * FACE_CROP), size[0], size[1])
        x0 = max(0, min(size[0] - side, round(x + fw / 2 - side / 2)))
        y0 = max(0, min(size[1] - side, round(y + fh / 2 - side / 2)))
        cut = cv2.resize(img[y0:y0 + side, x0:x0 + side], (FACE_PX, FACE_PX),
                         interpolation=cv2.INTER_LANCZOS4 if side < FACE_PX else cv2.INTER_AREA)
        FACES.mkdir(parents=True, exist_ok=True)
        checks.imwrite(dest, cut)
        return dest
    except Exception:  # noqa: BLE001 - the crop is a bonus: the portrait alone as before
        return None


def start_text(plan: dict, s: dict, names: list[str], shot: Optional[str] = None) -> str:
    """What the frame shows, for the writer (`start_en`, as describe_frame would say it)."""
    shot, action = first_moment(plan, s, names, shot)
    framing, action = prompts.FRAMING[shot], action or "looking at the camera"
    place = (s.get("place_en") or "").strip().rstrip(".")
    who = ", ".join(prompts._lower_first(n) for n in names)
    return f"{framing} of {who}: {prompts._sentence(action)}" + (f" {place}." if place else "")


def similarity(frame: Path, photo: Path, of_shot: bool = False) -> Optional[float]:
    """SFace cosine of the one face on the frame and the one on the photo; None when either isn't found alone.
    `of_shot`: the frame is a shot video's - a face turned away, too small or smeared is not judged (checks.judgeable);
    a drawn still is compared whatever its angle: the likest of several draws is wanted."""
    try:
        import cv2
        a, b = checks.imread(photo), checks.imread(frame)
        fa = checks._face_feature(a) if a is not None else None
        fb = checks._face_feature(b, judged=of_shot) if b is not None else None
        if fa is None or fb is None:
            return None
        return float(checks._recognizer().match(fa, fb, cv2.FaceRecognizerSF_FR_COSINE))
    except Exception:  # noqa: BLE001 - a check is a bonus, never a blocker
        return None


def _drop_frame(proj: dict, s: dict, keep: str = "") -> None:
    """The scene's old drawn frame, when no other scene starts from it."""
    old = s.get("start_photo")
    if old and old.startswith(PREFIX) and old != keep and not any(x.get("start_photo") == old for x in proj["plan"]["scenes"] if x is not s):
        (projects.folder(proj["id"]) / old).unlink(missing_ok=True)


async def draw_one(job: jobs.Job, proj: dict, index: int, seed: Optional[int] = None, tries: Optional[int] = None) -> dict:
    """The frame of scene `index` (the project as loaded), tried on up to TRIES seeds for the face (`tries`: on that many at
    its own framing - the storyboard screen's variants); the best one is kept. -> {seed, similarity, ok, update: what goes
    on the scene} - draw_many puts it on the project as it is by then."""
    plan, s = proj["plan"], proj["plan"]["scenes"][index]
    if empty(plan, s):
        return await _draw_empty(job, proj, s, seed)
    who = people(proj, plan, s)
    if not who and looks.needs_frame(plan):   # people without a photo: Krea 2 draws them from the words, in the look
        return await _draw_empty(job, proj, s, seed, nobody=False)
    if not who:
        raise EngineError(i18n.L(f"Сцена {index + 1}: ни у кого в ней нет фото", f"Scene {index + 1}: nobody in it has a photo"))
    names, photos, outfits = [n for n, _, _ in who], [p for _, p, _ in who], [o for _, _, o in who]
    if first_moment(plan, s, names)[0] == "detail":   # «Деталь»: a macro of the moment's object, no person's pictures
        return await _draw_detail(job, proj, s, names, seed)
    where = place_photo(proj, s)
    w, h = render.picture_size(proj["settings"], render.scene_card(plan, proj["settings"], s))   # the frame of the model that shoots it
    folder = projects.folder(proj["id"])
    own = own_face(proj, photos[0]) if len(photos) == 1 else None   # a library actor's face panel: no crop needed
    crop = (own or face_crop(photos[0])) if len(photos) == 1 else None   # the face first, then the portrait, then the place
    refs = ([crop] if crop else []) + photos + ([where] if where else [])
    # the video's items (plan["items"]): the clothes when the first hero is in the frame, the props the scene names -
    # after the people and the place, as many as FLUX.2 Klein takes; the rest left out and said
    things, left = frame_items(proj, plan, s, wearer(plan, s, names) is not None, len(refs), frame_view(plan, s, names))
    first = len(refs)
    refs += [folder / x["photo"] for x in things]
    seed = seed if seed is not None else random.randrange(1, 2**31 - 1)
    best: tuple[Optional[float], Path, int, str] | None = None
    shot0 = first_moment(plan, s, names)[0]
    n = 0
    # a size the user asked for (cam_wanted) is never traded for a closer one: the frame is drawn to show that size
    for shot in (shot0, None if tries or cam_wanted(plan, s) else CLOSER.get(shot0)):
        # a step closer only when no try passed FRAME_FACE_MIN (a face found but not hers)
        if shot is None or (shot != shot0 and (best is None or best[0] is None or best[0] >= config.FRAME_FACE_MIN)):
            break
        prompt = prompt_of(plan, s, names, where is not None, crop is not None, outfits, shot, things, first)
        aim = max(config.FRAME_FACE_MIN, FACE_AIM.get(shot, 0.6))
        for _ in range(tries or config.FRAME_TRIES):
            sd = seed + n * SEED_STEP
            n += 1
            dest = folder / f"{PREFIX}{s['id']}_{sd}.png"
            await picture.edit(job, prompt, refs, sd, w, h, dest, picture.project_loras(proj, "flux2"))
            sim = similarity(dest, own or photos[0])
            if best is None or (sim is not None and (best[0] is None or sim > best[0])):
                if best is not None:
                    best[1].unlink(missing_ok=True)
                best = (sim, dest, sd, shot)
            else:
                dest.unlink(missing_ok=True)
            if sim is None or sim >= aim:
                break
    sim, dest, sd, shot = best
    # an extreme wide / detail frame: the face too small or not in it - SFace cannot tell, not a miss (GPU test
    # 2026-12-11: an extreme wide of the heroine scored 0.23)
    ok = shot in UNJUDGED or sim is None or sim >= config.FRAME_FACE_MIN
    # `frame`: the drawn frame's seed, its face's score (None: no single face to judge) and the place's picture it was
    # drawn in; the inspector shows a miss, and a frame older than its place's picture. A frame a step closer than the
    # scene's framing gives the scene its framing: the prompt says what the picture shows
    closer = shot != shot0
    return {"seed": sd, "similarity": sim, "ok": ok, **_left_note(job, s, left),
            "update": {"start_photo": dest.name, "start_en": start_text(plan, s, names, shot), "kind": "new",
                       **({"framing": shot} if closer else {}),
                       "frame": {"seed": sd, "face": None if sim is None else round(sim, 3), "ok": ok, **({"place": where.name} if where else {}),
                                 **({"closer": True} if closer else {}), **_items_mark(things, left)}}}


def frame_items(proj: dict, plan: dict, s: dict, hero_in: bool, used: int, view: Optional[str] = None) -> tuple[list[dict], list[dict]]:
    """(the items that go into the frame as pictures, the ones left out): items.in_frame whose photo is on disk, as many
    as fit after the `used` references (config.FLUX2_MAX_REFS); `view` (frame_view) leaves out what that frame does not
    show (no shoes from the waist up). No items in the plan: ([], [])."""
    if not plan.get("items"):
        return [], []
    folder = projects.folder(proj["id"])
    want = [x for x in visible_items(items_lib.in_frame(plan, s, hero_in), view or "wide", s) if x.get("photo") and (folder / x["photo"]).exists()]
    room = max(0, config.FLUX2_MAX_REFS - used)
    return want[:room], want[room:]


def _items_mark(things: list[dict], left: list[dict]) -> dict:
    """The frame's record of the items it was drawn with (`items`) and the ones that did not fit (`items_left`)."""
    return {**({"items": [x.get("id") for x in things]} if things else {}),
            **({"items_left": [x.get("name") or x.get("id") for x in left]} if left else {})}


def _left_note(job: jobs.Job, s: dict, left: list[dict]) -> dict:
    """The items a frame had no room for, said in the job's notes (and the frame's result)."""
    if not left:
        return {}
    from . import picture
    names = ", ".join(f"«{x.get('name') or x.get('id')}»" for x in left)
    msg = i18n.L(f"Сцена {s['index'] + 1}: {picture.edit_name()} берёт до {config.FLUX2_MAX_REFS} образцов, не вошли: {names}",
                 f"Scene {s['index'] + 1}: {picture.edit_name()} takes up to {config.FLUX2_MAX_REFS} references, left out: {names}")
    job.progress.setdefault("notes", []).append(msg)
    return {"items_left": [x.get("name") or x.get("id") for x in left]}


async def _draw_empty(job: jobs.Job, proj: dict, s: dict, seed: Optional[int], nobody: bool = True) -> dict:
    """A scene without people: FLUX.2 Klein in the place's picture when it has one, else Krea 2 from the words.
    `nobody` False: a needs_frame look's scene whose people have no photo - drawn with them, from the words."""
    plan = proj["plan"]
    where = place_photo(proj, s)
    w, h = render.picture_size(proj["settings"], render.scene_card(plan, proj["settings"], s))
    sd = seed if seed is not None else random.randrange(1, 2**31 - 1)
    dest = projects.folder(proj["id"]) / f"{PREFIX}{s['id']}_{sd}.png"
    # the props the scene names: their photos after the place's (FLUX.2 Klein draws then, the place or not)
    things, left = frame_items(proj, plan, s, False, 1 if where else 0)
    prompt = empty_prompt(plan, s, where is not None, nobody, things)
    if where or things:
        refs = ([where] if where else []) + [projects.folder(proj["id"]) / x["photo"] for x in things]
        await picture.edit(job, prompt, refs, sd, w, h, dest, picture.project_loras(proj, "flux2"))
    else:
        await picture.generate(job, prompt, sd, w, h, dest, picture.project_loras(proj, "krea"))
    framing = prompts.FRAMING.get(s.get("framing"), "Medium shot")
    beats = [b.strip() for b in s.get("beats_en") or [] if b and b.strip()]
    action = _empty_action(plan, s) if nobody else (beats[0] if beats else "the place itself")
    return {"seed": sd, "similarity": None, "ok": True, **_left_note(job, s, left),
            "update": {"start_photo": dest.name, "start_en": f"{framing}: {prompts._sentence(action)}",
                       "kind": "new", "frame": {"seed": sd, "face": None, "ok": True, **({"empty": True} if nobody else {"words": True}),
                                                **({"place": where.name} if where else {}), **_items_mark(things, left)}}}


async def _draw_detail(job: jobs.Job, proj: dict, s: dict, names: list[str], seed: Optional[int]) -> dict:
    """A «Деталь» frame of a scene with people: the macro of the first action's object (detail_prompt) - FLUX.2 Klein in
    the place's picture when it has one, else Krea 2 from the words. The people's photos are not given: with them the
    frame became the person again. No face to judge."""
    plan = proj["plan"]
    where = place_photo(proj, s)
    w, h = render.picture_size(proj["settings"], render.scene_card(plan, proj["settings"], s))
    sd = seed if seed is not None else random.randrange(1, 2**31 - 1)
    dest = projects.folder(proj["id"]) / f"{PREFIX}{s['id']}_{sd}.png"
    action = first_moment(plan, s, names)[1]
    prompt = detail_prompt(plan, s, action, where is not None)
    if where:
        await picture.edit(job, prompt, [where], sd, w, h, dest, picture.project_loras(proj, "flux2"))
    else:
        await picture.generate(job, prompt, sd, w, h, dest, picture.project_loras(proj, "krea"))
    return {"seed": sd, "similarity": None, "ok": True,
            "update": {"start_photo": dest.name, "start_en": f"{prompts.FRAMING['detail']}: {prompts._sentence(detail_subject(action or ''))}",
                       "kind": "new", "frame": {"seed": sd, "face": None, "ok": True, "detail": True,
                                                **({"place": where.name} if where else {})}}}


def hold_chain(plan: dict, s: dict, was: Optional[str]) -> None:
    """Formula 2: a continuation keeps its source's framing (CONTINUE_RULE, writer._hold_framing). A frame drawn a step
    closer gave scene `s` a new framing: the continuations that went on at its old one follow it, or each would start
    on a close-up and say «medium shot» - a cut inside 5 s."""
    scenes = plan.get("scenes") or []
    src = [s]
    for x in scenes[scenes.index(s) + 1:]:
        if x.get("kind") == "continue" and any(prompts.from_of(plan, x) is y for y in src) and x.get("framing") == was:
            x["framing"] = s["framing"]
            src.append(x)


def unlike(plan: dict) -> list[int]:
    """The scenes that start from a drawn frame whose face missed the hero's (frame.ok false): «перерисовать непохожие»."""
    return [s["index"] for s in plan.get("scenes") or [] if s.get("kind") == "new" and (s.get("start_photo") or "").startswith(PREFIX)
            and (s.get("frame") or {}).get("ok") is False and can_draw(plan, s)]


async def draw_many(job: jobs.Job, pid: str, indices: Optional[list[int]] = None, seed: Optional[int] = None,
                    better: bool = False, auto: bool = False) -> dict:
    """The frames of `indices` (None: every scene can_draw says yes to) one after another, the model loaded once; the
    project is saved after each frame (a stop keeps what is done). `better` («перерисовать непохожие»): a new frame
    whose face is no closer to the hero's than the scene's frame is dropped, the old one stays. A scene that asked for a
    camera (cam_wanted) gets its frame marked `cam` (cam_sig: drawn again when its settings change); `auto` - drawn by
    «Снять ролик» itself, not by a button (render.cam_frames). -> {done: [...], failed: [...]}"""
    proj = projects.load(pid)
    plan = proj.get("plan") or {}
    # every scene: never over the user's own picture (auto_draw); the scenes asked for: as can_draw says
    ok = can_draw if indices is not None else auto_draw
    todo = [i for i in (indices if indices is not None else range(len(plan.get("scenes") or [])))
            if 0 <= i < len(plan["scenes"]) and ok(plan, plan["scenes"][i])]
    if not todo:
        raise EngineError(i18n.L("Нет сцен, которым можно нарисовать кадр: нужна новая сцена с героем, у которого есть фото, или сцена без людей",
                                 "No scene to draw a frame for: a new scene with a hero who has a photo, or a scene with nobody in it"))
    job.progress.update(total=len(todo), done=0, scene=None, frames=[])
    done, failed, t0 = [], [], time.time()
    for n, i in enumerate(todo):
        job.progress.update(scene=i)
        proj = projects.load(pid)
        sid = proj["plan"]["scenes"][i]["id"]
        r = await draw_one(job, proj, i, seed)
        upd = r.pop("update")
        drawn = proj["plan"]["scenes"][i]
        if cam_wanted(proj["plan"], drawn):   # the settings it was drawn by (the project as it was when drawn)
            upd["frame"]["cam"] = cam_sig(proj["plan"], drawn)
            if auto:
                upd["frame"]["auto"] = True
        cur = projects.load(pid)   # the user may have edited while it drew: only the frame goes in
        s = next((x for x in cur["plan"]["scenes"] if x.get("id") == sid), None)
        old = (s or {}).get("frame") or {}
        if s is None:   # the scene was removed meanwhile
            (projects.folder(pid) / upd["start_photo"]).unlink(missing_ok=True)
        elif better and old.get("face") is not None and (s.get("start_photo") or "").startswith(PREFIX) \
                and (r["similarity"] is None or r["similarity"] <= old["face"]):
            (projects.folder(pid) / upd["start_photo"]).unlink(missing_ok=True)   # no closer to the hero: the old frame stays
            r.update(similarity=old["face"], ok=bool(old.get("ok")), kept=True)
        else:
            _drop_frame(cur, s, upd["start_photo"])
            was = s.get("framing")
            s.update(upd)
            if upd.get("framing") and upd["framing"] != was and prompts.formula(cur["plan"]) >= 2:
                hold_chain(cur["plan"], s, was)
            cur["plan"] = check.plan(cur["plan"])
            projects.save(cur)
        (done if r["ok"] else failed).append(i)
        job.progress.update(done=n + 1)
        job.progress["frames"].append({"scene": i, **r})
        # the frames still to draw at this job's own pace (a frame takes one to FRAME_TRIES tries): the bar follows
        job.estimate = round(time.time() - (job.started or t0) + (time.time() - t0) / (n + 1) * (len(todo) - n - 1))
    return {"done": done, "failed": failed, "seconds": round(time.time() - t0, 1)}


def estimate(n: int) -> float:
    """Seconds for n frames: the model's start and ~5 s a frame (measured: 4 s warm at 1344×768)."""
    return 20 + 5 * n
