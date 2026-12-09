"""FastAPI 入口：注册路由、托管前端静态资源、限制仅桌面窗口可访问。"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app.config import FRONTEND_DIR, UPLOAD_DIR
from app.database import init_db
from app.routers import directories, memos, notes, settings, summarize, upload

# 由桌面启动器注入：仅当以「独立桌面应用」形态启动时才启用访问守卫。
# 浏览器直接敲 http://127.0.0.1:8000 会被 403 拦截，无法绕过桌面窗口使用。
APP_TOKEN = os.getenv("AI_NOTES_TOKEN", "").strip()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="AI 笔记", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)


@app.middleware("http")
async def desktop_only(request, call_next):
    """桌面形态守卫：首次导航带 token，之后靠同源 Cookie 放行静态资源与 API。"""
    if not APP_TOKEN or request.url.path in ("/api/health", "/favicon.ico"):
        return await call_next(request)
    token = request.query_params.get("token") or request.cookies.get("ai_notes_token")
    if token != APP_TOKEN:
        return PlainTextResponse(
            "这是独立桌面应用，请双击「启动笔记.vbs」打开，不能通过浏览器访问。",
            status_code=403,
        )
    response = await call_next(request)
    response.set_cookie("ai_notes_token", APP_TOKEN, httponly=True, samesite="lax", path="/")
    return response


for module in (directories, notes, memos, settings, summarize, upload):
    app.include_router(module.router)

app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")
app.mount("/css", StaticFiles(directory=str(FRONTEND_DIR / "css")), name="css")
app.mount("/js", StaticFiles(directory=str(FRONTEND_DIR / "js")), name="js")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(str(FRONTEND_DIR / "index.html"))


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    """应用图标：桌面窗口标签/收藏用的站点图标。"""
    return FileResponse(str(FRONTEND_DIR / "favicon.ico"), media_type="image/x-icon")


@app.get("/api/health", tags=["system"])
def health():
    return {"status": "ok", "app": "ai-notes"}
