"""Actors: a character library that lives outside any project (data/actors/<id>/), so a hero can be the same person in every
project and series. A series may keep its own actors the same way (data/series/<sid>/actors/): every store function takes
a root folder (`base`), None meaning the shared library.

An actor is `actor.json` + pictures: `photo.png` (the real or drawn reference of the person), `face.png` (a close-up on a
plain black background), `turn.png` (a full-body turnaround, front / side / back, on black), `ref.png` (a face drawn in the
actor's look: the sheet is drawn from it when there is one). The recipe is the one proven on the GPU (2026-11-09): one
hero per reference picture (FLUX.2 Klein mixed two people up), the face and the turnaround drawn from the same crop, and
H3 Ref2VA then holds the face when the face panel is a reference picture of the scene.

The graph's «Герой» node with `actor` set takes its look and its picture from here (hero_data).
The drawing goes through the studio's queue like every picture job (jobs.submit_task in actors_api.py): draw_sheet / tries
are the job functions, they never run by themselves.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Optional

from . import config, fsio, i18n, jobs, looks
from .engine import other_graphs
from .engine.comfy import EngineError

KINDS = ("person", "animal", "robot", "creature")
TEXT_FIELDS = ("name", "look_en", "look_ru", "outfit_en", "outfit_ru", "voice_en", "voice_ru")
IMAGES = ("photo", "face", "turn", "ref", "original")   # original: the uploaded picture before «Вырезать героя»
MAX_TRY_LOOKS, TRY_SEEDS = 4, 2
# the turnaround: three full figures side by side; at 1024x512 a face got ~35 px and legs/shoes came out crude (2026-12-08)
FACE_SIZE, TURN_SIZE = (512, 512), (1536, 768)
BODY_SIZE = (640, 960)   # a try's full-length figure (portrait)
TRY_FRAMES = ('face', 'body', 'both')
# a reference drawn from the look text: full length, so the legs and shoes the turnaround needs are in it
SOURCE_SIZE = {"person": (832, 1216)}
BLACK = "on a plain pure black background"
_ID = re.compile(r"^[A-Za-z0-9_-]{1,48}$")


# ---------------------------------------------------------------------------------------------------------------
# the store
# ---------------------------------------------------------------------------------------------------------------
def root(base: Optional[Path] = None) -> Path:
    return Path(base) if base else config.DATA_DIR / "actors"


def series_root(sid: str) -> Path:
    """A series' own actors (the series branch uses it as `base`)."""
    if not _ID.match(sid or ""):
        raise ValueError("bad series id")
    return config.DATA_DIR / "series" / sid / "actors"


def folder(aid: str, base: Optional[Path] = None) -> Path:
    if not _ID.match(aid or ""):
        raise KeyError(aid)
    return root(base) / aid


def image_path(aid: str, which: str, base: Optional[Path] = None) -> Path:
    if which not in IMAGES:
        raise KeyError(which)
    return folder(aid, base) / f"{which}.png"


def _clean(a: dict, old: Optional[dict] = None) -> dict:
    out = dict(old or {})
    for k in TEXT_FIELDS:
        if k in a or k not in out:
            out[k] = str(a.get(k) or "").strip()[:2000]
    kind = a.get("kind", out.get("kind", "person"))
    out["kind"] = kind if kind in KINDS else "person"
    if "look" in a or "look" not in out:
        lk = a.get("look")
        out["look"] = lk if lk in looks.LOOKS and lk != looks.AUTO else ""
    if "tries" in a:
        out["tries"] = [t for t in a["tries"] if isinstance(t, dict) and t.get("file")]
    if "loras" in a:   # the character LoRA, one per model family (lora_catalog): it comes into a video with the actor
        from . import lora_catalog
        if loras := lora_catalog.clean_attached(a["loras"]):
            out["loras"] = loras
        else:
            out.pop("loras", None)
    if "pic_loras" in a:   # the LoRA the actor's own pictures are drawn with, per picture model (see pic_loras())
        if clean := _clean_pic_loras(a["pic_loras"]):
            out["pic_loras"] = clean
        else:
            out.pop("pic_loras", None)
    return out


def _clean_pic_loras(d) -> dict:
    """`pic_loras` as a form sends it: {"krea": [{id, name, strength}], "flux2": [...]} - only the picture families,
    each LoRA once, strengths on the catalogue's scale, at most 8 per model; nothing else kept."""
    from . import lora_catalog
    out: dict = {}
    for fam in lora_catalog.PICTURE:
        seen: set = set()
        items = []
        for x in (d.get(fam) if isinstance(d, dict) else None) or []:
            if not isinstance(x, dict) or not isinstance(x.get("id"), str) or not x["id"] or x["id"] in seen:
                continue
            seen.add(x["id"])
            items.append({"id": x["id"][:300], "name": str(x.get("name") or "")[:200], "strength": lora_catalog.clamp(x.get("strength", 0.8))})
        if items:
            out[fam] = items[:8]
    return out


def pic_loras(a: dict, model: str) -> list[dict]:
    """The actor's picture LoRA for one model ("krea" / "moss": the photo drawn from the look; "flux2": the sheet, the tries and, when
    chosen, the photo too): [{id, strength}] as picture.generate / picture.edit take them. They only shape the pictures
    the studio draws FOR the actor; a project's copy never takes them (so they are not in stamp())."""
    return [{"id": x["id"], "strength": x["strength"]} for x in (a.get("pic_loras") or {}).get(model) or []]


def get(aid: str, base: Optional[Path] = None) -> dict:
    p = folder(aid, base) / "actor.json"
    if not p.exists():
        raise KeyError(aid)
    return json.loads(fsio.read_text(p))


def exists(aid: str, base: Optional[Path] = None) -> bool:
    try:
        return (folder(aid, base) / "actor.json").exists()
    except KeyError:
        return False


def _write(a: dict, base: Optional[Path]) -> dict:
    d = folder(a["id"], base)
    d.mkdir(parents=True, exist_ok=True)
    fsio.write_json(d / "actor.json", a)   # unique temp + a retry while Windows holds the file
    return a


def save(a: dict, base: Optional[Path] = None) -> dict:
    """Create (no id, or an unknown one) or update an actor; only the known fields are kept."""
    aid = a.get("id")
    old = get(aid, base) if aid and exists(aid, base) else None
    new = _clean(a, old)
    if not old:
        new["id"] = aid if aid and _ID.match(aid) else "actor-" + uuid.uuid4().hex[:8]
        new["created"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return _write(new, base)


def delete(aid: str, base: Optional[Path] = None) -> None:
    d = folder(aid, base)
    if d.exists():
        shutil.rmtree(d)


def public(a: dict, base: Optional[Path] = None) -> dict:
    """The actor for the page: which pictures it has (with their age: a redrawn picture must not stay cached)."""
    d = folder(a["id"], base)
    have = {w: int((d / f"{w}.png").stat().st_mtime) for w in IMAGES if (d / f"{w}.png").exists()}
    return {**a, "images": have}


def list_all(base: Optional[Path] = None) -> list[dict]:
    r = root(base)
    out = []
    for p in sorted(r.glob("*/actor.json")) if r.exists() else []:
        try:
            out.append(public(json.loads(fsio.read_text(p)), base))
        except (OSError, ValueError, KeyError):
            continue
    return sorted(out, key=lambda a: (a.get("name") or "").lower())


def put_image(aid: str, which: str, src: Path, base: Optional[Path] = None) -> Path:
    """Copy a picture (any format PIL reads) in as the actor's PNG."""
    from PIL import Image
    dest = image_path(aid, which, base)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as im:
        im.convert("RGB").save(dest)
    if which == "photo":
        # a new photo: the old look reference, face panel and turnaround are of another face
        for old in ("ref", "face", "turn"):
            (dest.parent / f"{old}.png").unlink(missing_ok=True)
    return dest


def crop(src: Path, box: tuple, dest: Path) -> Path:
    """One person out of a picture: `box` = (x, y, w, h), in pixels or (all four <= 1) as shares of the picture. A
    reference picture holds ONE hero: drawing from a picture with two people mixed them up."""
    from PIL import Image
    with Image.open(src) as im:
        im = im.convert("RGB")
        x, y, w, h = (float(v) for v in box)
        if max(x, y, w, h) <= 1.0:
            x, y, w, h = x * im.width, y * im.height, w * im.width, h * im.height
        x0, y0 = max(0, int(round(x))), max(0, int(round(y)))
        x1, y1 = min(im.width, int(round(x + w))), min(im.height, int(round(y + h)))
        if x1 - x0 < 16 or y1 - y0 < 16:
            raise ValueError(i18n.L("Рамка слишком маленькая", "The box is too small"))
        dest.parent.mkdir(parents=True, exist_ok=True)
        im.crop((x0, y0, x1, y1)).save(dest)
    return dest


# ---------------------------------------------------------------------------------------------------------------
# a hero node with an actor
# ---------------------------------------------------------------------------------------------------------------
def look_text(a: dict) -> tuple[str, str]:
    """(the look, the outfit) in English, as a hero node keeps them: the photo session's words left out (scene_look) -
    the actor's file keeps them as they were written."""
    return scene_look((a.get("look_en") or "").strip()), scene_look((a.get("outfit_en") or "").strip())


# An actor's look is pasted into every scene and frame of a video. Words of the photo session it was drawn in («a high-end
# fashion editorial photo, flattering studio light», «horror film still, dim cold light») made every scene a studio shot
# (GPU test 2026-12-11). They go at use: a comma-separated piece about the picture, not the person, is left out;
# a piece that also says something of the person loses only the photo's phrase. The face, hair, body and clothes stay.
_PHOTO_EN = re.compile(
    r"\b(studio|backdrops?|backgrounds?|softbox(?:es)?|seamless|editorial|photo ?shoots?|photographs?|photography|photos?|"
    r"headshots?|portraits?|lighting|(?<!-)lit|bokeh|lens|camera|film still|still frame|photorealistic|hyper-?realistic|"
    r"cinematic|depth of field|8k|4k|hdr|sharp focus|high[- ]end|magazine|catalog(?:ue)?|vogue|rim light|key light|"
    r"(?:soft|hard|warm|cold|cool|dim|natural|flattering|golden|ambient|diffused|dramatic|even|moody|low|bright)\s+(?:\w+\s+)?"
    r"(?:light|lights|shadows?)|deep shadows?|flash)\b", re.I)
_PERSON_EN = re.compile(
    r"\b(face|faces|hair|haired|eyes?|eyed|skin|skinned|body|build|tall|short|slim|slender|athletic|muscular|lips|nose|"
    r"cheek\w*|jaw\w*|brows?|eyebrows?|freckles?|tattoo\w*|scars?|beard\w*|stubble|moustache|mustache|makeup|lipstick|"
    r"woman|women|man|men|girl|boy|person|figure|teeth|ears?|neck|shoulders?|arms?|hands?|legs?|fingers?|claws?|skull|"
    r"head|horns?|antlers?|wings?|tail|fur|feathers|scales|robot|creature|monster|wearing|dress\w*|shirt|jacket|coat|"
    r"trousers|jeans|skirt|suit|gown|heels|boots|shoes|years?|aged?)\b", re.I)
_MODEL_JOB = re.compile(r"^(?:an?\s+)?(?:professional\s+)?(?:fashion\s+|runway\s+|top\s+|glamour\s+)?model$", re.I)
_PHOTO_PHRASE_EN = re.compile(
    r"\s*\b(?:(?:in|on|against|before)\s+(?:a|an|the)\s+(?:[\w-]+\s+){0,3}(?:studio|backdrop|background)(?:\s+(?:setting|background))?"
    r"|(?:a|an)\s+(?:[\w-]+\s+){0,2}(?:portrait|editorial|studio|fashion|beauty|glamour)\s+(?:photo(?:graph)?|shot|portrait)\s+of"
    r"|(?:under|with|in)\s+(?:[\w-]+\s+){0,2}(?:studio\s+)?(?:light|lighting))\b", re.I)
_PHOTO_RU = re.compile(r"(студи\w*|\bфон\b|\bфоне\b|фоном|софтбокс\w*|фотосесси\w*|фотограф\w*|съ[её]мк\w*|освещени\w*|"
                       r"\bсвет\b|\bсвете\b|\bсветом\b|подсветк\w*|журнальн\w*|глянц\w*|портретн\w*|\bкадр\w*|кинематограф\w*)", re.I)
_PERSON_RU = re.compile(r"(волос|глаз|кож|лиц|рост|высок|стройн|телосложени|губ|\bнос|веснушк|татуир|шрам|бород|щетин|"
                        r"макияж|помад|женщин|мужчин|девушк|парен|лет\b|плать|рубаш|куртк|костюм|туфл|сапог|брюк|юбк)", re.I)


def scene_look(text: str) -> str:
    """An actor's look (or outfit) as a scene's cast description: without the photo session's words (studio, backdrop,
    lighting, «editorial photo», «film still», «a professional fashion model»); the person's words stay as written.
    Russian too. Nothing to leave out: the text as it is."""
    if not text:
        return text or ""
    ru = bool(re.search(r"[а-яё]", text, re.I)) and not re.search(r"[a-z]{3}", text, re.I)
    photo, person = (_PHOTO_RU, _PERSON_RU) if ru else (_PHOTO_EN, _PERSON_EN)
    out = []
    for part in [p.strip() for p in text.split(",")]:
        if not part:
            continue
        if not ru and _MODEL_JOB.match(part):
            continue
        if photo.search(part):
            if not person.search(part):
                continue   # about the picture alone: «a high-end fashion editorial photo», «flattering studio light»
            if not ru:
                part = _PHOTO_PHRASE_EN.sub("", part).strip()
        out.append(part)
    cleaned = ", ".join(out).strip(" ,;")
    return cleaned if cleaned else text


def library_for(proj: dict, aid: str) -> Optional[Path]:
    """The library an actor of a project is looked up in: the project's series' own when the actor is there, else the
    global one (None). The graph and «В библиотеку» both use it."""
    if proj.get("series"):
        root = series_root(proj["series"])
        if exists(aid, root):
            return root
    return None


PIC_ORDER = {"face": ("face", "ref", "photo"), "body": ("ref", "photo", "face")}


def hero_data(d: dict, base: Optional[Path] = None, auto_body: bool = False) -> dict:
    """What a «Герой» node with `actor` is: the actor's look and outfit, their picture (an absolute path - the graph
    joins it to the project's folder, which leaves an absolute path as it is) and kind. A node without `actor`, or with a
    deleted one, is returned as it is. The picture: `pic` "face" (the face panel, else the look reference, else the photo)
    or "body" (the look reference - the whole figure - else the photo, else the face); without `pic` it is "body" when
    `auto_body` (the graph says the hero is the person of an outfit picture), else "face". `pic_used` is the choice made,
    `pic_kind` the kind of the file really taken."""
    aid = d.get("actor")
    if not aid or not exists(aid, base):
        return d
    a = get(aid, base)
    look, outfit = look_text(a)
    out = {**d, "en": look, "outfit_en": outfit, "ru": scene_look(a.get("look_ru") or "") or d.get("ru", ""),
           "outfit_ru": scene_look(a.get("outfit_ru") or "") or d.get("outfit_ru", "")}
    used = d["pic"] if d.get("pic") in PIC_ORDER else ("body" if auto_body else "face")
    # a hero with a picture of any kind has a picture
    pic = next(((w, p) for w in PIC_ORDER[used] if (p := image_path(aid, w, base)).exists()), None)
    out["photo"] = str(pic[1]) if pic else None
    out["pic_used"], out["pic_kind"] = used, (pic[0] if pic else None)
    if a.get("kind") and a["kind"] != "person":
        out["kind"] = a["kind"]
    elif "kind" in out:
        out.pop("kind")
    return out


# ---------------------------------------------------------------------------------------------------------------
# actors as a new video's cast (the home's autopilot, «Пошагово»: POST /api/projects, /api/clips)
# ---------------------------------------------------------------------------------------------------------------
MAX_CAST = 3   # a story's heroes (writer CAST_COUNT["several"])
MAX_CLIP = 1   # a clip's: character 1 is the singer (clip.photo, the singing scenes), the clip writer keeps one fixed hero
_FEMALE = re.compile(r"\b(woman|women|girl|lady|female|she|her|девушк\w*|женщин\w*|девочк\w*|она)\b", re.I)
_MALE = re.compile(r"\b(man|men|guy|boy|male|he|his|gentleman|парень|парн\w*|мужчин\w*|юнош\w*|мальчик\w*|он)\b", re.I)
_YEARS = re.compile(r"\b(\d{2})[- ]year[- ]old\b|\b(?:about|around|aged?|age of)\s+(\d{2})\b|\b(\d{2})\s+(?:years?|лет|года?)\b", re.I)
_DECADE = re.compile(r"\bin (?:her|his|their) (?:early |mid-?|late )?(\d)0s\b", re.I)


def picture_of(aid: str, base: Optional[Path] = None) -> Optional[Path]:
    """The actor's fullest picture: the look reference (full length in the chosen look), else the photo, else the face
    panel; None - no picture at all."""
    return next((p for w in ("ref", "photo", "face") if (p := image_path(aid, w, base)).exists()), None)


def needs_eyes(a: dict) -> bool:
    """No look text at all (neither English nor Russian): the writer describes the actor's picture (a vision model)."""
    return not (a.get("look_en") or "").strip() and not (a.get("look_ru") or "").strip()


def checked(ids: list, clip: bool = False, base: Optional[Path] = None) -> list[dict]:
    """The library actors a new video is asked to star (`ids` in cast order, the first the main hero): known, each once,
    at most MAX_CAST (a clip: MAX_CLIP), each with a picture. -> the actors; ValueError with the user's message."""
    ids = list(ids or [])
    most = MAX_CLIP if clip else MAX_CAST
    if len(ids) > most:
        raise ValueError(i18n.L("В клипе может быть только один актёр", "A clip takes only one actor") if clip
                         else i18n.L(f"Не больше {MAX_CAST} актёров", f"At most {MAX_CAST} actors"))
    if len(set(ids)) != len(ids):
        raise ValueError(i18n.L("Один актёр выбран дважды", "The same actor is chosen twice"))
    out = []
    for aid in ids:
        if not isinstance(aid, str) or not exists(aid, base):
            raise ValueError(i18n.L(f"Нет такого актёра в библиотеке: {aid}", f"No such actor in the library: {aid}"))
        a = get(aid, base)
        if not picture_of(aid, base):
            nm = a.get("name") or aid
            raise ValueError(i18n.L(f"У актёра «{nm}» нет картинки: добавьте фото в библиотеке",
                                    f"Actor «{nm}» has no picture: add a photo in the library"))
        out.append(a)
    return out


def unmention(text: str, names: list[str]) -> str:
    """The page's «@Имя» of a chosen actor becomes plain «Имя» before the text reaches the writer (longest names first:
    «@Маша Н.» before «@Маша»)."""
    for nm in sorted({n.strip() for n in names if n and n.strip()}, key=len, reverse=True):
        text = text.replace("@" + nm, nm)
    return text


def names_of(ids: list, base: Optional[Path] = None) -> list[str]:
    return [get(aid, base).get("name") or "" for aid in ids or [] if exists(aid, base)]


def gender_age(a: dict) -> tuple[str, int]:
    """(gender, age) of a person from their look text - an actor keeps neither; the first gender word wins, the age is
    «N-year-old» or «in her 30s» (0: not said). Not a person: ("other", 0)."""
    if (a.get("kind") or "person") != "person":
        return "other", 0
    text = f"{a.get('look_en') or ''} {a.get('look_ru') or ''}"
    f, m = _FEMALE.search(text), _MALE.search(text)
    gender = "female" if f and (not m or f.start() < m.start()) else "male" if m else "other"
    if y := _YEARS.search(text):
        age = int(next(g for g in y.groups() if g))
    elif d := _DECADE.search(text):
        age = int(d.group(1)) * 10 + 5
    else:
        age = 0
    return gender, age


def stamp(aid: str, base: Optional[Path] = None) -> str:
    """The actor's version as a project's copy of them sees it: their words (name, kind, look, outfit) and the pictures a
    copy takes (the fullest one and the face panel, by size and time). A project keeps the stamp it copied (`actor_v`): a
    stamp that differs now is «Обновить из Библиотеки» - the copy never changes by itself. Tries and the chosen look
    for pictures change nothing a copy takes, so they leave the stamp as it was. '' - no such actor."""
    if not exists(aid, base):
        return ""
    a = get(aid, base)
    parts: list = [a.get(k) or "" for k in ("name", "kind", "look_en", "look_ru", "outfit_en", "outfit_ru")]
    if a.get("loras"):   # the character LoRA a copy takes; an actor without one keeps the stamp it always had
        parts.append(a["loras"])
    full, face = picture_of(aid, base), image_path(aid, "face", base)
    for p in (full, face if face.exists() else None):
        if p:
            st = p.stat()
            parts += [p.name, st.st_size, st.st_mtime_ns]
    return hashlib.sha1(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:12]


def member_data(aid: str, base: Optional[Path] = None) -> tuple[dict, Optional[Path], Optional[Path]]:
    """An actor as a cast member's words, without its pictures: (the member, the fullest picture, the face panel when
    it is another file) - cast_member copies the two in; flow.cost points at them where they are (nothing copied)."""
    a = get(aid, base)
    d = hero_data({"actor": aid}, base)
    gender, age = gender_age(a)
    en = (d.get("en") or "").strip()
    c = {"name": (a.get("name") or "").strip(), "kind": a.get("kind") or "person", "gender": gender, "age": age,
         "en": en, "outfit_en": d.get("outfit_en") or "", "ru": d.get("ru") or "", "outfit_ru": d.get("outfit_ru") or "",
         "actor": aid, "from_actor": True, "actor_v": stamp(aid, base)}
    if a.get("loras"):   # the character LoRA travels with the copy (lora_catalog: the video takes it when its model matches)
        c["loras"] = a["loras"]
    if not en and c["ru"].strip():
        c["ru_dirty"] = True
    full = picture_of(aid, base)
    face = image_path(aid, "face", base)
    return c, full, face if face.exists() and full != face else None


def cast_member(aid: str, folder_: Path, base: Optional[Path] = None, tag: str = "") -> dict:
    """An actor as a project's cast member: the look, outfit and kind as a «Герой» node takes them (hero_data), the name,
    the id (`actor`: library.usage() finds the project by it), `from_actor` (the writer keeps the words, the autopilot
    draws no tries) and `actor_v` (the actor's stamp at the copy: «Обновить из Библиотеки» when it differs). The pictures
    are copied into the project's folder: `photo` - the fullest one (picture_of: the full-length look reference carries
    the outfit to the start frames), `face` - the face panel when it is another file (frames and the face audit take the
    face from it instead of cutting it out of the photo). `tag` goes into the files' names (a fresh copy beside an older
    one a running job may still read). No look text in English: the Russian goes into English (`ru_dirty`), no text at
    all - the writer describes the picture (writer._given_looks)."""
    c, full, face = member_data(aid, base)
    folder_.mkdir(parents=True, exist_ok=True)
    if full:
        shutil.copyfile(full, folder_ / f"{aid}{tag}.png")
        c["photo"] = f"{aid}{tag}.png"
    if face:
        shutil.copyfile(face, folder_ / f"{aid}{tag}_face.png")
        c["face"] = f"{aid}{tag}_face.png"
    return c


def cast_for(ids: list, folder_: Path, base: Optional[Path] = None) -> list[dict]:
    """The cast of a new video from library actors, in order (checked first)."""
    return [cast_member(aid, folder_, base) for aid in ids or []]


def from_hero(d: dict, folder_: Path, name: str = "", base: Optional[Path] = None) -> dict:
    """«В библиотеку»: a hero (a graph node's data or a cast member of a project; `folder_` is the project's folder) becomes
    an actor, its photo copied in as the actor's photo."""
    a = save({"name": name or d.get("title") or d.get("name") or d.get("ru") or "", "look_en": d.get("en", ""), "look_ru": d.get("ru", ""),
              "outfit_en": d.get("outfit_en", ""), "outfit_ru": d.get("outfit_ru", ""), "kind": d.get("kind") or "person",
              "voice_en": d.get("voice_en", ""), "voice_ru": d.get("voice_ru", "")}, base)
    from . import projects
    p = projects.node_file(folder_, d.get("photo"), True)   # the project's file or a Library picture, nothing else of the disk
    if p and p.exists():
        put_image(a["id"], "photo", p, base)
    return public(a, base)


# ---------------------------------------------------------------------------------------------------------------
# the sheet: prompts, graphs, the job
# ---------------------------------------------------------------------------------------------------------------
def who(a: dict) -> str:
    return "person" if a.get("kind", "person") == "person" else a["kind"]


def style_of(look: str, kind: str = "person") -> str:
    """The picture's style sentence: a drawn look in its own words (a frame look says its medium strongly), none - a plain photo."""
    lk = looks.LOOKS.get(look or "")
    if not lk or look == looks.AUTO:
        return "Photorealistic, natural light." if kind == "person" else "Photorealistic, natural light, sharp details."
    text = (lk.get("frame_en") or lk.get("style_en") or "").strip().rstrip(".")
    if not lk.get("live"):
        text = looks.unphoto(text)
    return text + "." if text else ""


def _appearance(a: dict) -> str:
    look, outfit = look_text(a)
    return ", ".join(x.rstrip(".") for x in (look, outfit) if x)


def source_prompt(a: dict) -> str:
    """A reference picture drawn from the look text alone (Krea 2), when the actor has no photo."""
    kind = who(a)
    # waist-up left the legs and shoes out: the turnaround then made them up (block heels for stilettos, ankle straps
    # on the wrists, 2026-12-08) - a person is drawn full length, head to toe
    pose = ("a full-length photo, head to toe, standing straight, facing the camera, arms relaxed at the sides, neutral "
            "expression, the feet and shoes fully in the frame") if kind == "person" else "a portrait, facing the camera"
    return (f"{pose[0].upper() + pose[1:]} of {_appearance(a)}. Only this one {kind} in the picture, a plain neutral background. "
            f"{style_of(a.get('look', ''), kind)} No text, no watermark.").replace("  ", " ")


def sheet_plan(a: dict, seed: int = 1) -> list[dict]:
    """The sheet's two panels as picture jobs: name (face / turn), prompt, size and seed. Both are drawn from the same
    reference (one hero in it); the prompt's «the person from the image» is the first reference picture."""
    kind = who(a)
    the = f"the {kind} from the image"
    style = style_of(a.get("look", ""), kind)
    outfit = (a.get("outfit_en") or "").strip().rstrip(".")
    in_ = f" in {outfit}" if outfit else ""
    # no outfit words in the face: "a short skirt and white sneakers" made FLUX.2 Klein draw the whole figure, the face
    # a few pixels (2026-11-09) - the turnaround carries the outfit
    face = (f"A tight close-up portrait of {the}: only the head and the top of the shoulders, the face fills most of the "
            f"frame, facing the camera, neutral expression, {BLACK}. {style}").strip()
    if kind == "animal":
        # «full body, standing ... outfit and shoes» stood a raven up like a gorilla (2026-12-10): an animal keeps its own
        # stance and anatomy, nothing human
        # the side view of a corgi grew a second head turned back into the front view (2026-12-10): three separate
        # animals with space between them, the side one wholly in profile
        turn = (f"A turnaround of {the}{in_}: three separate views of the same single animal in a row with empty space "
                f"between them, never touching or overlapping: the front view, the side view (the whole body in profile, "
                f"the head facing the same way as the body, one head, all its legs visible) and the back view. Each in its "
                f"natural stance as this animal really stands (on its own legs or feet, not upright like a person), real "
                f"animal anatomy and proportions, the same fur or feathers, colours and markings as in the image, each view "
                f"filling the height of the frame, {BLACK}. {style}").strip()
    else:
        turn = (f"A character turnaround of {the}{in_}: full body, standing, front, side and back views in a row, the same face, "
                f"hair, outfit and shoes as in the image, natural proportions, each figure filling the height of the frame, {BLACK}. {style}").strip()
    return [{"name": "face", "prompt": face, "w": FACE_SIZE[0], "h": FACE_SIZE[1], "seed": seed},
            {"name": "turn", "prompt": turn, "w": TURN_SIZE[0], "h": TURN_SIZE[1], "seed": seed}]


def sheet_graphs(a: dict, ref: str, seed: int = 1, prefix: str = "actor", loras: list[tuple[str, float]] = ()) -> dict[str, dict]:
    """The Klein graphs of the sheet's panels from the reference `ref` (a file in COMFY_INPUT): name -> node dict; `loras`
    [(name as the worker lists it, strength)] sit on both panels. The queue's job draws through picture.edit (it manages
    the model in memory and the actor's LoRA, pic_loras); this is the same graph, to look at and to test."""
    return {p["name"]: other_graphs.flux2_edit(p["prompt"], [ref], p["w"], p["h"], p["seed"], f"{prefix}_{p['name']}",
                                               config.FLUX2_UNET, config.FLUX2_CLIP, config.FLUX2_VAE, loras)
            for p in sheet_plan(a, seed)}


def reference(a: dict, base: Optional[Path] = None) -> Optional[Path]:
    """The picture the sheet is drawn from: a face drawn in the actor's look, else their photo; None - to be drawn."""
    for w in ("ref", "photo"):
        p = image_path(a["id"], w, base)
        if p.exists():
            return p
    return None


async def draw_sheet(job: jobs.Job, aid: str, base: Optional[Path] = None, seed: Optional[int] = None, skip_face: bool = False) -> dict:
    """«Нарисовать лист»: face.png and turn.png from the actor's reference. No photo: Krea 2 draws one from the look text
    first (photo.png, `photo_drawn`). `skip_face`: face.png is kept (a picked pair brought its own face). -> the actor (public)."""
    import random
    from . import picture
    a = get(aid, base)
    d = folder(aid, base)
    seed = seed or random.randrange(1, 2**31 - 1)
    ref = reference(a, base)
    if not ref:
        if not _appearance(a):
            raise EngineError(i18n.L("У актёра нет ни фото, ни описания внешности", "The actor has neither a photo nor a look"))
        job.progress["message"] = i18n.L("рисую образ по описанию", "drawing the figure from the look")
        sw, sh = SOURCE_SIZE.get(who(a), (1024, 1024))
        await picture.generate(job, source_prompt(a), seed, sw, sh, d / "photo.tmp.png", pic_loras(a, picture.text_family()))
        put_image(aid, "photo", d / "photo.tmp.png", base)
        (d / "photo.tmp.png").unlink(missing_ok=True)
        cur = get(aid, base)   # re-read: the actor may have been edited while the picture was drawn
        cur["photo_drawn"] = True
        _write(cur, base)
        ref = d / "photo.png"
    plan = [p for p in sheet_plan(a, seed) if not (skip_face and p["name"] == "face")]
    for k, p in enumerate(plan):
        job.progress["stage"] = "drawing"
        job.progress["message"] = i18n.L(f"панель {k + 1} из {len(plan)}", f"panel {k + 1} of {len(plan)}")
        tmp = d / f"{p['name']}.tmp.png"
        await picture.edit(job, p["prompt"], [ref], p["seed"], p["w"], p["h"], tmp, pic_loras(a, "flux2"))
        put_image(aid, p["name"], tmp, base)
        tmp.unlink(missing_ok=True)
    return public(get(aid, base), base)


PHOTO_MODELS = ("krea", "moss", "flux2", "flux3")   # what can draw an actor's photo from the look text, each by its own name


def photo_problem(model: str) -> Optional[str]:
    """Why the photo can't be drawn by `model` ("krea" - Krea 2, "moss" - MOSS Image, "flux2" / "flux3" - FLUX.2 / FLUX.3
    Klein), or None: its own files, whatever «Настройки» draw with."""
    from . import picture
    return picture.problem("krea2" if model == "krea" else model)


async def draw_photo(job: jobs.Job, aid: str, model: str = "krea", base: Optional[Path] = None, seed: Optional[int] = None) -> dict:
    """«Нарисовать фото» (an actor made from words): photo.png drawn from the look text by Krea 2 or MOSS Image (picture.generate) or by
    FLUX.2 / FLUX.3 Klein (picture.edit with no reference picture - the same graph, nothing to copy), with the actor's LoRA for
    that model (FLUX.3 has none). A new photo takes the old reference, face panel and sheet away (put_image); `photo_drawn` is set. -> the actor (public)."""
    import random
    from . import picture
    a = get(aid, base)
    model = model if model in PHOTO_MODELS else "krea"
    if not _appearance(a):
        raise EngineError(i18n.L("Нужно описание внешности: по нему рисуется фото", "A look description is needed: the photo is drawn from it"))
    seed = seed or random.randrange(1, 2**31 - 1)
    d = folder(aid, base)
    sw, sh = SOURCE_SIZE.get(who(a), (1024, 1024))
    job.progress["message"] = i18n.L("рисую фото по описанию", "drawing the photo from the look")
    tmp = d / "photo.tmp.png"
    if model in picture.EDIT_NAMES:
        await picture.edit(job, source_prompt(a), [], seed, sw, sh, tmp, pic_loras(a, model), model)
    else:
        await picture.generate(job, source_prompt(a), seed, sw, sh, tmp, pic_loras(a, model), "moss" if model == "moss" else "krea2")
    put_image(aid, "photo", tmp, base)
    tmp.unlink(missing_ok=True)
    cur = get(aid, base)   # re-read: the actor may have been edited while the picture was drawn
    cur["photo_drawn"] = True
    _write(cur, base)
    return public(cur, base)


# ---------------------------------------------------------------------------------------------------------------
# «Пробы»: the actor × looks
# ---------------------------------------------------------------------------------------------------------------
def pick_looks(keys) -> list[str]:
    """Up to four known looks, in order, each once."""
    out: list[str] = []
    for k in keys or []:
        if k in looks.LOOKS and k != looks.AUTO and k not in out:
            out.append(k)
    return out[:MAX_TRY_LOOKS]


def try_prompt(a: dict, look: str) -> str:
    # no outfit words, as in the face panel: "tights ... platform sandals" made Klein draw the whole figure small in the
    # square (2026-12-08), and a picked try becomes the face panel; the outfit reaches the sheet from its own text
    kind = who(a)
    return (f"The same {kind} as in the first image: exactly the same face, hair and identity. Redrawn as a tight close-up "
            f"portrait: only the head and the top of the shoulders, the face fills most of the frame, facing the camera, "
            f"neutral expression, {BLACK}. {style_of(look, kind)} Only this one character. No text, no watermark.")


def body_try_prompt(a: dict, look: str) -> str:
    """A try's full-length figure: the same character in the outfit, head to toe, the shoes in the frame."""
    kind = who(a)
    outfit = (a.get("outfit_en") or "").strip().rstrip(".")
    in_ = f" in {outfit}" if outfit else ""
    return (f"The same {kind} as in the first image: exactly the same face, hair and identity{in_}. Full length, head to toe, "
            f"standing, facing the camera, the feet and shoes fully in the frame, {BLACK}. {style_of(look, kind)} "
            f"Only this one character. No text, no watermark.")


async def tries(job: jobs.Job, aid: str, keys: list[str], seeds: int = TRY_SEEDS, base: Optional[Path] = None, frame: str = "both") -> dict:
    """«Пробы»: Klein redraws the actor in each of up to four looks × `seeds` seeds: `frame` "face" (a close-up from the face
    panel, else the reference), "body" (a full-length figure from the reference) or "both" (a pair with the same seed, one
    `pair` id). The files go into tries/ and actor.tries; one is chosen with pick_try. -> the actor (public)."""
    import random
    from . import picture
    a = get(aid, base)
    keys = pick_looks(keys)
    if not keys:
        raise EngineError(i18n.L("Выберите хотя бы один вид", "Pick at least one look"))
    frame = frame if frame in TRY_FRAMES else "both"
    ref = reference(a, base)
    face_p = image_path(aid, "face", base)
    face_src = next((p for p in (face_p, ref) if p and p.exists()), None)
    body_src = next((p for p in (ref, face_p) if p and p.exists()), None)
    if not face_src:
        raise EngineError(i18n.L("Сначала нужен лист или фото актёра", "The actor needs a sheet or a photo first"))
    d = folder(aid, base) / "tries"
    d.mkdir(exist_ok=True)
    seeds = max(1, min(int(seeds), 4))
    per = 2 if frame == "both" else 1
    total, k = len(keys) * seeds * per, 0
    for look in keys:
        for _ in range(seeds):
            seed = random.randrange(1, 2**31 - 1)
            tag = uuid.uuid4().hex[:6]
            pair = tag if frame == "both" else None
            for kind in (("face", "body") if frame == "both" else (frame,)):
                k += 1
                name = f"{look}_{tag}_{kind[0]}.png"
                job.progress["stage"] = "drawing"
                job.progress["message"] = i18n.L(f"проба {k} из {total}", f"try {k} of {total}")
                if kind == "face":
                    await picture.edit(job, try_prompt(a, look), [face_src], seed, FACE_SIZE[0], FACE_SIZE[1], d / name, pic_loras(a, "flux2"))
                else:
                    await picture.edit(job, body_try_prompt(a, look), [body_src], seed, BODY_SIZE[0], BODY_SIZE[1], d / name, pic_loras(a, "flux2"))
                cur = get(aid, base)
                e = {"file": name, "look": look, "seed": seed, "frame": kind}
                if pair:
                    e["pair"] = pair
                cur.setdefault("tries", []).append(e)
                _write(cur, base)
    return public(get(aid, base), base)


def try_path(aid: str, name: str, base: Optional[Path] = None) -> Path:
    if not re.match(r"^[A-Za-z0-9_-]+\.png$", name or ""):
        raise KeyError(name)
    return folder(aid, base) / "tries" / name


def pick_try_ex(aid: str, name: str, base: Optional[Path] = None) -> tuple[dict, bool]:
    """The chosen try becomes the actor's look: `look` is its look. A face try is the face panel and the reference the sheet
    is redrawn from (ref.png). A body try is the reference only (face.png stays: the sheet's face is drawn from it). Either
    picture of a pair: face.png = the pair's face, ref.png = the pair's body. The other tries are cleared.
    -> (the actor (public), whether face.png came from a pair and need not be redrawn)."""
    a = get(aid, base)
    tries_ = a.get("tries") or []
    t = next((x for x in tries_ if x.get("file") == name), None)
    p = try_path(aid, name, base)
    if not t or not p.exists():
        raise KeyError(name)
    a["look"] = t["look"]
    mate = next((x for x in tries_ if t.get("pair") and x.get("pair") == t["pair"] and x is not t and try_path(aid, x["file"], base).exists()), None)
    kept = False
    if mate:
        face_t, body_t = (t, mate) if (t.get("frame") or "face") == "face" else (mate, t)
        put_image(aid, "face", try_path(aid, face_t["file"], base), base)
        put_image(aid, "ref", try_path(aid, body_t["file"], base), base)
        kept = True
    elif (t.get("frame") or "face") == "body":
        put_image(aid, "ref", p, base)
    else:
        put_image(aid, "face", p, base)
        put_image(aid, "ref", p, base)
    _write(a, base)
    clear_tries(aid, base)
    return public(get(aid, base), base), kept


def pick_try(aid: str, name: str, base: Optional[Path] = None) -> dict:
    return pick_try_ex(aid, name, base)[0]


def remove_try(aid: str, name: str, base: Optional[Path] = None) -> None:
    """One try out: its entry and its file. KeyError - no such try."""
    a = get(aid, base)
    left = [x for x in a.get("tries") or [] if x.get("file") != name]
    if len(left) == len(a.get("tries") or []):
        raise KeyError(name)
    gone = next(x for x in a["tries"] if x.get("file") == name)
    for x in left:   # the other picture of a pair stays as a single try
        if gone.get("pair") and x.get("pair") == gone["pair"]:
            x.pop("pair", None)
    a["tries"] = left
    _write(a, base)
    try_path(aid, name, base).unlink(missing_ok=True)


def clear_tries(aid: str, base: Optional[Path] = None) -> None:
    a = get(aid, base)
    a["tries"] = []
    _write(a, base)
    shutil.rmtree(folder(aid, base) / "tries", ignore_errors=True)
