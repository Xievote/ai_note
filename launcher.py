"""AI 笔记 · 独立桌面应用启动器（双击「启动笔记.vbs」时由本文件执行）。

行为：
    1. 后台线程启动本地 FastAPI/uvicorn 服务（仅监听 127.0.0.1，端口自动避让）
    2. 生成一次性访问令牌注入后端：浏览器直接敲 localhost 会被 403 拒绝，
       界面只能由本启动器创建的桌面窗口访问
    3. 用 pywebview 创建**原生 Win32 桌面窗口**（系统 WebView2 内核渲染页面），
       不再启动 Edge/Chrome 浏览器进程，也无需用户打开浏览器
    4. 关闭窗口 → 窗口隐藏、进程后台常驻，托盘图标保留
       - 左键单击托盘图标 → 重新显示窗口
       - 右键菜单「打开笔记 / 退出」，退出时才停止服务
    5. 托盘不可用时降级为普通桌面窗口（点 X 直接退出），并记日志

依赖：pywebview + pythonnet（装在项目 .venv 内）+ Windows 自带 WebView2 Runtime。
pythonw 无控制台（sys.stdout/stderr 为 None）时重定向到日志文件，
规避 uvicorn 日志格式化器访问 sys.stdout 崩溃。

可选参数：
    --smoke       无窗口自检（服务 + 页面 + 静态资源 + 笔记 CRUD 往返），退出码 0/1
    --no-window   仅启动服务并保持（排障用）
"""
from __future__ import annotations

import json
import os
import secrets
import socket
import struct
import sys
import threading
import time
import traceback
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))  # 使 app.* 可被导入，与工作目录无关

LOG_FILE = ROOT / "launcher.log"
ICON_FILE = ROOT / "app.ico"          # 托盘 / 窗口图标（缺失时自动生成）
TOKEN_FILE = ROOT / ".app-token"      # 本机令牌，供第二次双击复用同一服务
HOST = "127.0.0.1"
PORT_START = int(os.getenv("AI_NOTES_PORT", "8000"))
PORT_TRIES = 20
# 首次启动窗口尺寸：在原先 1280x860 基础上长、宽各缩减 1/5（×0.8）
WINDOW_W, WINDOW_H = 1024, 688
WINDOW_MIN_W, WINDOW_MIN_H = 760, 520
WINDOW_BG = "#F5F9FF"          # 与前端 --blue-50 一致：窗口底色不再是深色
APP_TITLE = "AI 笔记"

# Win11 DWM 窗口属性（Win10 不支持 34/35/36，调用失败会自动降级为浅色标题栏）
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36
DWMWA_SYSTEMBACKDROP_TYPE = 38
CAPTION_BLUE = 0x00FF6B2F     # COLORREF(0x00BBGGRR) → 软件主蓝 #2F6BFF
CAPTION_TEXT_WHITE = 0x00FFFFFF

# pythonw 下 stdout/stderr 为 None，uvicorn 的日志格式化器会因此崩溃
if sys.stdout is None:
    sys.stdout = LOG_FILE.open("a", encoding="utf-8", buffering=1)
if sys.stderr is None:
    sys.stderr = sys.stdout

# 禁用代理的 opener：本机代理可能返回 502，本地回环请求必须直连
_NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def log(msg: str) -> None:
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass
    try:
        print(line, flush=True)
    except Exception:
        pass


def _alert(title: str, msg: str) -> None:
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, msg, title, 0x10)
    except Exception:
        pass


def _http(method: str, url: str, body=None, timeout: float = 2.0):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with _NO_PROXY.open(req, timeout=timeout) as resp:
        return resp.status, resp.read()


def _health(port: int) -> bool:
    try:
        status, raw = _http("GET", f"http://{HOST}:{port}/api/health", timeout=1.0)
        return status == 200 and b"ai-notes" in raw
    except Exception:
        return False


def _port_free(port: int) -> bool:
    """用本地 bind 判断端口是否可占用（纯本地操作，立即返回）。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((HOST, port))
            return True
        except OSError:
            return False


def choose_port() -> tuple[int, bool]:
    """返回 (端口, 是否已有本应用服务在跑)。已有则复用，避免重复起服务。"""
    for p in range(PORT_START, PORT_START + PORT_TRIES):
        if not _port_free(p) and _health(p):
            return p, True
    for p in range(PORT_START, PORT_START + PORT_TRIES):
        if _port_free(p):
            return p, False
    raise RuntimeError(f"{PORT_START}~{PORT_START + PORT_TRIES - 1} 端口均被占用，无法启动服务")


def start_server(port: int):
    import uvicorn
    from app.main import app

    cfg = uvicorn.Config(app, host=HOST, port=port, log_level="warning", access_log=False)
    server = uvicorn.Server(cfg)
    thread = threading.Thread(target=server.run, name="ai-notes-uvicorn", daemon=True)
    thread.start()

    deadline = time.time() + 25
    while time.time() < deadline:
        if _health(port):
            return server, thread
        if not thread.is_alive():
            raise RuntimeError("服务线程提前退出（端口冲突或依赖缺失，详见 launcher.log）")
        time.sleep(0.15)
    raise RuntimeError("等待服务就绪超时（25 秒）")


def stop_server(server, thread) -> None:
    try:
        server.should_exit = True
        thread.join(timeout=6)
    except Exception as exc:
        log(f"停止服务时异常: {exc}")


def _token_read() -> str:
    try:
        return TOKEN_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _token_write(token: str) -> None:
    try:
        TOKEN_FILE.write_text(token, encoding="utf-8")
    except OSError as exc:
        log(f"令牌文件写入失败（不影响本次启动）: {exc}")


def _desktop_url(port: int, token: str) -> str:
    base = f"http://{HOST}:{port}/"
    return base + (f"?token={token}" if token else "")


def _set_native_icon(win) -> None:
    """给原生 Win32 窗口设置应用图标（任务栏/标题栏），复用 app.ico。"""
    import ctypes
    from ctypes import wintypes
    try:
        if not ICON_FILE.is_file():
            make_icon(ICON_FILE)
        hwnd = int(win.native.Handle.ToInt64())
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                                      ctypes.c_int, ctypes.c_int, wintypes.UINT]
        user32.SendMessageW.restype = ctypes.c_ssize_t
        user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        hicon = user32.LoadImageW(None, str(ICON_FILE), 1, 0, 0, 0x0050)  # IMAGE_ICON|LOADFROMFILE|DEFAULTSIZE
        if hicon:
            user32.SendMessageW(wintypes.HWND(hwnd), 0x0080, 1, hicon)  # WM_SETICON / ICON_BIG
            user32.SendMessageW(wintypes.HWND(hwnd), 0x0080, 0, hicon)  # ICON_SMALL
            log("原生窗口图标已设置")
    except Exception:
        log("设置原生窗口图标失败（不影响功能）:\n" + traceback.format_exc())


# ---------------------------------------------------------------------------
# 窗口配色：消除深色系统主题下 pywebview 产生的「顶部黑边」
# ---------------------------------------------------------------------------
def _dwm_handle(hwnd):
    import ctypes
    from ctypes import wintypes
    dwm = ctypes.WinDLL("dwmapi")
    dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD,
                                          ctypes.c_void_p, wintypes.DWORD]
    dwm.DwmSetWindowAttribute.restype = ctypes.c_long
    dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD,
                                          ctypes.c_void_p, wintypes.DWORD]
    dwm.DwmGetWindowAttribute.restype = ctypes.c_long
    return dwm, wintypes.HWND(hwnd)


def _apply_titlebar_theme(hwnd) -> dict:
    """覆盖 pywebview 按系统深色主题设置的黑色标题栏。

    pywebview/winforms 在深色主题下会调用 DwmSetWindowAttribute(hwnd, 20, 1)，
    把系统标题栏染成沉浸式深色，即用户看到的「窗口顶部黑边」。这里强制：
      20 = 0        → 关闭沉浸式深色（跨 Win10/11，黑边消失，标题栏转浅色）
      35 = #2F6BFF  → Win11：标题栏染成软件主蓝 + 白色标题文字 + 同色边框
    Win10 不支持 34/35/36，调用返回失败即自动降级为浅色标题栏（不再是黑色）。
    """
    import ctypes
    dwm, h = _dwm_handle(hwnd)

    def set_attr(attr, value):
        v = ctypes.c_uint32(value)
        return dwm.DwmSetWindowAttribute(h, attr, ctypes.byref(v), ctypes.sizeof(v)) == 0

    result = {
        "light_mode": set_attr(DWMWA_USE_IMMERSIVE_DARK_MODE, 0),
        "no_mica": set_attr(DWMWA_SYSTEMBACKDROP_TYPE, 1),
    }
    # 仅当蓝色标题栏真正生效时才把标题文字改白；否则（Win10 降级为浅色标题栏）
    # 保留系统默认深色文字，避免出现「白底白字」看不见标题。
    result["caption_blue"] = set_attr(DWMWA_CAPTION_COLOR, CAPTION_BLUE)
    if result["caption_blue"]:
        result["text_white"] = set_attr(DWMWA_TEXT_COLOR, CAPTION_TEXT_WHITE)
        result["border_blue"] = set_attr(DWMWA_BORDER_COLOR, CAPTION_BLUE)
    else:
        result["text_white"] = result["border_blue"] = False
    cur = ctypes.c_uint32(0)
    ok = dwm.DwmGetWindowAttribute(h, DWMWA_USE_IMMERSIVE_DARK_MODE,
                                   ctypes.byref(cur), ctypes.sizeof(cur)) == 0
    result["dark_mode_actual"] = cur.value if ok else None
    return result


def _start_titlebar_guard(hwnd, state) -> None:
    """系统主题在运行中被切换时 pywebview 会重新染黑标题栏，低频兜底修复。"""
    import ctypes

    def guard():
        try:
            dwm, h = _dwm_handle(hwnd)
            while not state.get("exiting"):
                time.sleep(2.5)
                if state.get("exiting"):
                    break
                cur = ctypes.c_uint32(0)
                if (dwm.DwmGetWindowAttribute(h, DWMWA_USE_IMMERSIVE_DARK_MODE,
                                              ctypes.byref(cur), ctypes.sizeof(cur)) == 0
                        and cur.value == 1):
                    _apply_titlebar_theme(hwnd)
                    log("检测到系统主题切换，已重新应用窗口配色")
        except Exception:
            log("窗口配色守护线程结束:\n" + traceback.format_exc())

    threading.Thread(target=guard, name="titlebar-theme-guard", daemon=True).start()


def create_desktop_window(url: str, minimize_to_tray: bool):
    """创建 pywebview 原生桌面窗口，返回 (window, state)。

    state['exiting'] 用于区分「点 X 隐藏到托盘」与「托盘菜单退出时真正销毁」：
    destroy() 同样会触发 closing 事件，退出态必须放行否则进程无法结束。
    """
    import webview

    state = {"exiting": False}
    win = webview.create_window(
        APP_TITLE, url,
        width=WINDOW_W, height=WINDOW_H, min_size=(WINDOW_MIN_W, WINDOW_MIN_H),
        background_color=WINDOW_BG, confirm_close=False,
    )

    def _on_shown():
        try:
            hwnd = int(win.native.Handle.ToInt64())
            _set_native_icon(win)
            r = _apply_titlebar_theme(hwnd)
            log(f"窗口配色: 黑边已关闭(浅色模式={r['light_mode']}, "
                f"当前dark={r['dark_mode_actual']}), 蓝色标题栏={r['caption_blue']}, "
                f"白色标题文字={r['text_white']}, 蓝色边框={r['border_blue']} "
                f"(不支持染色的系统自动降级为浅色标题栏)")
            _start_titlebar_guard(hwnd, state)
        except Exception:
            log("应用窗口外观失败（不影响功能）:\n" + traceback.format_exc())
    win.events.shown += _on_shown

    if minimize_to_tray:
        def _on_closing():
            if state["exiting"]:
                return True        # 托盘「退出」→ 允许真正关闭
            win.hide()             # 点 X → 隐藏到后台，服务与托盘继续运行
            return False           # 阻止窗口销毁
        win.events.closing += _on_closing

    log(f"创建原生桌面窗口: {APP_TITLE} {WINDOW_W}x{WINDOW_H} (WebView2)")
    return win, state


def start_desktop_window(win, state) -> None:
    """主线程阻塞运行原生窗口 GUI 消息循环，直到窗口被销毁。"""
    import webview
    webview.start(gui="edgechromium")
    log("桌面窗口已关闭，GUI 循环结束")


# ---------------------------------------------------------------------------
# 托盘 / 窗口图标（ctypes + Win32，零第三方依赖）
# ---------------------------------------------------------------------------
WM_TRAYICON = 0x0400 + 1      # 自定义托盘回调消息
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_CLOSE = 0x0010
WM_DESTROY = 0x0002
NIM_ADD, NIM_DELETE = 0, 2


def _draw_logo(s: int) -> bytes:
    """逐像素绘制「蓝色圆角块 + 白色文档 + 折角 + 行线」图标，返回 BGRA 像素。"""
    bg = (255, 107, 47, 255)     # #2F6BFF（BGRA）
    white = (255, 255, 255, 255)
    fold = (214, 74, 27, 255)    # #1B4AD6 折角深蓝
    m = max(1, s // 8)           # 外边距
    r = max(2, s // 4)           # 圆角半径
    dx0, dx1 = int(s * 0.30), int(s * 0.74)
    dy0, dy1 = int(s * 0.16), int(s * 0.86)
    f = max(2, (dx1 - dx0) // 3)
    fx, fy = dx1 - f, dy0 + f    # 折角参考点（左下角）
    # 三条行线：(起始y, 结束y, 右端x)，均相对文档区域
    rows = [(0.38, 0.46, 0.42), (0.52, 0.60, 0.30), (0.66, 0.74, 0.36)]
    px = bytearray()
    r2 = r * r
    for y in range(s):
        for x in range(s):
            # 圆角方块判定（四角圆形裁切）
            if (x < m + r or x > s - 1 - m - r) and (y < m + r or y > s - 1 - m - r):
                cx = m + r if x < m + r else s - 1 - m - r
                cy = m + r if y < m + r else s - 1 - m - r
                inside = (x - cx) ** 2 + (y - cy) ** 2 <= r2
            else:
                inside = m <= x <= s - 1 - m and m <= y <= s - 1 - m
            if not inside:
                px += bytes((0, 0, 0, 0))
                continue
            color = bg
            in_doc = dx0 <= x <= dx1 and dy0 <= y <= dy1
            cut = x > fx and y < fy and (x - fx) + (fy - y) > f
            flap = x > fx and y < fy and not cut
            if in_doc and cut:
                color = bg                       # 折角裁掉 → 背景色
            elif in_doc and flap:
                color = fold                     # 折角翻页
            elif in_doc:
                for ry0, ry1, rx1 in rows:       # 文档行线
                    if dy0 + int(s * ry0) <= y <= dy0 + int(s * ry1) and \
                            x <= dx0 + int((dx1 - dx0) * rx1):
                        color = bg
                        break
                else:
                    color = white
            px += bytes(color)
    return bytes(px)


def make_icon(path: Path, sizes: tuple[int, ...] = (16, 32, 48)) -> None:
    """生成多尺寸 ICO（32bpp BMP 数据），供托盘与网页 favicon 使用。"""
    images = []
    for s in sizes:
        px = _draw_logo(s)
        and_mask = b"\x00" * (((s + 31) // 32) * 4 * s)  # AND 掩码全 0，透明度交给 alpha
        bmp = struct.pack("<IIIHHIIIIII", 40, s, s * 2, 1, 32, 0,
                          len(px) + len(and_mask), 0, 0, 0, 0)
        images.append(bmp + px + and_mask)
    out = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    for s, img in zip(sizes, images):
        out += struct.pack("<BBBBHHII", s, s, 0, 0, 1, 32, len(img), offset)
        offset += len(img)
    path.write_bytes(out + b"".join(images))


def _tray_setup():
    """注册托盘图标，返回 (state, loop)。state['nid'] 供清理，loop 为阻塞消息循环。

    曾踩的坑：DefWindowProcW 未设 argtypes 时 64 位 lParam 溢出（OverflowError），
    回调内每条消息都异常返回 0 → 隐藏窗口创建失败 → 托盘丢失。
    所有 WinAPI 此处显式声明参数/返回类型，x64 安全。
    """
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT,
                                 wintypes.WPARAM, wintypes.LPARAM)

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR),
        ]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND),
            ("uID", wintypes.UINT), ("uFlags", wintypes.UINT),
            ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON),
            ("szTip", ctypes.c_wchar * 128), ("dwState", wintypes.DWORD),
            ("dwStateMask", wintypes.DWORD), ("szInfo", ctypes.c_wchar * 256),
            ("uVersion", wintypes.UINT), ("szInfoTitle", ctypes.c_wchar * 64),
            ("dwInfoFlags", wintypes.DWORD), ("guidItem", ctypes.c_ubyte * 16),
            ("hBalloonIcon", wintypes.HICON),
        ]

    # --- 显式参数/返回类型（防 64 位截断与溢出） ---
    user32.DefWindowProcW.restype = LRESULT
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.RegisterClassW.restype = wintypes.ATOM
    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
                                       wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                       wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.GetMessageW.restype = ctypes.c_int
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                   wintypes.UINT, wintypes.UINT]
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = LRESULT
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.CreatePopupMenu.restype = wintypes.HMENU
    user32.CreatePopupMenu.argtypes = []
    user32.AppendMenuW.restype = wintypes.BOOL
    user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
    user32.TrackPopupMenu.restype = ctypes.c_int
    user32.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int,
                                      ctypes.c_int, ctypes.c_int, wintypes.HWND, ctypes.c_void_p]
    user32.GetCursorPos.restype = wintypes.BOOL
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                                  ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.LoadIconW.restype = wintypes.HICON
    user32.LoadIconW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR]
    shell32.Shell_NotifyIconW.restype = wintypes.BOOL
    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.c_void_p]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]

    state = {"open": None, "exit": None, "nid": None}
    class_name = "AiNotesTrayWnd"

    def _popup(hwnd) -> None:
        menu = user32.CreatePopupMenu()
        user32.AppendMenuW(menu, 0, 1, "打开笔记")
        user32.AppendMenuW(menu, 0x0800, 0, None)   # MF_SEPARATOR
        user32.AppendMenuW(menu, 0, 2, "退出")
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(hwnd)             # 菜单正确收起的必要调用
        cmd = user32.TrackPopupMenu(menu, 0x0100 | 0x0002,  # TPM_RETURNCMD | RIGHTBUTTON
                                    pt.x, pt.y, 0, hwnd, None)
        user32.DestroyMenu(menu)
        if cmd == 1 and state["open"]:
            state["open"]()
        elif cmd == 2:
            # 先给自己投递 WM_CLOSE（异步，稍后由本线程消息泵执行 NIM_DELETE），
            # 再销毁桌面窗口；主线程 GUI 循环随之返回，最后 join 本线程完成注销。
            user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            if state["exit"]:
                try:
                    state["exit"]()
                except Exception:
                    log("托盘退出回调异常:\n" + traceback.format_exc())

    def _proc(hwnd, msg, wp, lp):
        try:
            if msg == WM_TRAYICON:
                low = lp & 0xFFFF
                if low == WM_LBUTTONUP and state["open"]:    # 左键单击 → 弹窗
                    state["open"]()
                elif low == WM_RBUTTONUP:                    # 右键 → 菜单
                    _popup(hwnd)
                return 0
            if msg == WM_CLOSE:
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                nid = state.get("nid")
                if nid is not None:
                    ok = shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
                    log(f"[tray] NIM_DELETE -> {ok}")
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wp, lp)
        except Exception:
            log("托盘窗口回调异常:\n" + traceback.format_exc())
            return 0

    _wndproc_ref = WNDPROC(_proc)

    wc = WNDCLASSW()
    wc.lpfnWndProc = _wndproc_ref
    wc.hInstance = kernel32.GetModuleHandleW(None)
    wc.lpszClassName = class_name
    if not user32.RegisterClassW(ctypes.byref(wc)):
        raise RuntimeError(f"RegisterClassW 失败: {ctypes.get_last_error()}")

    hwnd = user32.CreateWindowExW(0, class_name, "AI 笔记托盘", 0,
                                  0, 0, 0, 0, wintypes.HWND(-3), None, wc.hInstance, None)
    if not hwnd:
        raise RuntimeError(f"CreateWindowExW 失败: {ctypes.get_last_error()}")

    if not ICON_FILE.is_file():
        make_icon(ICON_FILE)
    hicon = user32.LoadImageW(None, str(ICON_FILE), 1, 0, 0, 0x0050)  # IMAGE_ICON|LOADFROMFILE|DEFAULTSIZE
    if not hicon:
        hicon = user32.LoadIconW(None, wintypes.LPCWSTR(32512))  # 系统默认图标兜底

    nid = NOTIFYICONDATAW()
    nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
    nid.hWnd = hwnd
    nid.uID = 1
    nid.uFlags = 0x1 | 0x2 | 0x4  # NIF_MESSAGE | NIF_ICON | NIF_TIP
    nid.uCallbackMessage = WM_TRAYICON
    nid.hIcon = hicon
    nid.szTip = APP_TITLE
    if not shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)):
        raise RuntimeError(f"Shell_NotifyIconW 失败: {ctypes.get_last_error()}")
    state["nid"] = nid
    # 关键：回调对象必须跨函数存活——局部变量被 GC 后，窗口类持有的回调指针变野指针，
    # 下一次窗口消息（如销毁时的 WM_DESTROY）就会访问已释放代码导致进程崩溃
    state["_cb"] = _wndproc_ref
    state["_wc"] = wc

    def _loop() -> None:
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    return state, _loop


def start_tray_thread(on_open, on_exit) -> tuple[threading.Thread, dict]:
    """托盘跑在独立 GUI 线程（Win32 窗口与消息泵必须同线程）。

    返回 (thread, info)；info['ok'] 表示托盘可用，主线程据此决定是否拦截关窗。
    """
    info = {"thread": None, "state": None, "ready": threading.Event(), "ok": False}

    def _worker():
        try:
            state, loop = _tray_setup()
            state["open"] = on_open
            state["exit"] = on_exit
            info["state"] = state
            info["ok"] = True
            log("托盘图标已注册（左键显示窗口，右键菜单可退出）")
        except Exception:
            log("托盘初始化失败，降级为普通桌面窗口（点 X 退出）:\n"
                + traceback.format_exc())
            info["ready"].set()
            return
        info["ready"].set()
        try:
            loop()
        except Exception:
            log("托盘消息循环异常:\n" + traceback.format_exc())

    t = threading.Thread(target=_worker, name="ai-notes-tray", daemon=True)
    info["thread"] = t
    t.start()
    info["ready"].wait(timeout=3)
    return t, info


def stop_tray(info: dict, timeout: float = 3.0) -> None:
    """窗口已结束，给托盘线程投递 WM_CLOSE 并等待其完成 NIM_DELETE 注销。"""
    t = info.get("thread")
    if not t or not t.is_alive():
        return
    state = info.get("state")
    nid = state.get("nid") if state else None
    if nid is not None:
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.PostMessageW.restype = wintypes.BOOL
            user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT,
                                           wintypes.WPARAM, wintypes.LPARAM]
            user32.PostMessageW(nid.hWnd, WM_CLOSE, 0, 0)
        except Exception:
            log("通知托盘退出失败:\n" + traceback.format_exc())
    t.join(timeout=timeout)


def _quit_from_tray(ui: dict) -> None:
    """托盘菜单「退出」：置退出态后销毁桌面窗口（跨线程调用已验证安全）。"""
    state, win = ui.get("state"), ui.get("win")
    if state is None or win is None:
        return
    state["exiting"] = True
    try:
        win.destroy()
    except Exception:
        log("托盘退出时销毁窗口失败:\n" + traceback.format_exc())


def run_smoke(port: int) -> bool:
    """无窗口自检：验证服务、页面、静态资源、既有数据与笔记 CRUD 全链路。"""
    base = f"http://{HOST}:{port}"
    results: list[tuple[str, bool, str]] = []

    def check(name, fn):
        try:
            detail = fn()
            results.append((name, True, str(detail)))
            log(f"  PASS  {name}: {detail}")
        except Exception as exc:
            results.append((name, False, str(exc)))
            log(f"  FAIL  {name}: {exc}")

    def req(method, path, body=None):
        return _http(method, base + path, body, timeout=6)

    def health():
        st, raw = req("GET", "/api/health")
        if st != 200 or b"ai-notes" not in raw:
            raise RuntimeError(f"health 异常: {st} {raw[:80]!r}")
        return "服务健康"

    def index_page():
        st, raw = req("GET", "/")
        if st != 200 or "AI 笔记".encode("utf-8") not in raw:
            raise RuntimeError(f"首页异常: {st}, {len(raw)} bytes")
        return f"首页 {len(raw)} bytes"

    def static_css():
        st, raw = req("GET", "/css/style.css")
        if st != 200 or len(raw) < 1000:
            raise RuntimeError("样式表异常")
        return f"style.css {len(raw)} bytes"

    def static_js():
        st, raw = req("GET", "/js/app.js")
        if st != 200 or len(raw) < 1000:
            raise RuntimeError("脚本异常")
        return f"app.js {len(raw)} bytes"

    def favicon():
        st, raw = req("GET", "/favicon.ico")
        if st != 200 or raw[:4] != b"\x00\x00\x01\x00":
            raise RuntimeError("favicon 异常")
        return f"favicon.ico {len(raw)} bytes（任务栏/托盘图标）"

    def existing_data():
        st, raw = req("GET", "/api/notes")
        notes = json.loads(raw)
        st2, raw2 = req("GET", "/api/directories")
        dirs = json.loads(raw2)
        # 只校验数据仍在、接口可读，不对用户实际的目录层级做任何假设
        if st != 200 or st2 != 200 or not isinstance(notes, list) or not isinstance(dirs, list):
            raise RuntimeError("既有数据读取异常")
        if not notes:
            raise RuntimeError("既有笔记数据缺失")
        return f"保留 {len(notes)} 条笔记 + {len(dirs)} 个目录"

    def crud():
        st, raw = req("POST", "/api/notes", {
            "title": "__SMOKE__", "content": "<p>启动自检 <b>临时</b></p>", "directory_id": None
        })
        if st != 201:
            raise RuntimeError(f"新建失败 {st}: {raw[:120]!r}")
        nid = json.loads(raw)["id"]
        try:
            st, raw = req("PUT", f"/api/notes/{nid}", {"title": "__SMOKE__改", "content": "<p>已编辑</p>"})
            if st != 200 or json.loads(raw)["title"] != "__SMOKE__改":
                raise RuntimeError("编辑保存失败")
            st, raw = req("GET", f"/api/notes/{nid}")
            if st != 200 or "已编辑" not in json.loads(raw)["content"]:
                raise RuntimeError("查看笔记失败")
            st, raw = req("GET", "/api/memos")
            if st != 200 or not any(x["id"] == nid for x in json.loads(raw)):
                raise RuntimeError("随记模块未展示新笔记")
            return f"note#{nid} 新建/编辑/查看/随记可见 全通过（已清理）"
        finally:
            try:
                req("DELETE", f"/api/notes/{nid}")
            except Exception:
                pass

    def settings():
        st, raw = req("GET", "/api/settings")
        if st != 200:
            raise RuntimeError("设置接口异常")
        data = json.loads(raw)
        if "auto_summary_enabled" in data:
            raise RuntimeError("自动总结字段未移除干净")
        return "设置接口可读（无自动总结字段，Key 脱敏）"

    def settings_put():
        st, raw = req("PUT", "/api/settings", {
            "provider": "openai", "api_key": "", "base_url": "", "model": ""
        })
        if st != 200:
            raise RuntimeError("保存设置失败")
        return "保存设置（不含自动总结字段）OK"

    log("开始自检 --smoke")
    for name, fn in (
        ("健康检查", health), ("首页", index_page), ("样式资源", static_css),
        ("脚本资源", static_js), ("应用图标", favicon), ("既有数据保留", existing_data),
        ("笔记 CRUD 往返", crud), ("设置接口", settings), ("设置保存", settings_put),
    ):
        check(name, fn)

    passed = sum(1 for _, ok, _ in results if ok)
    log(f"自检结果: {passed}/{len(results)} 通过")
    return passed == len(results)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    smoke_mode = "--smoke" in argv
    service_only = "--no-window" in argv
    os.chdir(ROOT)

    log("=" * 60)
    log(f"启动器启动 | 参数={argv} | Python={sys.version.split()[0]} | stdout={'有' if sys.stdout else '无'}")
    server = thread = None
    tray_info = None
    try:
        port, existing = choose_port()
        if existing:
            log(f"检测到已运行的 AI 笔记服务，复用端口 {port}")
        else:
            if not smoke_mode and not service_only:
                # 令牌必须在 start_server 之前写入环境：app.main 导入时读取一次
                token = secrets.token_urlsafe(24)
                os.environ["AI_NOTES_TOKEN"] = token
                _token_write(token)
                log("已启用「仅桌面窗口可访问」守卫")
            log(f"在 {HOST}:{port} 启动本地服务")
            server, thread = start_server(port)
            log("服务已就绪")

        if smoke_mode:
            ok = run_smoke(port)
            log("SMOKE " + ("PASS" if ok else "FAIL"))
            return 0 if ok else 1

        if service_only:
            log("仅服务模式运行中，按 Ctrl+C 退出")
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass
            return 0

        url = _desktop_url(port, _token_read())

        if existing:
            # 服务归原启动器（托盘）所有：只开一个窗口，关窗即退出本进程
            win, state = create_desktop_window(url, minimize_to_tray=False)
            start_desktop_window(win, state)
            log("已复用服务，本次启动退出（服务继续由托盘持有者管理）")
            return 0

        # 托盘线程先起：ok=True 时窗口点 X 隐藏到托盘；失败则退化为普通窗口
        ui = {"win": None, "state": None}
        _, tray_info = start_tray_thread(
            on_open=lambda: ui["win"].show() if ui["win"] else None,
            on_exit=lambda: _quit_from_tray(ui),
        )

        win, state = create_desktop_window(url, minimize_to_tray=tray_info["ok"])
        ui["win"], ui["state"] = win, state
        log("桌面窗口已创建；" + ("关闭窗口将隐藏到托盘" if tray_info["ok"] else "关闭窗口即退出"))

        start_desktop_window(win, state)  # 主线程阻塞运行原生 GUI 消息循环
        log("收到退出指令，准备停止服务")
        return 0
    except Exception:
        log("启动失败:\n" + traceback.format_exc())
        _alert("AI 笔记启动失败", "未能启动，详情请查看项目目录下的 launcher.log")
        return 1
    finally:
        if tray_info is not None:
            stop_tray(tray_info)
        if server is not None:
            stop_server(server, thread)
            log("本地服务已停止")
        log("=" * 60)


if __name__ == "__main__":
    sys.exit(main())
