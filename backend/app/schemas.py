"""Pydantic 请求/响应模型。"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


# ---------------- 目录 ----------------
class DirectoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    parent_id: int | None = None
    sort_order: int = 0


class DirectoryRename(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    sort_order: int | None = None


class DirectoryMove(BaseModel):
    parent_id: int | None = None  # None 表示移到根层级


class DirectoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    parent_id: int | None
    level: int
    sort_order: int
    note_count: int = 0
    created_at: datetime
    updated_at: datetime
    children: list[DirectoryOut] = []


# ---------------- 笔记 ----------------
class NoteCreate(BaseModel):
    title: str = "无标题笔记"
    content: str = ""
    directory_id: int | None = None


class NoteUpdate(BaseModel):
    title: str | None = None
    content: str | None = None


class NoteMove(BaseModel):
    directory_id: int | None = None  # None = 归入随记


class NoteBrief(BaseModel):
    id: int
    title: str
    directory_id: int | None
    preview: str = ""
    created_at: datetime
    updated_at: datetime


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    content: str
    directory_id: int | None
    created_at: datetime
    updated_at: datetime


# ---------------- AI 总结 ----------------
class SummaryRequest(BaseModel):
    start: date
    end: date
    provider: str | None = None
    model: str | None = None

    @model_validator(mode="after")
    def check_range(self):
        if self.end < self.start:
            raise ValueError("结束日期不能早于开始日期")
        if (self.end - self.start).days + 1 > 30:
            raise ValueError("总结范围最多 30 天")
        if self.end > date.today():
            raise ValueError("结束日期不能晚于今天")
        return self


class SaveAsNoteIn(BaseModel):
    title: str | None = None
    directory_id: int | None = None


class SummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    range_start: datetime
    range_end: datetime
    note_count: int
    provider: str
    model: str
    content: str
    auto_generated: bool
    created_at: datetime


# ---------------- 设置 ----------------
class ProviderMeta(BaseModel):
    key: str
    label: str
    base_url: str
    model: str


class SettingsIn(BaseModel):
    provider: str = "openai"
    api_key: str | None = None  # None / 空串 / 掩码 => 不覆盖已保存密钥
    clear_api_key: bool = False  # 显式清除已保存的密钥
    base_url: str = ""
    model: str = ""


class SettingsOut(BaseModel):
    provider: str
    api_key_masked: str
    api_key_set: bool
    base_url: str
    model: str
    providers: list[ProviderMeta]


class TestConnectionIn(BaseModel):
    api_key: str | None = None  # 允许用未保存的临时 Key 先测试
    provider: str | None = None
    base_url: str | None = None
    model: str | None = None


class MessageOut(BaseModel):
    ok: bool
    message: str
    data: Any = None
