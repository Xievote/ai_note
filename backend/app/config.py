"""全局配置：默认 SQLite 零配置，DATABASE_URL 一行即可切到 PostgreSQL/MySQL。"""
from __future__ import annotations

import os
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent          # backend/app
BASE_DIR = APP_DIR.parent                          # backend
PROJECT_DIR = BASE_DIR.parent                      # ai-notes
FRONTEND_DIR = PROJECT_DIR / "frontend"
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv("DATABASE_URL", "").strip() or (
    "sqlite:///" + (BASE_DIR / "ai_notes.db").as_posix()
)
IS_SQLITE = DATABASE_URL.startswith("sqlite")

HOST = os.getenv("AI_NOTES_HOST", "127.0.0.1")
PORT = int(os.getenv("AI_NOTES_PORT", "8000"))

# 安全阀：图片大小、单篇笔记进入 Prompt 的长度、整次 Prompt 总长度
MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_NOTE_CHARS = 2000
MAX_PROMPT_CHARS = 30000
MAX_SUMMARY_RANGE_DAYS = 30
