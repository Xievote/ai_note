"""仅启动服务（旧命令行方式 / 排障用）。

日常使用请双击项目根目录的「启动笔记.vbs」，由 launcher.py 统一管理
服务生命周期与独立窗口；本文件保留给需要服务常驻的场景（如挂机跑自动总结），
功能与数据保存行为完全一致。
"""
from __future__ import annotations

import os

import uvicorn

from app.config import BASE_DIR, HOST, PORT

os.chdir(BASE_DIR)

if __name__ == "__main__":
    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=False, log_level="info")
