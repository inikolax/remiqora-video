"""The HTTP side of the library's shelf (app/shelf.py): favourites, categories, tags, playlists, the trash."""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import shelf

router = APIRouter()
Ids = Field(..., max_length=2000)


def _do(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except shelf.Error as e:
        raise HTTPException(e.status, e.message) from e


class IdsBody(BaseModel):
    ids: list[str] = Ids


class BulkBody(BaseModel):
    ids: list[str] = Ids
    fav: Optional[bool] = None
    cat: Optional[str] = Field(None, max_length=20)   # "" - no category
    add_tags: list[str] = Field([], max_length=50)
    remove_tags: list[str] = Field([], max_length=50)
    add_playlist: Optional[str] = Field(None, max_length=20)
    remove_playlist: Optional[str] = Field(None, max_length=20)


class NameBody(BaseModel):
    name: str = Field("", max_length=400)


class OrderBody(BaseModel):
    order: list[str] = Field(..., max_length=2000)


class ItemsBody(BaseModel):
    items: list[str] = Field(..., max_length=2000)


@router.get("/api/shelf")
def shelf_state():
    return _do(shelf.state)


@router.post("/api/shelf/videos")
def shelf_videos(body: BulkBody):
    return _do(shelf.bulk, body.ids, fav=body.fav, cat=body.cat, add_tags=body.add_tags, remove_tags=body.remove_tags,
               add_playlist=body.add_playlist, remove_playlist=body.remove_playlist)


@router.get("/api/shelf/trash")
def shelf_trash_list():
    return {"projects": _do(shelf.trash_list)}


@router.post("/api/shelf/trash")
def shelf_trash(body: IdsBody):
    return _do(shelf.trash, body.ids)


@router.post("/api/shelf/restore")
def shelf_restore(body: IdsBody):
    return _do(shelf.restore, body.ids)


@router.post("/api/shelf/purge")
def shelf_purge(body: IdsBody):
    return _do(shelf.purge, body.ids)


@router.post("/api/shelf/empty")
def shelf_empty():
    return _do(shelf.purge, None)


Kind = Literal["categories", "playlists"]


@router.post("/api/shelf/{kind}")
def shelf_create(kind: Kind, body: NameBody):
    return _do(shelf.create, kind, body.name)


@router.put("/api/shelf/playlists/{ident}/items")
def shelf_items(ident: str, body: ItemsBody):
    _do(shelf.reorder_items, ident, body.items)
    return {"ok": True}


@router.put("/api/shelf/{kind}")
def shelf_reorder(kind: Kind, body: OrderBody):
    _do(shelf.reorder, kind, body.order)
    return {"ok": True}


@router.put("/api/shelf/{kind}/{ident}")
def shelf_rename(kind: Kind, ident: str, body: NameBody):
    _do(shelf.rename, kind, ident, body.name)
    return {"ok": True}


@router.delete("/api/shelf/{kind}/{ident}")
def shelf_delete(kind: Kind, ident: str):
    _do(shelf.delete, kind, ident)
    return {"ok": True}
