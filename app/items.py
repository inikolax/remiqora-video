"""Items: a library of things with a photo (data/items/<id>/), clothes (top, shoes, a bag...) and props (a guitar, a cup,
a car). Made on the pattern of actors.py. An item is `item.json` + `photo.png` (uploaded, or drawn from the English
description by Krea 2 through the studio's queue: items_api.py submits draw_photo).

The graph's «Предмет» node and the home page's pickers take an item through role() and node_data().
"""
from __future__ import annotations

import json
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Optional

from . import config, fsio, i18n, jobs
from .engine.comfy import EngineError

# kind -> (ru, en, group); the order is the order of the picker. group "clothes" is worn, "props" is held or placed in the shot
KINDS: dict[str, tuple[str, str, str]] = {
    "top": ("Верх", "Top", "clothes"),
    "bottom": ("Низ", "Bottom", "clothes"),
    "dress": ("Платье или костюм", "Dress or suit", "clothes"),
    "jacket": ("Верхняя одежда", "Outerwear", "clothes"),
    "shoes": ("Обувь", "Shoes", "clothes"),
    "hat": ("Головной убор", "Headwear", "clothes"),
    "glasses": ("Очки", "Glasses", "clothes"),
    "bag": ("Сумка", "Bag", "clothes"),
    "accessory": ("Аксессуар", "Accessory", "clothes"),
    "prop": ("Предмет", "Object", "props"),
}
GROUP = {k: v[2] for k, v in KINDS.items()}
GROUPS = ("clothes", "props")
TEXT_FIELDS = ("name", "desc_ru", "desc_en")
PHOTO_SIZE = (1024, 1024)
_ID = re.compile(r"^[A-Za-z0-9_-]{1,48}$")


def kinds_list() -> list[dict]:
    return [{"id": k, "ru": v[0], "en": v[1], "group": v[2]} for k, v in KINDS.items()]


# ---------------------------------------------------------------------------------------------------------------
# the store
# ---------------------------------------------------------------------------------------------------------------
def root() -> Path:
    return config.DATA_DIR / "items"


def folder(iid: str) -> Path:
    if not _ID.match(iid or ""):
        raise KeyError(iid)
    return root() / iid


def image_path(iid: str) -> Path:
    return folder(iid) / "photo.png"


def _clean(a: dict, old: Optional[dict] = None) -> dict:
    out = dict(old or {})
    for k in TEXT_FIELDS:
        if k in a or k not in out:
            out[k] = str(a.get(k) or "").strip()[:2000 if k != "name" else 200]
    kind = a.get("kind", out.get("kind", "prop"))
    out["kind"] = kind if kind in KINDS else "prop"
    return out


def get(iid: str) -> dict:
    p = folder(iid) / "item.json"
    if not p.exists():
        raise KeyError(iid)
    return json.loads(fsio.read_text(p))


def exists(iid: str) -> bool:
    try:
        return (folder(iid) / "item.json").exists()
    except KeyError:
        return False


def _write(a: dict) -> dict:
    d = folder(a["id"])
    d.mkdir(parents=True, exist_ok=True)
    fsio.write_json(d / "item.json", a)   # unique temp + a retry while Windows holds the file
    return a


def save(a: dict) -> dict:
    """Create (no id, or an unknown one) or update an item; only the known fields are kept."""
    iid = a.get("id")
    old = get(iid) if iid and exists(iid) else None
    new = _clean(a, old)
    if not old:
        new["id"] = iid if iid and _ID.match(iid) else "item-" + uuid.uuid4().hex[:8]
        new["created"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return _write(new)


def delete(iid: str) -> None:
    d = folder(iid)
    if d.exists():
        shutil.rmtree(d)


def public(a: dict) -> dict:
    """The item for the page: the photo's age (a redrawn photo must not stay cached) and the group."""
    p = folder(a["id"]) / "photo.png"
    images = {"photo": int(p.stat().st_mtime)} if p.exists() else {}
    return {**a, "images": images, "group": GROUP.get(a.get("kind"), "props")}


def list_all() -> list[dict]:
    r = root()
    out = []
    for p in sorted(r.glob("*/item.json")) if r.exists() else []:
        try:
            out.append(public(json.loads(fsio.read_text(p))))
        except (OSError, ValueError, KeyError):
            continue
    return sorted(out, key=lambda a: (a.get("name") or "").lower())


def put_image(iid: str, src: Path) -> Path:
    """Copy a picture (any format PIL reads) in as the item's PNG."""
    from PIL import Image
    dest = image_path(iid)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as im:
        im.convert("RGB").save(dest)
    return dest


# ---------------------------------------------------------------------------------------------------------------
# for the graph and the home page
# ---------------------------------------------------------------------------------------------------------------
def role(kind: str) -> str:
    """The role of the item in the «Собрать одежду» builder (graph.OUTFIT_ROLES): the kind for clothes; "" for a prop
    (it is in the shot, not on the body)."""
    return kind if GROUP.get(kind) == "clothes" else ""


def node_data(d: dict) -> dict:
    """What an «Предмет» node with `item` is: the item's name as `title`, `kind`, `desc_en` and `photo` (an absolute path;
    the graph joins it to the project's folder, which leaves an absolute path as it is). A node without `item`, or with a
    deleted one, is returned as it is."""
    iid = d.get("item")
    if not iid or not exists(iid):
        return d
    a = get(iid)
    p = image_path(iid)
    return {**d, "title": a.get("name") or d.get("title", ""), "kind": a.get("kind") or "prop",
            "desc_en": a.get("desc_en") or "", "desc_ru": a.get("desc_ru") or "", "photo": str(p) if p.exists() else None}


def photo_prompt(a: dict) -> str:
    desc = (a.get("desc_en") or "").strip().rstrip(".")
    whole = "the whole object visible" if GROUP.get(a.get("kind")) == "props" else "the whole piece visible"
    return (f"Product photo of {desc}, on a plain light grey surface, soft even studio light, {whole}, "
            f"nobody in the picture, no text.")


async def draw_photo(job: jobs.Job, iid: str, seed: Optional[int] = None) -> dict:
    """«Нарисовать по описанию»: photo.png drawn from desc_en by Krea 2 (picture.generate). -> the item (public)."""
    import random
    from . import picture
    a = get(iid)
    if not (a.get("desc_en") or "").strip():
        raise EngineError(i18n.L("Нужно описание по-английски: по нему рисуется фото", "An English description is needed: the photo is drawn from it"))
    seed = seed or random.randrange(1, 2**31 - 1)
    job.progress["message"] = i18n.L("рисую фото предмета", "drawing the item's photo")
    tmp = folder(iid) / "photo.tmp.png"
    await picture.generate(job, photo_prompt(a), seed, PHOTO_SIZE[0], PHOTO_SIZE[1], tmp)
    put_image(iid, tmp)
    tmp.unlink(missing_ok=True)
    return public(get(iid))   # re-read: the item may have been edited while the picture was drawn


# ---------------------------------------------------------------------------------------------------------------
# a video's items (the home's «Предмет», the autopilot's `items`): clothes worn by the first hero, props in the shots
# ---------------------------------------------------------------------------------------------------------------
MAX_ITEMS = 4
ORD = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh")
# a description's first words that are not the thing itself («a pair of black boots» -> «boots»)
_COUNT_WORDS = {"pair", "pairs", "set", "sets", "piece", "pieces", "bunch", "kind", "sort"}
_HEAD_CUT = re.compile(r"\s*(?:,|;|\.|:|\(|\bwith\b|\bwhich\b|\bthat\b|\bfeaturing\b|\bmade\b|\bin\b|\bon\b|\bfor\b|\bfrom\b)\s*", re.I)


def checked(ids: list) -> list[dict]:
    """The Library items a new video is asked to have (`ids`, in the user's order): known, each once, at most MAX_ITEMS,
    each with a photo. -> the items; ValueError with the user's message."""
    ids = list(ids or [])
    if len(ids) > MAX_ITEMS:
        raise ValueError(i18n.L(f"В ролике не больше {MAX_ITEMS} предметов", f"A video takes at most {MAX_ITEMS} items"))
    if len(set(map(str, ids))) != len(ids):
        raise ValueError(i18n.L("Один предмет выбран дважды", "The same item is chosen twice"))
    out = []
    for iid in ids:
        if not isinstance(iid, str) or not exists(iid):
            raise ValueError(i18n.L(f"Нет такого предмета в Библиотеке: {iid}", f"No such item in the library: {iid}"))
        a = get(iid)
        if not image_path(iid).exists():
            nm = a.get("name") or iid
            raise ValueError(i18n.L(f"У предмета «{nm}» нет фото: добавьте его в Библиотеке",
                                    f"Item «{nm}» has no photo: add one in the library"))
        out.append(a)
    return out


def plan_item(a: dict, photo: Optional[str] = None) -> dict:
    """An item as a plan keeps it (plan["items"]): what the writer and the frames need; `photo` - its file in the
    project's folder (none on a graph's plan: the «Предмет» node gives it)."""
    kind = a.get("kind") if a.get("kind") in KINDS else "prop"
    x = {"id": a.get("id") or a.get("item") or "", "name": (a.get("name") or a.get("title") or "").strip(), "kind": kind,
         "group": GROUP[kind], "desc_en": (a.get("desc_en") or "").strip()}
    if photo:
        x["photo"] = photo
    return x


def items_for(ids: list, folder_: Path) -> list[dict]:
    """The items of a new video (checked first), in order, their photos copied into the project's folder as <id>.png."""
    folder_.mkdir(parents=True, exist_ok=True)
    out = []
    for iid in ids or []:
        shutil.copyfile(image_path(iid), folder_ / f"{iid}.png")
        out.append(plan_item(get(iid), f"{iid}.png"))
    return out


def clothes(plan: dict) -> list[dict]:
    return [x for x in plan.get("items") or [] if isinstance(x, dict) and x.get("group") == "clothes"]


def props(plan: dict) -> list[dict]:
    return [x for x in plan.get("items") or [] if isinstance(x, dict) and x.get("group") == "props"]


def _lower_first(s: str) -> str:
    s = (s or "").strip()
    return s[0].lower() + s[1:] if len(s) > 1 and s[0].isupper() and not s[1].isupper() else s


def _piece(x: dict) -> str:
    return _lower_first((x.get("desc_en") or "").strip().rstrip(".")) or _lower_first(x.get("name") or "")


# the hero's own pieces a worn item takes the place of: by the item's kind, the words of the same role (a dress also
# takes the top and the bottom, a top or a bottom the dress) - an actor's «black cocktail dress, black heels» stayed beside
# a polka-dot dress item, two dresses in every «Wearing ...» (GPU test 2026-12-11)
_ROLE_WORDS = {
    "dress": (r"dress|gown|jumpsuit|overalls|\bsuit\b", r"плать|сарафан|комбинезон|костюм"),
    "top": (r"shirt|blouse|\btop\b|sweater|jumper|hoodie|\btee\b|tank|turtleneck|camisole|corset|bodysuit",
            r"рубаш|блуз|футболк|свитер|\bтоп|кофт|худи|майк|водолазк"),
    "bottom": (r"trousers|jeans|skirt|shorts|pants|leggings|slacks", r"брюк|джинс|юбк|шорт|штан|леггинс"),
    "shoes": (r"heels|shoes|boots|sneakers|trainers|sandals|loafers|pumps|\bflats\b|stilettos|slippers",
              r"туфл|ботин|сапог|кроссов|\bкед|сандал|босонож|лодочк|тапоч"),
    "hat": (r"\bhat\b|\bcap\b|beanie|beret|headband", r"шапк|шляп|кепк|берет|панам"),
    "glasses": (r"glasses|spectacles|goggles", r"очк"),
    "jacket": (r"jacket|coat|blazer|parka|cardigan|trench", r"куртк|пальто|пиджак|жакет|плащ|тренч|кардиган"),
    "bag": (r"\bbag\b|backpack|purse|handbag|clutch", r"сумк|рюкзак"),
}
_TAKES = {"dress": ("dress", "top", "bottom"), "top": ("top", "dress"), "bottom": ("bottom", "dress")}


def _without_replaced(text: str, kinds: set, ru: bool, keep: list[str]) -> str:
    """The outfit text without the comma-separated pieces a worn item of `kinds` replaces (the items' own words in
    `keep` stay: dress() runs again on its own result)."""
    roles = {r for k in kinds for r in _TAKES.get(k, (k,)) if r in _ROLE_WORDS}
    if not roles:
        return text
    rx = re.compile("|".join(_ROLE_WORDS[r][1 if ru else 0] for r in roles), re.I)
    kept = {w.lower() for w in keep if w}
    parts = [p.strip() for p in (text or "").split(",")]
    return ", ".join(p for p in parts if p and (p.lower() in kept or not rx.search(p)))


def dress(plan: dict) -> None:
    """The clothes items onto the first hero (cast[0], whatever kind): their English descriptions added to the outfit
    (and the names to the Russian one), each once - so the scenes' «Wearing ...» and the frames say them; the hero's own
    pieces they take the place of go (_without_replaced). A plan without items, or without people: nothing."""
    cast = plan.get("cast") or []
    worn = clothes(plan)
    if not worn or not cast or plan.get("mode") == "none" or not isinstance(cast[0], dict):
        return
    c = cast[0]
    kinds = {x.get("kind") for x in worn}
    for key, words in (("outfit_en", [_piece(x) for x in worn]), ("outfit_ru", [(x.get("name") or "").strip() for x in worn])):
        now = _without_replaced((c.get(key) or "").strip(), kinds, key == "outfit_ru", words)
        add = [w for w in words if w and w.lower() not in now.lower()]
        c[key] = (now.rstrip(" .,;") + ", " if now and add else now) + ", ".join(add)
    c["items_worn"] = [x.get("id") for x in worn]


def head(x: dict) -> str:
    """The word a prop is called by in English: the last word before the description's details («a red electric guitar
    with a white pickguard» -> «guitar», «a pair of black boots» -> «boots»); "" when there is none."""
    first = _HEAD_CUT.split((x.get("desc_en") or "").strip(), maxsplit=1)[0]
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z'-]*", first)]
    if " of " in f" {first.lower()} ":
        before, after = re.split(r"\bof\b", first, maxsplit=1, flags=re.I)
        bw = re.findall(r"[A-Za-z][A-Za-z'-]*", before)
        if bw and bw[-1].lower() in _COUNT_WORDS:
            words = re.findall(r"[A-Za-z][A-Za-z'-]*", after)
        else:
            words = bw
    return words[-1].lower() if words else ""


def _stems(name: str) -> list[str]:
    """The name's words as stems that survive a Russian ending («гитара» -> «гита»: «гитару», «гитарой»)."""
    out = []
    for w in re.findall(r"\w+", (name or "").lower().replace("ё", "е")):
        if len(w) >= 3:
            out.append(w if len(w) <= 3 else w[:max(3, len(w) - 2)])
    return out


def mentions(x: dict, s: dict) -> bool:
    """The scene names the prop: its name (any ending) in the scene's Russian text or actions, or its English word
    (head; a plural too) in them, case-insensitive."""
    text = " ".join([str(s.get("ru") or ""), *[str(b) for b in s.get("beats_en") or []]]).lower().replace("ё", "е")
    if not text.strip():
        return False
    for st in _stems(x.get("name") or ""):
        if re.search(rf"(?<!\w){re.escape(st)}", text):
            return True
    h = head(x)
    return bool(h) and len(h) >= 3 and re.search(rf"(?<!\w){re.escape(h)}(?:e?s)?(?!\w)", text) is not None


# a sentence that puts a prop down somewhere, away from the people: «The bouquet lies on the bench.»
_PLACED = re.compile(r"\b(lies|lying|laid|rests|resting|left behind|placed|is put|sits on|sitting on|hangs|hanging|"
                     r"on the (?:table|bench|floor|ground|chair|shelf|sand|grass|bed|sofa|windowsill|counter|steps?)|in a vase)\b", re.I)
_SOMEONE = re.compile(r"\b(she|he|her|his|him|they|their|them|hands?|fingers?|arms?|heroine|hero|woman|man|girl|boy|"
                      r"singer|character \d)\b", re.I)


def placed(x: dict, plan: dict) -> bool:
    """The writer put the prop down somewhere: an action naming it, without anyone in it, says it lies, stands or hangs
    there («The bouquet lies on the bench.»)."""
    for s in plan.get("scenes") or []:
        for b in (s.get("beats_en") or []) if isinstance(s, dict) else []:
            if b and mentions(x, {"beats_en": [b]}) and _PLACED.search(b) and not _SOMEONE.search(b):
                return True
    return False


def unplaced(plan: dict) -> list[dict]:
    """The props the first hero has with them in every frame of theirs: all but those the writer put down somewhere away
    from the people (placed) - GPU test 2026-12-11: a bouquet wired to the clip writer was named in a few inserts and
    one close-up of her hands, and no frame of her singing had it. A prop placed elsewhere is drawn only where a scene
    names it. A plan without people or scenes: []."""
    scenes = [s for s in plan.get("scenes") or [] if isinstance(s, dict)]
    if not scenes or plan.get("mode") == "none" or not plan.get("cast"):
        return []
    return [x for x in props(plan) if not placed(x, plan)]


def in_frame(plan: dict, s: dict, wearer: bool) -> list[dict]:
    """The items a scene's start frame gets as pictures, in the plan's order: the clothes when the first hero is in the
    frame (`wearer`), the props the scene names - and with the first hero the props they have with them (unplaced)."""
    free = {id(x) for x in unplaced(plan)} if wearer else set()
    return [x for x in plan.get("items") or [] if isinstance(x, dict)
            and ((x.get("group") == "clothes" and wearer) or (x.get("group") == "props" and (mentions(x, s) or id(x) in free)))]


def carry(plan: dict) -> None:
    """The props the first hero has with them (unplaced) go into their outfit as carried («holding a bouquet of ...»): every
    scene's prompt with them says it (prompts.split_outfit: their own items) and their frames get the prop's picture
    (in_frame). Each once; `items_carried` keeps their ids. Nothing to carry: the plan as it is."""
    cast = plan.get("cast") or []
    free = unplaced(plan)
    if not free or not cast or not isinstance(cast[0], dict):
        return
    c = cast[0]
    for key, words in (("outfit_en", [f"holding {_piece(x)}" for x in free if _piece(x)]),
                       ("outfit_ru", [f"в руках {(x.get('name') or '').strip()}" for x in free if (x.get("name") or "").strip()])):
        now = (c.get(key) or "").strip()
        add = [w for w in words if w.lower() not in now.lower()]
        if add:
            c[key] = (now.rstrip(" .,;") + ", " if now else "") + ", ".join(add)
    c["items_carried"] = [x.get("id") for x in free]


def label(x: dict) -> str:
    """How an English prompt calls a prop: its name when it is in Latin letters, else its English word, else «object»."""
    nm = (x.get("name") or "").strip()
    if nm and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 '\-]{0,40}", nm):
        return nm.lower()
    return head(x) or "object"


def phrase(x: dict, k: int) -> str:
    """The frame prompt's words for an item in image k (0-based): the clothes by their role (graph.OUTFIT_ROLES, the
    «Собрать одежду» phrases), a prop by its label."""
    img = ORD[k] if k < len(ORD) else f"{k + 1}th"
    r = role(x.get("kind") or "")
    if r:
        from .graph import OUTFIT_ROLES
        ph = next((p for rr, _, p in OUTFIT_ROLES if rr == r), "the piece of clothing from the {img} image")
        return ph.format(img=img)
    return f"the {label(x)} from the {img} image"


def frame_lines(things: list[dict], first: int, wearer: Optional[str], held: bool = True) -> str:
    """The frame prompt's sentences for the items given as images from index `first` on: «The heroine wears the jacket
    or coat from the third image, worn over the top.», «The guitar from the fourth image is in the picture: exactly the
    same object, held or placed as the scene says.» (`held` False - a frame without people: placed)."""
    worn, out = [], []
    how = "held or placed as the scene says" if held else "placed as the scene says"
    for k, x in enumerate(things):
        ph = phrase(x, first + k)
        if x.get("group") == "clothes":
            if wearer:
                worn.append(ph)
        else:
            out.append(f"{ph[:1].upper()}{ph[1:]} is in the picture: exactly the same object, {how}.")
    if worn:
        out.insert(0, f"{wearer} wears " + (worn[0] if len(worn) == 1 else "; ".join(worn[:-1]) + "; and " + worn[-1]) + ".")
    return " ".join(out)


def writer_lines(plan: dict) -> str:
    """The writer's brief about the video's items (English, as the rules are): the clothes the first hero wears, the
    props to show where they fit. "" without items - an older plan's brief stays word for word."""
    worn, things = clothes(plan), props(plan)
    out = []
    if worn and plan.get("mode") != "none":
        out.append("Character 1 wears these clothes of the user's in every scene: " + "; ".join(_piece(x) for x in worn)
                   + ". The code adds them to character 1's outfit_en: do not repeat them there, choose the rest of the "
                   "outfit to go with them (no second piece of the same kind).")
    if things:
        rows = "; ".join(f"«{x.get('name') or head(x)}» - {_piece(x)}" for x in things)
        keys = ", ".join(f"«{head(x)}»" for x in things if head(x))
        where = ("They must be seen: by default character 1 has them in every scene they are in (in the hands, carried, or "
                 "placed beside them) - name each one in the actions of those scenes; put one elsewhere only when the story "
                 "says so" if plan.get("mode") != "none" else "They must be seen: name each one in the actions of the scenes it is in")
        from .llm import client
        in_ru = "the Russian text" if client.lang() == "Russian" else "local"   # the writer's field for the user (client.neutral)
        out.append(f"The video has these objects of the user's: {rows}. {where}. Call each one the same way "
                   "every time" + (f" (in English by its word: {keys}; in {in_ru} by its name)." if keys
                                   else f" (in {in_ru} by its name)."))
    return ("\n".join(out) + "\n") if out else ""


def of_nodes(nodes: list[dict]) -> list[dict]:
    """A graph's «Предмет» nodes (their data already through node_data) as a plan's items, with the node's id (`node`)
    and the photo's absolute path; a node without an item or a photo is left out."""
    out = []
    for n in nodes:
        d = n.get("data") or {}
        if n.get("type") == "item" and d.get("item") and d.get("photo") and "kind" in d:
            out.append({**plan_item({**d, "id": d["item"]}, d["photo"]), "node": n["id"]})
    return out
