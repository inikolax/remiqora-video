"""The «Библиотека» page's server side: where a song or an actor is used (a cheap scan of the projects' json), the song
list, the heroes of the projects that are not actors yet (candidates), a photo's face check and the writer's translation
of an actor's text. The routes are in actors_api.py and clip_api.py; no GPU work here (the LLM calls run only from a
button)."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Optional

from . import actors, i18n, projects, shelf, song
from .engine.comfy import EngineError

MAX_CANDIDATES = 60
MIN_FACE_PX = 160
_ACTOR_TOKEN = re.compile(r"actor-[0-9a-f]{8}")
_SONG_TOKEN = re.compile(r"(?<![0-9a-f])[0-9a-f]{12}(?![0-9a-f])")

# (path, mtime_ns, size) -> (tokens, name, updated): a project's json is read again only when it changed
_scan_cache: dict[tuple, tuple] = {}


def _iso(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(ts)) if ts else ""


def _scan_file(p: Path) -> tuple[frozenset, str, float]:
    st = p.stat()
    key = (str(p), st.st_mtime_ns, st.st_size)
    hit = _scan_cache.get(key)
    if hit is None:
        text = p.read_text(encoding="utf-8", errors="replace")
        name, updated = "", 0.0
        if p.name == "project.json":
            try:
                d = json.loads(text)
                name, updated = str(d.get("name") or ""), float(d.get("updated") or 0)
            except (ValueError, TypeError):
                pass
        hit = (frozenset(_ACTOR_TOKEN.findall(text)) | frozenset(_SONG_TOKEN.findall(text)), name, updated)
        for k in [k for k in _scan_cache if k[0] == key[0]]:
            del _scan_cache[k]   # the older version of this file
        _scan_cache[key] = hit
    return hit


def usage() -> dict[str, list[dict]]:
    """token (an actor id or a song id) -> [{"project", "name"}] of the projects whose json files mention it. Files are
    cached by (mtime, size), so a list call after nothing changed reads no project."""
    out: dict[str, list[dict]] = {}
    root = projects.ROOT
    if not root.exists():
        return out
    for d in sorted(root.iterdir()):
        if not d.is_dir():
            continue
        tokens: set = set()
        name = d.name
        for p in d.glob("*.json"):
            try:
                t, nm, _ = _scan_file(p)
            except OSError:
                continue
            tokens |= t
            if p.name == "project.json" and nm:
                name = nm
        for t in tokens:
            out.setdefault(t, []).append({"project": d.name, "name": name})
    return out


def used_by(uses: dict, ident: str) -> list[dict]:
    return uses.get(ident, [])


# ---------------------------------------------------------------------------------------------------------------
# songs
# ---------------------------------------------------------------------------------------------------------------
def songs_list() -> list[dict]:
    root = song.SONGS
    if not root.exists():
        return []
    uses = usage()
    out = []
    for d in root.iterdir():
        if not d.is_dir() or not re.fullmatch(r"[0-9a-f]{12}", d.name) or not next(d.glob("song.*"), None):
            continue
        duration = None
        try:
            duration = float(json.loads((d / "analysis.json").read_text(encoding="utf-8")).get("duration"))
        except (OSError, ValueError, TypeError):
            pass
        meta = d / "meta.json"
        created = _iso((meta if meta.exists() else d).stat().st_mtime)
        has_lyrics = (d / "lyrics" / "lyrics.json").exists() or (d / "text.txt").exists()
        out.append({"id": d.name, "title": song.title_of(d.name), "name": song.name_of(d.name), "duration": duration,
                    "created": created, "has_lyrics": has_lyrics, "used": used_by(uses, d.name)})
    return sorted(out, key=lambda s: s["created"], reverse=True)


# ---------------------------------------------------------------------------------------------------------------
# actors: where used
# ---------------------------------------------------------------------------------------------------------------
def with_usage(items: list[dict], base: Optional[Path] = None) -> list[dict]:
    uses = usage()
    out = []
    for a in items:
        d = actors.folder(a["id"], base)
        out.append({**a, "used": used_by(uses, a["id"]), "has_sheet": (d / "turn.png").exists(), "has_photo": (d / "photo.png").exists()})
    return out


# ---------------------------------------------------------------------------------------------------------------
# candidates: heroes of the projects that are not in the library
# ---------------------------------------------------------------------------------------------------------------
def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def candidates(base: Optional[Path] = None) -> list[dict]:
    """Storyboard cast heroes and graph «Герой» nodes with a picture that no library actor is linked to: a graph node has
    no `actor`, or an actor that is gone; a hero whose look is the same as an actor's (it was taken with «В библиотеку»,
    that action does not mark its source) is counted as taken. Newest project first."""
    from . import graph
    taken = {_norm(a.get("look_en")) for a in actors.list_all(base) if _norm(a.get("look_en"))}
    root = projects.ROOT
    if not root.exists():
        return []
    projs = []
    trashed = shelf.trashed_ids()
    for f in root.glob("*/project.json"):
        if f.parent.name in trashed:
            continue
        try:
            projs.append((json.loads(f.read_text(encoding="utf-8")), f.parent))
        except (OSError, ValueError):
            continue
    projs.sort(key=lambda x: x[0].get("updated") or 0, reverse=True)
    out: list[dict] = []

    def add(proj: dict, folder: Path, d: dict, node: Optional[str], cast: Optional[int]) -> None:
        photo = d.get("photo")
        if not photo or not (folder / photo).exists():
            return
        if _norm(d.get("en")) and _norm(d.get("en")) in taken:
            return
        pid = proj["id"] if proj.get("id") else folder.name
        out.append({"project": pid, "project_name": proj.get("name") or pid, "node": node, "cast": cast,
                    "name": d.get("title") or d.get("name") or "", "kind": d.get("kind") or "person",
                    "look_ru": d.get("ru") or "", "look_en": d.get("en") or "",
                    "image": f"/api/projects/{pid}/files/{photo}", "updated": _iso(float(proj.get("updated") or 0))})

    for proj, folder in projs:
        if len(out) >= MAX_CANDIDATES:
            break
        for i, c in enumerate((proj.get("plan") or {}).get("cast") or []):
            if isinstance(c, dict) and not (c.get("actor") and actors.exists(str(c["actor"]), actors.library_for(proj, str(c["actor"])))):
                add(proj, folder, c, None, i)
        g = folder / "graph.json"
        if g.exists():
            try:
                nodes = json.loads(g.read_text(encoding="utf-8")).get("nodes") or []
            except (OSError, ValueError):
                nodes = []
            for n in nodes:
                if not isinstance(n, dict) or n.get("type") != "hero":
                    continue
                d = n.get("data") or {}
                aid = d.get("actor")
                if isinstance(aid, str) and aid and actors.exists(aid, actors.library_for(proj, aid)):
                    continue   # linked to a library actor
                add(proj, folder, d, n.get("id"), None)
    return out[:MAX_CANDIDATES]


# ---------------------------------------------------------------------------------------------------------------
# the photo check
# ---------------------------------------------------------------------------------------------------------------
def detect_faces(path: Path) -> list[tuple[int, int, int, int]]:
    """Face boxes (x, y, w, h in the picture's pixels) by YuNet on the CPU. Raises FileNotFoundError when the detector's
    model file is not there: it is never downloaded from here."""
    from . import checks
    model = checks.FACE_DIR / "yunet.onnx"
    if not model.exists():
        raise FileNotFoundError(str(model))
    import cv2
    img = checks.imread(path)
    if img is None:
        raise OSError("unreadable picture")
    h, w = img.shape[:2]
    k = 1600 / max(h, w)
    if k < 1:
        img = cv2.resize(img, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA)
    else:
        k = 1.0
    det = cv2.FaceDetectorYN_create(str(model), "", (img.shape[1], img.shape[0]), score_threshold=checks.FACE_MIN_SCORE)
    _, faces = det.detect(img)
    return [tuple(int(round(float(v) / k)) for v in f[:4]) for f in (faces if faces is not None else []) if f[-1] >= checks.FACE_MIN_SCORE]


def photo_check(path: Path, kind: str = "person") -> dict:
    """{"w", "h", "faces", "face_px", "ok", "notes"} for an actor's photo: how many faces, how big the largest one is."""
    from PIL import Image
    with Image.open(path) as im:
        w, h = im.size
    notes: list[dict] = []
    try:
        boxes = detect_faces(path)
    except Exception as e:  # noqa: BLE001 - a check is a bonus, never a blocker
        notes.append({"level": "warn", "text": i18n.L("Проверить лица не удалось: нет модели поиска лиц", "Faces could not be checked: the face detector's model is missing")
                      if isinstance(e, FileNotFoundError) else i18n.L("Проверить лица не удалось", "Faces could not be checked")})
        return {"w": w, "h": h, "faces": -1, "face_px": 0, "ok": False, "notes": notes}
    face_px = max((b[3] for b in boxes), default=0)
    if len(boxes) == 1:
        notes.append({"level": "ok", "text": i18n.L("Найдено одно лицо", "One face found")})
    elif not boxes and kind != "person":   # an animal, a robot, a creature: a missing human face is no fault
        notes.append({"level": "ok", "text": i18n.L("Лицо не ищем: это не человек", "No face check: not a person")})
        return {"w": w, "h": h, "faces": 0, "face_px": 0, "ok": True, "notes": notes}
    elif not boxes:
        notes.append({"level": "warn", "text": i18n.L("Лица не найдено. Если это животное или существо — всё в порядке", "No face found. If it is an animal or a creature, that is fine")})
    else:
        notes.append({"level": "warn", "text": i18n.L(f"Найдено лиц: {len(boxes)}. Выделите героя рамкой: «Вырезать героя»",
                                                      f"{len(boxes)} faces found. Select the hero with a box: «Cut the hero out»")})
    if boxes and face_px < MIN_FACE_PX:
        notes.append({"level": "warn", "text": i18n.L("Лицо мелкое: лист выйдет хуже, возьмите фото крупнее", "The face is small: the sheet will come out worse, take a bigger photo")})
    return {"w": w, "h": h, "faces": len(boxes), "face_px": face_px, "ok": len(boxes) == 1 and face_px >= MIN_FACE_PX, "notes": notes}


# ---------------------------------------------------------------------------------------------------------------
# translation of an actor's text (a button)
# ---------------------------------------------------------------------------------------------------------------
FIELD_WHAT = {"look": "the look of a {kind} (face, body, hair, notable features)", "outfit": "what a {kind} wears",
              "voice": "the voice of a {kind}"}


async def translate_text(text: str, to: str, field: str, kind: str = "person", model_id: Optional[str] = None) -> str:
    """The writer translates `text` of an actor's field into `to` ("en" / "ru"). A look written in Russian goes through the
    storyboard's rules (writer.translate_look); the rest is a plain faithful translation."""
    from .llm import client, writer
    if to == "en" and field == "look":
        return (await writer.translate_look(text, "", None, model_id, kind))["en"]
    client.use_lang(i18n.text_name())
    lang = "English" if to == "en" else "Russian"
    what = FIELD_WHAT[field].format(kind=kind)
    system = (f"You translate a short description ({what}) into natural {lang}. Keep every detail, add nothing, invent nothing, "
              "no names. For English: concrete visual words, as a picture prompt would have them.")
    async with client.session(model_id) as llm:
        d = await llm.chat_json(system, text.strip(), {"type": "object", "properties": {"text": {"type": "string"}},
                                                       "required": ["text"], "additionalProperties": False},
                                temperature=0.2, seed=1, max_tokens=800, step="translate")
    out = str(d.get("text", "")).strip()
    if not out:
        raise EngineError(i18n.L("Писатель ничего не вернул", "The writer returned nothing"))
    return out
