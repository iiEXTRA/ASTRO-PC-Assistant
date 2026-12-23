"""Find, arrange and close top-level windows (Win32)."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import time
from dataclasses import dataclass

import psutil
from rapidfuzz import fuzz

DWMWA_CLOAKED = 14
MONITOR_DEFAULTTONEAREST = 2


@dataclass
class Win:
    hwnd: int
    title: str
    pid: int
    process: str       # e.g. "Code.exe"
    exe: str           # normcased full path ('' if not readable)


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


def _cloaked(hwnd: int) -> bool:
    val = ctypes.c_int(0)
    try:
        ctypes.windll.dwmapi.DwmGetWindowAttribute(wt.HWND(hwnd), DWMWA_CLOAKED,
                                                   ctypes.byref(val), ctypes.sizeof(val))
    except OSError:
        return False
    return val.value != 0


def list_windows() -> list[Win]:
    """Visible app windows the user would see in Alt+Tab (own process excluded)."""
    import win32con
    import win32gui
    import win32process

    own = os.getpid()
    out: list[Win] = []

    def cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd) or win32gui.GetWindow(hwnd, win32con.GW_OWNER):
            return True
        title = win32gui.GetWindowText(hwnd)
        if not title or _cloaked(hwnd):
            return True
        if win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE) & win32con.WS_EX_TOOLWINDOW:
            return True
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        if pid == own:
            return True
        try:
            p = psutil.Process(pid)
            name = p.name()
            exe = os.path.normcase(p.exe() or "")
        except (psutil.Error, OSError):
            name, exe = "", ""
        if name.lower() in ("explorer.exe",) and title in ("Program Manager",):
            return True
        out.append(Win(hwnd, title, pid, name, exe))
        return True

    win32gui.EnumWindows(cb, None)
    return out


def _key(s: str) -> str:
    return s.lower().removesuffix(".exe").replace(" ", "").replace("-", "")


def match_windows(query: str, wins: list[Win], owns=None) -> list[Win]:
    """Windows of the app the user named. `owns(path)` (from the app index) wins first;
    then the process name; then the window title."""
    if owns:
        hit = [w for w in wins if w.exe and owns(w.exe)]
        if hit:
            return hit
    q = _key(query)
    by_proc = [w for w in wins if _key(w.process) == q]
    if by_proc:
        return by_proc
    scored = []
    for w in wins:
        s = max(fuzz.WRatio(q, _key(w.process)) if w.process else 0,
                fuzz.partial_ratio(query.lower(), w.title.lower()) if len(query) >= 3 else 0)
        scored.append((s, w))
    best = max((s for s, _ in scored), default=0)
    if best < 85:
        return []
    top = {w.pid for s, w in scored if s >= best - 2}
    return [w for w in wins if w.pid in top]


# ---------------------------------------------------------------- actions ---
def focus(hwnd: int) -> bool:
    import win32con
    import win32gui

    user32 = ctypes.windll.user32
    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    # Windows only lets the foreground process change focus; a synthetic Alt press
    # is the documented-in-practice way to satisfy that rule.
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    try:
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass
    time.sleep(0.15)
    return user32.GetForegroundWindow() == hwnd


def minimize(hwnd: int) -> bool:
    import win32con
    import win32gui

    win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
    time.sleep(0.15)
    return bool(win32gui.IsIconic(hwnd))


def maximize(hwnd: int) -> bool:
    import win32con
    import win32gui

    win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
    time.sleep(0.15)
    return win32gui.GetWindowPlacement(hwnd)[1] == win32con.SW_SHOWMAXIMIZED


def restore(hwnd: int) -> bool:
    import win32con
    import win32gui

    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    time.sleep(0.15)
    return win32gui.GetWindowPlacement(hwnd)[1] == win32con.SW_SHOWNORMAL


def work_area(hwnd: int) -> tuple[int, int, int, int]:
    user32 = ctypes.windll.user32
    mon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    mi = _MONITORINFO()
    mi.cbSize = ctypes.sizeof(_MONITORINFO)
    user32.GetMonitorInfoW(mon, ctypes.byref(mi))
    r = mi.rcWork
    return r.left, r.top, r.right, r.bottom


def snap_rect(area: tuple[int, int, int, int], side: str) -> tuple[int, int, int, int]:
    left, top, right, bottom = area
    half = (right - left) // 2
    x = left if side == "left" else left + half
    w = half if side == "left" else (right - left) - half
    return x, top, w, bottom - top


def snap(hwnd: int, side: str) -> bool:
    import win32con
    import win32gui

    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    x, y, w, h = snap_rect(work_area(hwnd), side)
    win32gui.SetWindowPos(hwnd, 0, x, y, w, h, win32con.SWP_NOZORDER | win32con.SWP_SHOWWINDOW)
    time.sleep(0.15)
    l, t, r, b = win32gui.GetWindowRect(hwnd)
    # Windows adds invisible resize borders (~7 px), so allow a small tolerance.
    return abs(l - x) <= 16 and abs((r - l) - w) <= 32


def close(wins: list[Win], timeout_s: float = 6.0) -> tuple[bool, list[str]]:
    """Politely close (WM_CLOSE) like clicking X. Returns (all closed, still-open titles).
    An app with unsaved work shows its own save prompt and stays open: that is expected."""
    import win32con
    import win32gui

    for w in wins:
        try:
            win32gui.PostMessage(w.hwnd, win32con.WM_CLOSE, 0, 0)
        except Exception:
            pass
    deadline = time.time() + timeout_s
    remaining = list(wins)
    while time.time() < deadline:
        remaining = [w for w in remaining if win32gui.IsWindow(w.hwnd) and win32gui.IsWindowVisible(w.hwnd)]
        if not remaining:
            return True, []
        time.sleep(0.25)
    return False, [w.title for w in remaining]


def force_kill(pids: set[int], timeout_s: float = 5.0) -> list[int]:
    """Terminate processes (and their children). Returns pids still alive."""
    procs = []
    for pid in pids:
        try:
            p = psutil.Process(pid)
            procs.extend(p.children(recursive=True))
            procs.append(p)
        except psutil.Error:
            continue
    for p in procs:
        try:
            p.terminate()
        except psutil.Error:
            pass
    _, alive = psutil.wait_procs(procs, timeout=timeout_s)
    for p in alive:
        try:
            p.kill()
        except psutil.Error:
            pass
    _, alive = psutil.wait_procs(alive, timeout=2)
    return [p.pid for p in alive]


def show_desktop() -> None:
    import win32com.client

    win32com.client.Dispatch("Shell.Application").MinimizeAll()
