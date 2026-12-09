"""笔记图片上传：白名单 + 大小限制 + UUID 重命名（不使用原始文件名，防路径穿越）。"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.config import MAX_UPLOAD_BYTES, UPLOAD_DIR

router = APIRouter(prefix="/api", tags=["upload"])

_ALLOWED: dict[str, str] = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/bmp": ".bmp",
}


@router.post("/upload")
async def upload_image(file: UploadFile = File(...)):
    ext = _ALLOWED.get((file.content_type or "").lower())
    if ext is None:
        raise HTTPException(400, "仅支持 PNG / JPG / GIF / WEBP / BMP 图片")
    data = await file.read()
    if not data:
        raise HTTPException(400, "文件内容为空")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(400, f"图片不能超过 {MAX_UPLOAD_BYTES // 1024 // 1024} MB")

    name = f"{uuid.uuid4().hex}{ext}"
    (UPLOAD_DIR / name).write_bytes(data)
    return {"url": f"/uploads/{name}", "name": name, "size": len(data)}
