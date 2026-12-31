"""The library's shelf over the videos (projects): favourites, one category, tags, playlists and the studio's own trash
(docs/LIBRARY_PLAN.md). All of it lies in data/library.json, never in project.json: a star must not move a video to the
top of the list, and a running job writing project.json must not wipe it.

Every change is read -> change -> write under one lock. A file that cannot be understood is put aside, never written over.
An entry whose project is not on the disk is left out of the answers and stays until a delete for good."""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

from . import config, fsio, i18n, jobs, projects

MAX_TAGS, MAX_TAG, MAX_NAME = 12, 40, 60
MAX_CATEGORIES, MAX_PLAYLISTS, MAX_ITEMS = 100, 200, 1000
KINDS = ("categories", "playlists")

# the name of the file the last unreadable library.json was put aside as: the page says it
_broken: Optional[str] = None


class Error(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def path() -> Path:
    return config.DATA_DIR / "library.json"


def _empty() -> dict:
    return {"version": 1, "categories": [], "playlists": [], "videos": {}}


def _lock():
    return fsio.lock("library")


# ---------------------------------------------------------------------------------------------------------------
# the file
# ---------------------------------------------------------------------------------------------------------------
def _num(v) -> float:
    return v if isinstance(v, (int, float)) and v > 0 else 0


def _clean(raw) -> dict:
    """The file's content in the shape the code expects; raises ValueError when it is not a library at all."""
    if not isinstance(raw, dict) or not isinstance(raw.get("videos", {}), dict) \
            or not all(isinstance(raw.get(k, []), list) for k in KINDS):
        raise ValueError("not a library")
    data = _empty()
    for kind in KINDS:
        for x in raw.get(kind, []):
            if isinstance(x, dict) and isinstance(x.get("id"), str) and isinstance(x.get("name"), str):
                row = {"id": x["id"], "name": x["name"]}
                if kind == "playlists":
                    row["created"] = _num(x.get("created"))
                    row["items"] = list(dict.fromkeys(i for i in x.get("items") or [] if isinstance(i, str)))
                data[kind].append(row)
    for pid, v in raw.get("videos", {}).items():
        if isinstance(v, dict):
            tags = v.get("tags") if isinstance(v.get("tags"), list) else []
            data["videos"][pid] = {"fav": _num(v.get("fav")), "tags": [t for t in tags if isinstance(t, str) and t],
                                   "cat": v["cat"] if isinstance(v.get("cat"), str) else "", "trashed": _num(v.get("trashed"))}
    return data


def _read() -> dict:
    """Under the lock. A file that cannot be opened raises (writing over it would lose it); one that cannot be
    understood is renamed beside itself and an empty library is used."""
    global _broken
    p = path()
    try:
        text = fsio.read_text(p)
    except FileNotFoundError:
        return _empty()
    except UnicodeDecodeError:
        text = ""
    except OSError as e:
        raise Error(503, i18n.L(f"Файл библиотеки сейчас не читается: {e}", f"The library file cannot be read now: {e}")) from e
    try:
        return _clean(json.loads(text))
    except (ValueError, TypeError, RecursionError):
        aside = p.with_name(f"library.broken-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}.json")
        try:
            fsio.replace(p, aside)
        except OSError as e:
            raise Error(503, i18n.L(f"Файл библиотеки повреждён и занят: {e}", f"The library file is damaged and in use: {e}")) from e
        _broken = aside.name
        return _empty()


def load() -> dict:
    with _lock():
        return _read()


def _change(fn: Callable[[dict], object]):
    """Read, change with fn(data), write - under the lock. fn raising writes nothing."""
    with _lock():
        data = _read()
        out = fn(data)
        data["videos"] = {pid: v for pid, v in data["videos"].items() if v["fav"] or v["tags"] or v["cat"] or v["trashed"]}
        path().parent.mkdir(parents=True, exist_ok=True)
        fsio.write_json(path(), data)
        return out


def _entry(data: dict, pid: str) -> dict:
    return data["videos"].setdefault(pid, {"fav": 0, "tags": [], "cat": "", "trashed": 0})


# ---------------------------------------------------------------------------------------------------------------
# what the pages see
# ---------------------------------------------------------------------------------------------------------------
def existing() -> set[str]:
    return {f.parent.name for f in projects.ROOT.glob("*/project.json")}


def trashed_ids() -> set[str]:
    try:
        data = load()
    except Error:
        return set()
    return {pid for pid, v in data["videos"].items() if v["trashed"]}


def decorate(summaries: list[dict]) -> list[dict]:
    """The projects' cards with their fav / tags / cat; the trashed ones left out."""
    try:
        videos, cats = (d := load())["videos"], {c["id"] for c in d["categories"]}
    except Error:
        videos, cats = {}, set()
    out = []
    for s in summaries:
        v = videos.get(s["id"]) or {}
        if v.get("trashed"):
            continue
        cat = v.get("cat") or ""
        out.append({**s, "fav": bool(v.get("fav")), "tags": v.get("tags") or [], "cat": cat if cat in cats else ""})
    return out


def state() -> dict:
    data, here = load(), existing()
    live = {pid: v for pid, v in data["videos"].items() if pid in here and not v["trashed"]}
    trash = [pid for pid, v in data["videos"].items() if pid in here and v["trashed"]]
    gone = {pid for pid, v in data["videos"].items() if v["trashed"]}
    tags: dict[str, list] = {}   # lower -> [spelling, count]
    cats: dict[str, int] = {}
    for v in live.values():
        for t in v["tags"]:
            tags.setdefault(t.casefold(), [t, 0])[1] += 1
        cats[v["cat"]] = cats.get(v["cat"], 0) + 1
    lists = []
    for p in data["playlists"]:
        items = [i for i in p["items"] if i in here and i not in gone]
        lists.append({**p, "items": items, "count": len(items)})
    return {"categories": [{**c, "count": cats.get(c["id"], 0)} for c in data["categories"]],
            "playlists": lists,
            "tags": [{"name": n, "count": c} for _, (n, c) in sorted(tags.items())],
            "favorites": sum(1 for v in live.values() if v["fav"]),
            "trash": len(trash), "trashed": trash, "broken": _broken}


def trash_list() -> list[dict]:
    """The trashed videos' cards, the latest first."""
    out = []
    for pid, v in load()["videos"].items():
        if not v["trashed"]:
            continue
        try:
            s = projects.summary(projects.load(pid))
        except (projects.NotFound, OSError, ValueError, KeyError):
            continue
        out.append({**s, "fav": bool(v["fav"]), "tags": v["tags"], "cat": v["cat"], "trashed": v["trashed"]})
    return sorted(out, key=lambda s: s["trashed"], reverse=True)


# ---------------------------------------------------------------------------------------------------------------
# names
# ---------------------------------------------------------------------------------------------------------------
def _words(s: str) -> str:
    return " ".join("".join(ch for ch in str(s) if ch.isprintable() or ch.isspace()).split())


def _name(s: str) -> str:
    name = _words(s)
    if not name:
        raise Error(400, i18n.L("Введите название", "Enter a name"))
    if len(name) > MAX_NAME:
        raise Error(400, i18n.L(f"Название длиннее {MAX_NAME} знаков", f"The name is longer than {MAX_NAME} characters"))
    return name


def _tag(s: str) -> str:
    tag = _words(str(s).strip().lstrip("#"))
    if len(tag) > MAX_TAG:
        raise Error(400, i18n.L(f"Тег длиннее {MAX_TAG} знаков", f"A tag is longer than {MAX_TAG} characters"))
    return tag


def _find(data: dict, kind: str, ident: str) -> dict:
    for x in data[kind]:
        if x["id"] == ident:
            return x
    what = i18n.L("Нет такой категории", "No such category") if kind == "categories" else i18n.L("Нет такого плейлиста", "No such playlist")
    raise Error(404, what)


def _unique(data: dict, kind: str, name: str, but: str = "") -> None:
    if any(x["name"].casefold() == name.casefold() and x["id"] != but for x in data[kind]):
        raise Error(409, i18n.L(f"Уже есть: «{name}»", f"Already there: «{name}»"))


# ---------------------------------------------------------------------------------------------------------------
# categories and playlists
# ---------------------------------------------------------------------------------------------------------------
def create(kind: str, name: str) -> dict:
    name = _name(name)

    def put(data):
        _unique(data, kind, name)
        if len(data[kind]) >= (MAX_CATEGORIES if kind == "categories" else MAX_PLAYLISTS):
            raise Error(400, i18n.L("Слишком много: удалите лишние", "Too many: delete some first"))
        row = {"id": ("c-" if kind == "categories" else "p-") + uuid.uuid4().hex[:8], "name": name}
        if kind == "playlists":
            row.update(created=time.time(), items=[])
        data[kind].append(row)
        return row
    return _change(put)


def rename(kind: str, ident: str, name: str) -> None:
    name = _name(name)

    def put(data):
        row = _find(data, kind, ident)
        _unique(data, kind, name, ident)
        row["name"] = name
    _change(put)


def delete(kind: str, ident: str) -> None:
    def put(data):
        data[kind].remove(_find(data, kind, ident))
        if kind == "categories":   # its videos stay, without a category
            for v in data["videos"].values():
                if v["cat"] == ident:
                    v["cat"] = ""
    _change(put)


def _reordered(current: list[str], wanted: list[str]) -> list[str]:
    """`wanted` put into the places its ids hold in `current`: the ones the page does not see (trashed, missing) keep
    theirs; unknown ids are skipped."""
    known = set(current)
    order = [i for i in dict.fromkeys(wanted) if i in known]
    moved, it = set(order), iter(order)
    return [next(it) if i in moved else i for i in current]


def reorder(kind: str, order: list[str]) -> None:
    def put(data):
        by = {x["id"]: x for x in data[kind]}
        data[kind] = [by[i] for i in _reordered(list(by), order)]
    _change(put)


def reorder_items(ident: str, items: list[str]) -> None:
    def put(data):
        row = _find(data, "playlists", ident)
        row["items"] = _reordered(row["items"], items)
    _change(put)


# ---------------------------------------------------------------------------------------------------------------
# several videos at once
# ---------------------------------------------------------------------------------------------------------------
def _split(ids: list[str]) -> tuple[list[str], list[str]]:
    """(the projects that are there, the rest)"""
    here = existing()
    ids = list(dict.fromkeys(ids))
    return [i for i in ids if i in here], [i for i in ids if i not in here]


def bulk(ids: list[str], fav: Optional[bool] = None, cat: Optional[str] = None, add_tags: Optional[list[str]] = None,
         remove_tags: Optional[list[str]] = None, add_playlist: Optional[str] = None, remove_playlist: Optional[str] = None) -> dict:
    """One change for every id, all or nothing: a tag over the limit or an unknown category changes no video."""
    found, skipped = _split(ids)
    if ids and not found:
        raise Error(404, i18n.L("Проект не найден", "Project not found"))
    add = [t for t in (_tag(x) for x in add_tags or []) if t]
    drop = {t.casefold() for t in (_tag(x) for x in remove_tags or []) if t}

    def put(data):
        if cat:
            _find(data, "categories", cat)
        plus = _find(data, "playlists", add_playlist) if add_playlist else None
        minus = _find(data, "playlists", remove_playlist) if remove_playlist else None
        spelled: dict[str, str] = {}   # the spelling a tag already has wins: «Клип» and «клип» are one
        for v in data["videos"].values():
            for t in v["tags"]:
                spelled.setdefault(t.casefold(), t)
        now = time.time()
        for pid in found:
            v = _entry(data, pid)
            if fav is not None:
                v["fav"] = (v["fav"] or now) if fav else 0
            if cat is not None:
                v["cat"] = cat
            tags = [t for t in v["tags"] if t.casefold() not in drop]
            have = {t.casefold() for t in tags}
            for t in add:
                if t.casefold() not in have:
                    have.add(t.casefold())
                    tags.append(spelled.setdefault(t.casefold(), t))
            if add and len(tags) > MAX_TAGS:
                raise Error(400, i18n.L(f"Не больше {MAX_TAGS} тегов на ролик", f"No more than {MAX_TAGS} tags on a video"))
            v["tags"] = tags
        if plus is not None:
            plus["items"] += [i for i in found if i not in plus["items"]]
            if len(plus["items"]) > MAX_ITEMS:
                raise Error(400, i18n.L("Плейлист переполнен", "The playlist is full"))
        if minus is not None:
            minus["items"] = [i for i in minus["items"] if i not in found]
    _change(put)
    return {"changed": found, "skipped": skipped}


# ---------------------------------------------------------------------------------------------------------------
# the trash
# ---------------------------------------------------------------------------------------------------------------
def busy(pid: str) -> bool:
    return any(j.status in ("queued", "running") and j.params.get("project") == pid for j in list(jobs.JOBS.values()))


def busy_message() -> str:
    return i18n.L("Ролик сейчас в работе — удалить его можно, когда работа закончится",
                  "The video is being worked on: it can be deleted when the work is done")


def trash(ids: list[str]) -> dict:
    found, skipped = _split(ids)
    if ids and not found:
        raise Error(404, i18n.L("Проект не найден", "Project not found"))

    def put(data):
        if any(busy(pid) for pid in found):
            raise Error(409, busy_message())
        now = time.time()
        for pid in found:
            v = _entry(data, pid)
            v["trashed"] = v["trashed"] or now
    _change(put)
    return {"changed": found, "skipped": skipped}


def restore(ids: list[str]) -> dict:
    found, skipped = _split(ids)
    if ids and not found:
        raise Error(404, i18n.L("Проект не найден", "Project not found"))

    def put(data):
        for pid in found:
            if pid in data["videos"]:
                data["videos"][pid]["trashed"] = 0
    _change(put)
    return {"changed": found, "skipped": skipped}


def forget(*ids: str) -> None:
    """Deleted for good: its entry and its places in the playlists go."""
    def put(data):
        for pid in ids:
            data["videos"].pop(pid, None)
        for p in data["playlists"]:
            p["items"] = [i for i in p["items"] if i not in ids]
    _change(put)


def purge(ids: Optional[list[str]] = None) -> dict:
    """Trashed videos for good (projects.remove: into the Windows Recycle Bin), None - the whole trash. Only what is in
    the trash goes; one Windows refuses stays there and is named, the others still go."""
    trashed = trash_list()
    names = {s["id"]: s["name"] for s in trashed}
    wanted = list(names) if ids is None else list(dict.fromkeys(ids))
    removed, kept, deps = [], [], {}
    for pid in wanted:
        if pid not in names or pid not in trashed_ids():   # restored meanwhile: it stays
            continue
        if busy(pid):
            kept.append({"id": pid, "name": names[pid], "reason": busy_message()})
            continue
        try:
            for d in projects.remove(pid):
                deps[d["id"]] = d.get("name") or ""
        except OSError as e:
            kept.append({"id": pid, "name": names[pid], "reason": str(e)})
            continue
        removed.append(pid)
        forget(pid)
    return {"removed": removed, "kept": kept, "skipped": [i for i in wanted if i not in names],
            "shots_to": [{"id": i, "name": n} for i, n in deps.items() if i not in removed]}
