"""目录管理：树形查询、创建（三层硬校验）、改名、移动、删除（笔记降级为随记）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Directory, Note
from app.schemas import (
    DirectoryCreate, DirectoryMove, DirectoryOut, DirectoryRename,
)

router = APIRouter(prefix="/api/directories", tags=["directories"])


def _counts(db: Session) -> dict[int, int]:
    rows = (
        db.query(Note.directory_id, func.count(Note.id))
        .filter(Note.directory_id.is_not(None))
        .group_by(Note.directory_id)
        .all()
    )
    return {r[0]: int(r[1]) for r in rows}


def _out(d: Directory, counts: dict[int, int]) -> DirectoryOut:
    return DirectoryOut(
        id=d.id, name=d.name, parent_id=d.parent_id, level=d.level,
        sort_order=d.sort_order, note_count=counts.get(d.id, 0),
        created_at=d.created_at, updated_at=d.updated_at, children=[],
    )


def _subtree_ids(db: Session, root_id: int) -> list[int]:
    ids, frontier = [root_id], [root_id]
    while frontier:
        next_ids = [r[0] for r in db.query(Directory.id)
                    .filter(Directory.parent_id.in_(frontier)).all()]
        ids.extend(next_ids)
        frontier = next_ids
    return ids


def _subtree_depth(db: Session, root_id: int) -> int:
    """以 root 为第 1 层，返回整棵子树的最大深度。"""
    depth, frontier = 1, [root_id]
    while frontier:
        children = [r[0] for r in db.query(Directory.id)
                    .filter(Directory.parent_id.in_(frontier)).all()]
        if not children:
            break
        depth += 1
        frontier = children
    return depth


@router.get("", response_model=list[DirectoryOut])
def list_tree(db: Session = Depends(get_db)):
    dirs = db.query(Directory).order_by(Directory.sort_order, Directory.id).all()
    counts = _counts(db)
    nodes = {d.id: _out(d, counts) for d in dirs}
    roots: list[DirectoryOut] = []
    for d in dirs:
        parent = nodes.get(d.parent_id) if d.parent_id else None
        (parent.children if parent else roots).append(nodes[d.id])
    return roots


@router.post("", response_model=DirectoryOut, status_code=status.HTTP_201_CREATED)
def create(payload: DirectoryCreate, db: Session = Depends(get_db)):
    level = 1
    if payload.parent_id is not None:
        parent = db.get(Directory, payload.parent_id)
        if parent is None:
            raise HTTPException(404, "父目录不存在")
        if parent.level >= 3:
            raise HTTPException(400, "目录最多三层，无法在第三层下继续新建子目录")
        level = parent.level + 1
    d = Directory(
        name=payload.name.strip(), parent_id=payload.parent_id,
        level=level, sort_order=payload.sort_order,
    )
    db.add(d)
    db.commit()
    db.refresh(d)
    return _out(d, _counts(db))


@router.put("/{did}", response_model=DirectoryOut)
def rename(did: int, payload: DirectoryRename, db: Session = Depends(get_db)):
    d = db.get(Directory, did)
    if d is None:
        raise HTTPException(404, "目录不存在")
    d.name = payload.name.strip()
    if payload.sort_order is not None:
        d.sort_order = payload.sort_order
    db.commit()
    db.refresh(d)
    return _out(d, _counts(db))


@router.patch("/{did}/move", response_model=DirectoryOut)
def move(did: int, payload: DirectoryMove, db: Session = Depends(get_db)):
    d = db.get(Directory, did)
    if d is None:
        raise HTTPException(404, "目录不存在")
    new_parent_id = payload.parent_id
    if new_parent_id == did:
        raise HTTPException(400, "不能把目录移动到自身")
    subtree = _subtree_ids(db, did)
    if new_parent_id is not None:
        parent = db.get(Directory, new_parent_id)
        if parent is None:
            raise HTTPException(404, "目标父目录不存在")
        if new_parent_id in subtree:
            raise HTTPException(400, "不能把目录移动到自己的子目录下")
        depth = _subtree_depth(db, did)
        if parent.level + depth > 3:
            raise HTTPException(400, f"移动后层级将达 {parent.level + depth} 层，超过三层限制")
        new_level = parent.level + 1
    else:
        new_level = 1

    delta = new_level - d.level
    if delta:
        for sub_id in subtree:
            sub = db.get(Directory, sub_id)
            sub.level = sub.level + delta
    d.parent_id = new_parent_id
    db.commit()
    db.refresh(d)
    return _out(d, _counts(db))


@router.delete("/{did}", status_code=status.HTTP_204_NO_CONTENT)
def delete(did: int, db: Session = Depends(get_db)):
    d = db.get(Directory, did)
    if d is None:
        raise HTTPException(404, "目录不存在")
    ids = _subtree_ids(db, did)
    # 目录下的笔记不删除，降级为随记
    db.query(Note).filter(Note.directory_id.in_(ids)).update(
        {Note.directory_id: None}, synchronize_session=False
    )
    db.query(Directory).filter(Directory.id.in_(ids)).delete(synchronize_session=False)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
