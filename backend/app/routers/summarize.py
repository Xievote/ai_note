"""AI 总结：手动生成、历史列表、存为新笔记、导出 Word、删除。"""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Directory, Note, Summary
from app.schemas import NoteOut, SaveAsNoteIn, SummaryOut, SummaryRequest
from app.services import exporter, summarizer
from app.utils.html import html_to_text, markdown_to_html

router = APIRouter(prefix="/api/summaries", tags=["summaries"])


def _get(db: Session, sid: int) -> Summary:
    s = db.get(Summary, sid)
    if s is None:
        raise HTTPException(404, "总结记录不存在")
    return s


@router.post("", response_model=SummaryOut, status_code=status.HTTP_201_CREATED)
def run_summary(payload: SummaryRequest, db: Session = Depends(get_db)):
    try:
        return summarizer.summarize(db, payload, auto=False)
    except summarizer.SummaryError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("", response_model=list[SummaryOut])
def list_summaries(limit: int = 50, db: Session = Depends(get_db)):
    return (
        db.query(Summary).order_by(Summary.id.desc())
        .limit(min(limit, 200)).all()
    )


@router.get("/{sid}", response_model=SummaryOut)
def get_summary(sid: int, db: Session = Depends(get_db)):
    return _get(db, sid)


@router.post("/{sid}/save-as-note", response_model=NoteOut, status_code=status.HTTP_201_CREATED)
def save_as_note(sid: int, payload: SaveAsNoteIn, db: Session = Depends(get_db)):
    s = _get(db, sid)
    if payload.directory_id is not None and db.get(Directory, payload.directory_id) is None:
        raise HTTPException(404, "目标目录不存在")
    title = (payload.title or "").strip() or (
        f"AI 总结 {s.range_start:%Y-%m-%d} ~ {s.range_end:%Y-%m-%d}"
    )
    content = markdown_to_html(s.content)
    n = Note(
        title=title, content=content, plain_text=html_to_text(content),
        directory_id=payload.directory_id,
    )
    db.add(n)
    db.commit()
    db.refresh(n)
    return n


@router.get("/{sid}/export")
def export_word(sid: int, db: Session = Depends(get_db)):
    s = _get(db, sid)
    buf = exporter.summary_to_docx(s)
    filename = f"AI总结_{s.range_start:%Y%m%d}-{s.range_end:%Y%m%d}.docx"
    headers = {
        "Content-Disposition": (
            f"attachment; filename=\"AI_Summary_{s.id}.docx\"; "
            f"filename*=UTF-8''{quote(filename)}"
        )
    }
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers=headers,
    )


@router.delete("/{sid}", status_code=status.HTTP_204_NO_CONTENT)
def delete_summary(sid: int, db: Session = Depends(get_db)):
    s = _get(db, sid)
    db.delete(s)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
