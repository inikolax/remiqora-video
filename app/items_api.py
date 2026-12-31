"""The items' HTTP side: the library (data/items/), the photo upload and the «Нарисовать по описанию» job in the studio's
queue. items.py does the work. A description is translated by the shared POST /api/actors/translate (only from a button)."""
from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import FileResponse
from PIL import Image
from pydantic import BaseModel, Field

from . import config, i18n, items, jobs, picture

router = APIRouter()
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
MAX_UPLOAD = 30 * 1024 * 1024   # a photo upload's size cap


def _get(iid: str) -> dict:
    try:
        return items.get(iid)
    except KeyError as e:
        raise HTTPException(404, i18n.L("Нет такого предмета", "No such item")) from e


def _refuse_while_drawing(iid: str) -> None:
    for j in list(jobs.JOBS.values()):
        if j.kind == "item_photo" and j.status in ("queued", "running") and j.params.get("item") == iid:
            raise HTTPException(409, i18n.L("Фото этого предмета сейчас рисуется — дождитесь или остановите задачу",
                                            "This item's photo is being drawn right now - wait for it or stop the job"))


class ItemBody(BaseModel):
    name: str = Field("", max_length=200)
    kind: str = "prop"
    desc_ru: str = Field("", max_length=2000)
    desc_en: str = Field("", max_length=2000)


@router.get("/api/items")
def items_list():
    return {"items": items.list_all(), "kinds": items.kinds_list()}


@router.post("/api/items")
def item_create(body: ItemBody):
    if not body.name.strip():
        raise HTTPException(400, i18n.L("Назовите предмет", "Name the item"))
    return items.public(items.save(body.model_dump()))


@router.put("/api/items/{iid}")
def item_update(iid: str, body: ItemBody):
    _get(iid)
    return items.public(items.save({**body.model_dump(), "id": iid}))


@router.delete("/api/items/{iid}")
def item_delete(iid: str):
    _get(iid)
    _refuse_while_drawing(iid)   # a drawing job would write into a folder that is gone
    items.delete(iid)
    return {"ok": True}


@router.get("/api/items/{iid}/image")
def item_image(iid: str):
    try:
        p = items.image_path(iid)
    except KeyError as e:
        raise HTTPException(404, i18n.L("Нет такого предмета", "No such item")) from e
    if not p.exists():
        raise HTTPException(404, i18n.L("Картинки нет", "No picture"))
    return FileResponse(p, headers={"Cache-Control": "no-cache"})


@router.post("/api/items/{iid}/photo")
async def item_photo(iid: str, file: UploadFile):
    """The item's photo (any picture of the thing)."""
    _get(iid)
    _refuse_while_drawing(iid)
    ext = Path(file.filename or "").suffix.lower()
    if ext not in IMAGE_EXT:
        raise HTTPException(400, i18n.L("Нужна картинка: png, jpg или webp", "A picture is needed: png, jpg or webp"))
    tmp = config.DATA_DIR / f"item_up_{uuid.uuid4().hex[:8]}{ext}"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    try:
        size = 0
        with open(tmp, "wb") as f:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(400, i18n.L("Файл больше 30 МБ", "The file is larger than 30 MB"))
                f.write(chunk)
        _refuse_while_drawing(iid)   # a job may have started while the file was uploading
        try:
            items.put_image(iid, tmp)
        except (OSError, ValueError, Image.DecompressionBombError) as e:
            raise HTTPException(400, i18n.L("Картинка не читается или слишком велика", "The picture can't be read or is too large")) from e
    finally:
        tmp.unlink(missing_ok=True)
    return items.public(_get(iid))


@router.post("/api/items/{iid}/draw-photo")
def item_draw_photo(iid: str):
    """«Нарисовать по описанию»: the photo drawn from the English description by Krea 2 (a job in the queue)."""
    a = _get(iid)
    if not (a.get("desc_en") or "").strip():
        raise HTTPException(400, i18n.L("Нужно описание по-английски: напишите его или переведите", "The description is needed in English: write it or translate it"))
    if why := picture.problem():
        raise HTTPException(400, why)
    _refuse_while_drawing(iid)
    return jobs.submit_task("item_photo", {"item": iid}, lambda job: items.draw_photo(job, iid), estimate=20).public()
