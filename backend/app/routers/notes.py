"""笔记 CRUD：列表 / 详情 / 新建 / 编辑 / 移动 / 删除。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Directory, Note
from app.schemas import NoteBrief, NoteCreate, NoteMove, NoteOut, NoteUpdate
from app.utils.html import html_to_text

router = APIRouter(prefix="/api/notes", tags=["notes"])


def _brief(n: Note) -> NoteBrief:
    return NoteBrief(
        id=n.id, title=n.title, directory_id=n.directory_id,
        preview=(n.plain_text or "")[:120].replace("\n", " "),
        created_at=n.created_at, updated_at=n.updated_at,
    )


@router.get("", response_model=list[NoteBrief])
def list_notes(
    directory_id: int | None = None,
    keyword: str = "",
    limit: int = 200,
    db: Session = Depends(get_db),
):
    q = db.query(Note)
    if directory_id is not None:
        q = q.filter(Note.directory_id == directory_id)
    kw = keyword.strip()
    if kw:
        like = f"%{kw}%"
        q = q.filter((Note.title.like(like)) | (Note.plain_text.like(like)))
    notes = q.order_by(Note.updated_at.desc()).limit(min(limit, 500)).all()
    return [_brief(n) for n in notes]


@router.post("", response_model=NoteOut, status_code=status.HTTP_201_CREATED)
def create(payload: NoteCreate, db: Session = Depends(get_db)):
    if payload.directory_id is not None and db.get(Directory, payload.directory_id) is None:
        raise HTTPException(404, "目标目录不存在")
    n = Note(
        title=(payload.title or "").strip() or "无标题笔记",
        content=payload.content or "",
        plain_text=html_to_text(payload.content or ""),
        directory_id=payload.directory_id,
    )
    db.add(n)
    db.commit()
    db.refresh(n)
    return n


@router.get("/{nid}", response_model=NoteOut)
def detail(nid: int, db: Session = Depends(get_db)):
    n = db.get(Note, nid)
    if n is None:
        raise HTTPException(404, "笔记不存在")
    return n


@router.put("/{nid}", response_model=NoteOut)
def update(nid: int, payload: NoteUpdate, db: Session = Depends(get_db)):
    n = db.get(Note, nid)
    if n is None:
        raise HTTPException(404, "笔记不存在")
    if payload.title is not None:
        n.title = payload.title.strip() or "无标题笔记"
    if payload.content is not None:
        n.content = payload.content
        n.plain_text = html_to_text(payload.content)
    db.commit()
    db.refresh(n)
    return n


@router.patch("/{nid}/move", response_model=NoteOut)
def move(nid: int, payload: NoteMove, db: Session = Depends(get_db)):
    n = db.get(Note, nid)
    if n is None:
        raise HTTPException(404, "笔记不存在")
    if payload.directory_id is not None and db.get(Directory, payload.directory_id) is None:
        raise HTTPException(404, "目标目录不存在")
    n.directory_id = payload.directory_id  # None => 归入随记
    db.commit()
    db.refresh(n)
    return n


@router.delete("/{nid}", status_code=status.HTTP_204_NO_CONTENT)
def delete(nid: int, db: Session = Depends(get_db)):
    n = db.get(Note, nid)
    if n is None:
        raise HTTPException(404, "笔记不存在")
    db.delete(n)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
