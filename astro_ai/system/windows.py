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


Rect = tuple[int, int, int, int]      # left, top, right, bottom


@dataclass
class Screen:
    rect: Rect
    work: Rect          # without the taskbar
    primary: bool = False


def list_screens() -> list[Screen]:
    import win32api

    out = []
    for mon, _, _ in win32api.EnumDisplayMonitors():
        info = win32api.GetMonitorInfo(mon)
        out.append(Screen(tuple(info["Monitor"]), tuple(info["Work"]), bool(info["Flags"] & 1)))
    return order_screens(out)


def order_screens(screens: list[Screen]) -> list[Screen]:
    """As people count them: the main screen first, then the one to its right, left, below, above;
    small panels (sensor displays) last. Windows' own numbers follow the cables, so by them 'the
    first screen' would rarely be the main one."""
    if not screens:
        return []
    main = next((s for s in screens if s.primary), screens[0])
    ml, mt, mr, mb = main.rect

    def rank(s: Screen):
        l, t, r, b = s.rect
        small = (r - l) * (b - t) < (mr - ml) * (mb - mt) / 2
        side = 0 if l >= mr else 1 if r <= ml else 2 if t >= mb else 3
        return s is not main, small, side, abs((l + r) - (ml + mr)) + abs((t + b) - (mt + mb))
    return sorted(screens, key=rank)


def pick_screen(which: str, screens: list[Screen]) -> Screen | None:
    """'main', '2', 'right', 'left', 'above' or 'below' (sides are seen from the main screen)."""
    if not screens:
        return None
    main = screens[0]
    if which == "main":
        return main
    if which.isdigit():
        n = int(which)
        return screens[n - 1] if 1 <= n <= len(screens) else None
    ml, mt, mr, mb = main.rect
    gap = {"right": lambda s: s.rect[0] - mr, "left": lambda s: ml - s.rect[2],
           "above": lambda s: mt - s.rect[3], "below": lambda s: s.rect[1] - mb}
    if which not in gap:
        return None
    # a screen beside AND lower (diagonal) counts for both sides, after one that is straight there
    def straight(s: Screen) -> bool:
        if which in ("right", "left"):
            return s.rect[1] < mb and s.rect[3] > mt
        return s.rect[0] < mr and s.rect[2] > ml
    there = [s for s in screens[1:] if gap[which](s) >= 0]
    if there:
        return min(there, key=lambda s: (not straight(s), gap[which](s)))
    # nothing on that side: with the other screens on the opposite side, the main one is meant
    opposite = {"right": "left", "left": "right", "above": "below", "below": "above"}[which]
    return main if any(gap[opposite](s) >= 0 for s in screens[1:]) else None


def screen_of(hwnd: int, screens: list[Screen]) -> Screen | None:
    """The screen that shows most of the window."""
    import win32gui

    l, t, r, b = win32gui.GetWindowRect(hwnd)

    def shown(s: Screen) -> int:
        return max(0, min(r, s.rect[2]) - max(l, s.rect[0])) * max(0, min(b, s.rect[3]) - max(t, s.rect[1]))
    best = max(screens, key=shown, default=None)
    return best if best and shown(best) else None


def fit_rect(rect: Rect, old: Rect, new: Rect) -> tuple[int, int, int, int]:
    """x, y, w, h on the new screen: same size where it fits, same relative place."""
    l, t, r, b = rect
    w, h = min(r - l, new[2] - new[0]), min(b - t, new[3] - new[1])

    def place(pos: int, size: int, o0: int, o1: int, n0: int, n1: int, newsize: int) -> int:
        room = (o1 - o0) - size
        part = min(1.0, max(0.0, (pos - o0) / room)) if room > 0 else 0.0
        return n0 + round(part * ((n1 - n0) - newsize))
    return (place(l, r - l, old[0], old[2], new[0], new[2], w),
            place(t, b - t, old[1], old[3], new[1], new[3], h), w, h)


def move_to_screen(hwnd: int, target: Screen, screens: list[Screen]) -> bool:
    """Move a window to another screen; maximised and fullscreen windows stay so there."""
    import win32con
    import win32gui

    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        time.sleep(0.2)
    here = screen_of(hwnd, screens)
    if here is target:
        return True
    maximized = win32gui.GetWindowPlacement(hwnd)[1] == win32con.SW_SHOWMAXIMIZED
    full = here is not None and not maximized and tuple(win32gui.GetWindowRect(hwnd)) == here.rect
    if maximized:
        win32gui.ShowWindow(hwnd, win32con.SW_SHOWNOACTIVATE)    # back to its normal size
        time.sleep(0.1)
    if full:
        l, t, r, b = target.rect
        x, y, w, h = l, t, r - l, b - t
    else:
        x, y, w, h = fit_rect(win32gui.GetWindowRect(hwnd), (here or screens[0]).work, target.work)
    flags = win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE
    win32gui.SetWindowPos(hwnd, 0, x, y, w, h, flags)
    if not maximized:       # a screen with another scale makes the app resize itself: place it again
        time.sleep(0.1)
        win32gui.SetWindowPos(hwnd, 0, x, y, w, h, flags)
    else:
        win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
    deadline = time.time() + 1.5
    while time.time() < deadline:
        if screen_of(hwnd, screens) is target:
            return True
        time.sleep(0.05)
    return False


def is_main_window(hwnd: int) -> bool:
    """A real app window: it can be resized, or it fills its screen (a game). Splash pictures do neither."""
    import win32con
    import win32gui

    if win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE) & win32con.WS_THICKFRAME:
        return True
    s = screen_of(hwnd, list_screens())
    return s is not None and tuple(win32gui.GetWindowRect(hwnd)) == s.rect


def lift(hwnd: int) -> None:
    """Above the other windows without taking the keyboard from the app in use."""
    import win32con
    import win32gui

    if win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE) & win32con.WS_EX_TOPMOST:
        return
    flags = win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE
    for where in (win32con.HWND_TOPMOST, win32con.HWND_NOTOPMOST):
        win32gui.SetWindowPos(hwnd, where, 0, 0, 0, 0, flags)


def _seen_rect(hwnd: int) -> Rect:
    """The window as it looks, without the invisible borders Windows adds."""
    import win32gui

    r = wt.RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(wt.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        return win32gui.GetWindowRect(hwnd)
    return r.left, r.top, r.right, r.bottom


def place(hwnd: int, target: Screen, screens: list[Screen], area: Rect | None = None, raise_: bool = True) -> bool:
    """Show a window on a screen: filling it, or exactly in `area`. Does nothing to one already there."""
    import win32con
    import win32gui

    def zoomed() -> bool:
        return win32gui.GetWindowPlacement(hwnd)[1] == win32con.SW_SHOWMAXIMIZED

    def there() -> bool:
        if win32gui.IsIconic(hwnd) or screen_of(hwnd, screens) is not target:
            return False
        if area is None:
            return zoomed() or tuple(win32gui.GetWindowRect(hwnd)) == target.rect or not can_fill
        return not zoomed() and all(abs(a - b) <= 2 for a, b in zip(_seen_rect(hwnd), area))

    can_fill = bool(win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE) & win32con.WS_MAXIMIZEBOX)
    if there():
        if raise_:
            lift(hwnd)
        return True
    if win32gui.IsIconic(hwnd) or zoomed():
        win32gui.ShowWindow(hwnd, win32con.SW_SHOWNOACTIVATE)      # its normal size, without the focus
        time.sleep(0.15)
    flags = win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE
    if area is None:
        here = screen_of(hwnd, screens) or screens[0]
        rect = tuple(win32gui.GetWindowRect(hwnd))
        if rect == here.rect:                                      # a borderless game: the whole of the other screen
            l, t, r, b = target.rect
            goal = l, t, r - l, b - t
        else:
            goal = fit_rect(rect, here.work, target.work)
        for _ in range(2):                                         # another scale: the app resizes itself once
            win32gui.SetWindowPos(hwnd, 0, *goal, flags)
            time.sleep(0.08)
        if can_fill and rect != here.rect:
            win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
    else:
        l, t, r, b = area
        win32gui.SetWindowPos(hwnd, 0, l, t, r - l, b - t, flags)
        time.sleep(0.08)
        for _ in range(2):
            o, s = win32gui.GetWindowRect(hwnd), _seen_rect(hwnd)
            x, y = l - (s[0] - o[0]), t - (s[1] - o[1])
            win32gui.SetWindowPos(hwnd, 0, x, y, r + (o[2] - s[2]) - x, b + (o[3] - s[3]) - y, flags)
            time.sleep(0.08)
    lift(hwnd)
    deadline = time.time() + 1.0
    while time.time() < deadline:
        if there():
            return True
        time.sleep(0.05)
    # some apps have a smallest size, so they cannot be exactly as asked: on the right screen is what counts
    return area is not None and screen_of(hwnd, screens) is target


def front_window(wins: list[Win]) -> Win | None:
    """The window the user is looking at ('this app'); ASTRO's own windows do not count."""
    import win32gui

    fg = win32gui.GetForegroundWindow()
    return next((w for w in wins if w.hwnd == fg), None) or \
        next((w for w in wins if not win32gui.IsIconic(w.hwnd)), None)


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
