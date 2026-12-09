"""总结编排：设置读写、时间范围校验、笔记聚合、调用 LLM、落库、自动触发判定。"""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta

from sqlalchemy.orm import Session

from app.config import MAX_NOTE_CHARS, MAX_PROMPT_CHARS
from app.models import Note, Setting, Summary
from app.schemas import SummaryRequest
from app.services import llm
from app.utils.html import html_to_text

logger = logging.getLogger(__name__)

DEFAULTS: dict[str, str] = {
    "llm.provider": "openai",
    "llm.api_key": "",
    "llm.base_url": "",
    "llm.model": "",
    "auto.enabled": "0",
    "auto.days": "1",
    "auto.hour": "9",
    "auto.last_run": "",
}


class SummaryError(Exception):
    """可读的业务错误，路由层转 400。"""


def get_setting(db: Session, key: str) -> str:
    row = db.get(Setting, key)
    if row is None or row.value is None:
        return DEFAULTS.get(key, "")
    return row.value


def set_setting(db: Session, key: str, value) -> None:
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=str(value)))
    else:
        row.value = str(value)
    db.commit()


def mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:3]}****{key[-4:]}"


def _range_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    if end < start:
        raise SummaryError("结束日期不能早于开始日期")
    if (end - start).days + 1 > 30:
        raise SummaryError("总结范围最多 30 天")
    if end > date.today():
        raise SummaryError("结束日期不能晚于今天")
    return datetime.combine(start, time.min), datetime.combine(end, time.max)


def build_prompt(db: Session, start: date, end: date) -> tuple[str, int]:
    dt_start, dt_end = _range_bounds(start, end)
    notes = (
        db.query(Note)
        .filter(Note.updated_at >= dt_start, Note.updated_at <= dt_end)
        .order_by(Note.updated_at.asc())
        .all()
    )
    if not notes:
        raise SummaryError("该时间范围内没有任何笔记，无法总结")

    blocks: list[str] = []
    used = 0
    included = 0
    for idx, note in enumerate(notes, 1):
        text = (note.plain_text or html_to_text(note.content)).strip()
        if not text:
            continue
        block = (
            f"\n--- 笔记 {idx}｜{note.title}｜{note.updated_at:%Y-%m-%d %H:%M} ---\n"
            f"{text[:MAX_NOTE_CHARS]}\n"
        )
        if used + len(block) > MAX_PROMPT_CHARS:
            break
        blocks.append(block)
        used += len(block)
        included += 1

    if not blocks:
        raise SummaryError("范围内的笔记没有可总结的文字内容")

    omitted = len(notes) - included
    tail = f"\n（另有 {omitted} 篇笔记因长度限制未纳入）" if omitted else ""
    prompt = f"""请对以下 {included} 篇笔记做一次结构化总结，时间范围：{start} ~ {end}。{tail}

输出要求（使用 Markdown，简体中文）：
## 一、总体概览
用 3~5 句话概括这段时间记录的主要内容。
## 二、主题要点
按主题归并，分条列出关键信息，尽量保留原文中的具体数据、名称与结论。
## 三、待办与跟进
提取明确的待办、计划、待确认事项；没有则写「无」。
## 四、灵感与金句
摘录值得保留的想法或原话；没有则写「无」。

注意：只能基于下列原文，不要臆造；不要输出与总结无关的解释。

以下是笔记原文：
{''.join(blocks)}
"""
    return prompt, len(notes)


def summarize(db: Session, req: SummaryRequest, *, auto: bool = False) -> Summary:
    provider = (req.provider or "").strip() or get_setting(db, "llm.provider")
    base_url = get_setting(db, "llm.base_url")
    model = (req.model or "").strip() or get_setting(db, "llm.model")
    api_key = get_setting(db, "llm.api_key")

    prompt, note_count = build_prompt(db, req.start, req.end)
    _, _, used_model = llm.resolve(provider, base_url, model)
    try:
        content = llm.chat(provider, api_key, base_url, model, prompt)
    except llm.LLMError as exc:
        raise SummaryError(str(exc)) from exc

    dt_start, dt_end = _range_bounds(req.start, req.end)
    summary = Summary(
        range_start=dt_start,
        range_end=dt_end,
        note_count=note_count,
        provider=provider,
        model=used_model,
        content=content,
        auto_generated=auto,
    )
    db.add(summary)
    db.commit()
    db.refresh(summary)
    return summary


def maybe_run_auto(db: Session) -> None:
    """后台线程每分钟调用一次：到设定时刻且当天未跑过，则自动生成一次总结。"""
    if get_setting(db, "auto.enabled") != "1":
        return
    now = datetime.now()
    try:
        hour = int(get_setting(db, "auto.hour") or "9")
        days = int(get_setting(db, "auto.days") or "1")
    except ValueError:
        return
    if now.hour != hour:
        return
    today = now.date().isoformat()
    if get_setting(db, "auto.last_run") == today:
        return

    set_setting(db, "auto.last_run", today)  # 先占位，避免同一小时反复触发
    end = now.date()
    start = end - timedelta(days=max(1, min(days, 30)) - 1)
    try:
        summarize(db, SummaryRequest(start=start, end=end), auto=True)
        logger.info("自动总结完成：%s ~ %s", start, end)
    except Exception as exc:  # noqa: BLE001  后台任务不能让线程退出
        logger.warning("自动总结未完成：%s", exc)
