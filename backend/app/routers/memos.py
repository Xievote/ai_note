"""随记入口：无目录的随手记录，统一在此模块展示（directory_id IS NULL）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Note
from app.routers.notes import _brief
from app.schemas import NoteBrief, NoteOut
from app.utils.html import html_to_text

router = APIRouter(prefix="/api/memos", tags=["memos"])


class MemoCreate(BaseModel):
    title: str = "随手记"
    content: str = ""


@router.get("", response_model=list[NoteBrief])
def list_memos(keyword: str = "", limit: int = 200, db: Session = Depends(get_db)):
    q = db.query(Note).filter(Note.directory_id.is_(None))
    kw = keyword.strip()
    if kw:
        like = f"%{kw}%"
        q = q.filter((Note.title.like(like)) | (Note.plain_text.like(like)))
    notes = q.order_by(Note.updated_at.desc()).limit(min(limit, 500)).all()
    return [_brief(n) for n in notes]


@router.post("", response_model=NoteOut, status_code=status.HTTP_201_CREATED)
def create_memo(payload: MemoCreate, db: Session = Depends(get_db)):
    n = Note(
        title=(payload.title or "").strip() or "随手记",
        content=payload.content or "",
        plain_text=html_to_text(payload.content or ""),
        directory_id=None,
    )
    db.add(n)
    db.commit()
    db.refresh(n)
    return n
