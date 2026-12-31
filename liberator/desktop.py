"""LIBERATOR+ as a desktop app: the same local server and interface, in its own window (Edge WebView2).

Started by LIBERATOR+.exe through pythonw, so there is no console: output goes to outputs/liberator.log.
"""
from __future__ import annotations

import ctypes
import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ICON = Path(__file__).parent / "web" / "liberator.ico"
LOG = ROOT / "outputs" / "liberator.log"
PORT = 7861  # LIBERATOR has 7860, so both can be open
MUTEX = "Local\\sonicsystems.LIBERATORplus"

PAGE = """<!doctype html><meta charset="utf-8"><title>LIBERATOR+</title><style>
body{{background:#000;color:#fff;font:16px/1.6 "Courier Prime","Courier New",Courier,monospace;margin:0;padding:24px 32px}}
.top{{display:flex;justify-content:space-between}}p{{margin-top:34vh;text-align:center;text-transform:lowercase}}
i{{display:inline-block;width:.6em;height:1.1em;background:#fff;vertical-align:text-bottom;animation:b 1s steps(1) infinite}}
@keyframes b{{50%{{opacity:0}}}}</style>
<div class="top"><span>LIBERATOR+</span><span>sonicsystems</span></div><p>{text}{caret}</p>"""


def _quiet_io() -> None:
    """pythonw has no stdout/stderr; progress bars and loggers would crash writing to None."""
    LOG.parent.mkdir(parents=True, exist_ok=True)
    f = open(LOG, "w", encoding="utf-8", errors="replace", buffering=1)
    sys.stdout = sys.stderr = f


def _no_child_consoles() -> None:
    """Without a console of our own, each ffmpeg/python child would flash one open."""
    original = subprocess.Popen.__init__

    def init(self, *a, **k):
        k["creationflags"] = k.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
        original(self, *a, **k)

    subprocess.Popen.__init__ = init


def _ask_running_instance_to_show(port: int) -> bool | None:
    """True: its window came forward. False: a server runs without a window (LIBERATOR+.bat). None: nothing there."""
    try:
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/show", method="POST")
        with urllib.request.urlopen(req, timeout=2) as r:
            return bool(json.load(r)["shown"])
    except Exception:
        return None


def _listen(port: int) -> socket.socket:
    for p in (port, 0):  # 0: any free port, if another program holds ours
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", p))
            return s
        except OSError:
            s.close()
    raise OSError("no free local port")


def close_warning(jobs: list[dict]) -> str | None:
    """What closing would lose. Results live in memory until exported."""
    busy = sum(j["status"] in ("queued", "running") for j in jobs)
    unsaved = sum(j["status"] == "done" and not j.get("exports") for j in jobs)
    lines = []
    if busy:
        lines.append(f"{busy} song{'s are' if busy > 1 else ' is'} still being extracted.")
    if unsaved:
        lines.append(f"{unsaved} finished song{'s have' if unsaved > 1 else ' has'} not been exported.")
    return "\n".join(lines + ["", "Close LIBERATOR+ anyway?"]) if lines else None


def main() -> None:
    _quiet_io()
    _no_child_consoles()
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW(None, False, MUTEX)
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        for _ in range(20):  # the first copy may still be loading
            if _ask_running_instance_to_show(PORT):
                return
            time.sleep(0.5)
        return
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("sonicsystems.LIBERATORplus")

    import webview

    external = _ask_running_instance_to_show(PORT) is False
    screen = next((s for s in webview.screens if s.x == 0 and s.y == 0), webview.screens[0])  # the main monitor
    height = min(920, screen.height - 90)  # leave room for the taskbar
    x, y = screen.x + max(0, (screen.width - 980) // 2), screen.y + (screen.height - 50 - height) // 2
    window = webview.create_window("LIBERATOR+", html=PAGE.format(text="warming up", caret="<i></i>"), width=980, height=height, x=x, y=y,
                                   min_size=(560, 480), background_color="#000000", text_select=True)
    server_app = None

    def show() -> None:
        user32 = ctypes.windll.user32
        hwnd = ctypes.c_void_p(window.native.Handle.ToInt64())
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE; skipped otherwise so a maximised window stays maximised
        # Windows may refuse a focus change from a background process; topmost on/off raises the window regardless.
        for after in (-1, -2):
            user32.SetWindowPos(hwnd, ctypes.c_void_p(after), 0, 0, 0, 0, 0x1 | 0x2)
        user32.SetForegroundWindow(hwnd)

    def boot() -> None:
        nonlocal server_app
        try:
            if external:
                window.load_url(f"http://127.0.0.1:{PORT}")
                return
            import uvicorn
            from . import app as a

            a.check_gpu()
            a.JOBS_DIR.mkdir(parents=True, exist_ok=True)
            a.SHOW_WINDOW = show
            server_app = a
            sock = _listen(PORT)
            server = uvicorn.Server(uvicorn.Config(a.app, log_level="warning"))
            threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True).start()
            while not server.started:
                time.sleep(0.05)
            window.load_url(f"http://127.0.0.1:{sock.getsockname()[1]}")
        except Exception:
            traceback.print_exc()
            window.load_html(PAGE.format(text="liberator+ could not start. details are in outputs\\liberator.log", caret=""))

    def closing():
        text = close_warning(list(server_app.JOBS.values())) if server_app else None
        if text:  # yes/no, warning icon, "no" preselected
            hwnd = ctypes.c_void_p(window.native.Handle.ToInt64())
            return ctypes.windll.user32.MessageBoxW(hwnd, text, "LIBERATOR+", 0x4 | 0x30 | 0x100) == 6
        return True

    window.events.closing += closing
    webview.start(boot, icon=str(ICON), private_mode=False, storage_path=str(ROOT / "outputs" / "window"))
    os._exit(0)  # do not wait for a half-finished extraction


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
