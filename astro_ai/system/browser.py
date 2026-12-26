"""Tabs and pages of the web browser, from the background: no real mouse or keyboard, no focus change.

Chrome, Edge, Brave, Firefox... obey the "browser keys" Windows defines (WM_APPCOMMAND). Opera ignores
most of them, so its own buttons are found through UI Automation.
"""
from __future__ import annotations

import subprocess
import time

from . import web
from .windows import Win, front_window, list_windows

NAMES = {"chrome.exe", "msedge.exe", "opera.exe", "brave.exe", "firefox.exe", "vivaldi.exe", "arc.exe", "browser.exe"}
_COMMAND = {"back": 1, "forward": 2, "refresh": 3, "new_tab": 29, "close_tab": 31}
_WM_APPCOMMAND = 0x0319


def pick_window(wins: list[Win], front: Win | None, default: str) -> Win | None:
    """The browser in front; else one of the default browser; else any (windows come front to back)."""
    mine = [w for w in wins if w.process.lower() in NAMES | {default}]
    if front is not None and any(w.hwnd == front.hwnd for w in mine):
        return front
    return next((w for w in mine if w.process.lower() == default), mine[0] if mine else None)


def _title(hwnd: int) -> str | None:
    import win32gui

    return win32gui.GetWindowText(hwnd) if win32gui.IsWindow(hwnd) else None


def _changed(hwnd: int, before: str | None, timeout_s: float = 2.0) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if _title(hwnd) != before:
            return True
        time.sleep(0.05)
    return False


def _opera(hwnd: int, action: str) -> tuple[bool, bool | None, str]:
    import uiautomation as auto
    import win32gui

    with auto.UIAutomationInitializerInThread():
        top = auto.ControlFromHandle(hwnd)

        def kids(control) -> list:
            """The children; when one of them cannot be read (Opera's moving background), those
            before it and those after it."""
            found: list = []
            for first, step in ((control.GetFirstChildControl, "GetNextSiblingControl"),
                                (control.GetLastChildControl, "GetPreviousSiblingControl")):
                part: list = []
                try:
                    k = first()
                    while k and len(part) < 300:
                        part.append(k)
                        k = getattr(k, step)()
                    return part if step == "GetNextSiblingControl" else found + part[::-1]
                except Exception:
                    found += part if step == "GetNextSiblingControl" else part[::-1]
            return found

        def seek(cls: str, control=None, depth: int = 0) -> list:
            out = []
            for k in kids(control or top):
                if k.ClassName == cls:
                    out.append(k)
                elif depth < 15 and k.ControlTypeName not in ("DocumentControl", "TabItemControl"):
                    out += seek(cls, k, depth + 1)
            return out

        if action in ("back", "forward"):
            buttons = seek("BackForwardButtonView")
            if len(buttons) < 2:
                return False, None, "Opera's back button was not found"
            button = buttons[0 if action == "back" else 1]
            if not button.IsEnabled:
                return False, None, "there is no page to go to"
        elif action == "new_tab":
            buttons = seek("GxAddTabButton") or [b for bar in seek("TabBarGx") + seek("TabBar") for b in kids(bar)
                                                 if b.ControlTypeName == "ButtonControl"]
            if not buttons:
                return False, None, "Opera's new tab button was not found"
            button = buttons[-1]
        else:
            def tabs() -> list:
                return [t for bar in seek("TabBarGx") + seek("TabBar") for t in kids(bar) if t.ControlTypeName == "TabItemControl"]

            all_tabs = tabs()
            tab = next((t for t in all_tabs if t.GetSelectionItemPattern().IsSelected), None)
            box = tab.BoundingRectangle if tab else None
            if not box or not box.width() or win32gui.IsIconic(hwnd):
                return False, None, "Opera's current tab was not found"
            # its close button only exists under the mouse; a middle click on the tab closes it too
            x, y = win32gui.ScreenToClient(hwnd, (box.xcenter(), box.ycenter()))
            at = (x & 0xFFFF) | (y & 0xFFFF) << 16
            for msg, held in ((0x0200, 0), (0x0207, 0x10), (0x0208, 0)):      # move, middle down, middle up
                win32gui.PostMessage(hwnd, msg, held, at)
            deadline = time.time() + 2
            while time.time() < deadline:
                time.sleep(0.1)
                if not win32gui.IsWindow(hwnd) or len(tabs()) < len(all_tabs):
                    return True, True, ""
            return True, None, ""
        before = _title(hwnd)
        button.GetInvokePattern().Invoke(waitTime=0)
        return True, _changed(hwnd, before) or None, ""


# the player's own buttons, by their class (the same in every language): YouTube, YouTube Music
_PLAYER = {"next": {"ytp-next-button", "next-button"}, "previous": {"ytp-prev-button", "previous-button"}}


def press_player_button(action: str, playing: str) -> bool:
    """Next / previous inside a YouTube page, for browsers that do not offer it to Windows (Opera).
    Only the tab on show can be reached, and mostly not while another window covers the browser:
    it hides its page then. True when the page's title changed."""
    import uiautomation as auto
    import win32gui

    wins = [w for w in list_windows() if w.process.lower() in NAMES and
            (playing and playing[:40] in w.title or "YouTube" in w.title)]
    wins.sort(key=lambda w: not (playing and playing[:40] in w.title))
    with auto.UIAutomationInitializerInThread():
        it = auto.uiautomation._AutomationClient.instance().IUIAutomation
        is_button = it.CreateOrCondition(it.CreatePropertyCondition(30003, 50000), it.CreatePropertyCondition(30003, 50005))
        for win in wins[:2]:
            deadline = time.time() + 3               # the first time, the browser has to describe the page first
            while time.time() < deadline:
                inner: list[int] = []
                win32gui.EnumChildWindows(win.hwnd, lambda h, _: inner.append(h) or True, None)
                # reading everything once is what makes the browser describe its page
                pages = [h for h in inner if win32gui.GetClassName(h) == "Chrome_RenderWidgetHostHWND"] + [win.hwnd]
                for h in pages:
                    try:
                        page = auto.ControlFromHandle(h).Element
                        found = page.FindAll(4, is_button)
                        if h != win.hwnd and not found.Length:
                            page.FindAll(4, it.CreateTrueCondition())
                            continue
                    except Exception:
                        continue
                    for i in range(found.Length):
                        try:
                            el = found.GetElement(i)
                            if not _PLAYER[action] & set((el.CurrentClassName or "").split()):
                                continue
                            button = auto.Control.CreateControlFromElement(el).GetInvokePattern()
                        except Exception:
                            continue                 # the page changed under us
                        before = _title(win.hwnd)
                        try:
                            button.Invoke(waitTime=0)
                        except Exception:
                            pass                     # Opera reports an error although it did it: never press twice
                        return _changed(win.hwnd, before, 4.0)
                time.sleep(0.2)
    return False


def control(action: str) -> tuple[bool, bool | None, str]:
    """(done, verified, why not)."""
    default = web.default_browser()
    if action == "open":
        if not default.exe:
            return False, None, "no default browser is set"
        subprocess.Popen([default.exe], close_fds=True)
        deadline = time.time() + 6
        while time.time() < deadline:
            if any(w.process.lower() == default.name for w in list_windows()):
                return True, True, ""
            time.sleep(0.2)
        return True, None, ""
    wins = list_windows()
    win = pick_window(wins, front_window(wins), default.name)
    if win is None:
        return (control("open") if action == "new_tab" else (False, None, "no browser is open"))
    return _do(win, action)


def close_shown_tab(win: Win) -> bool:
    return bool(_do(win, "close_tab")[0])


def _do(win: Win, action: str) -> tuple[bool, bool | None, str]:
    import win32gui

    if win.process.lower() == "opera.exe" and action != "refresh":
        for _ in range(3):
            res = _opera(win.hwnd, action)
            if res[0] or "not found" not in res[2]:
                break
            time.sleep(0.4)
        return res
    before = _title(win.hwnd)
    win32gui.PostMessage(win.hwnd, _WM_APPCOMMAND, win.hwnd, _COMMAND[action] << 16)
    return True, (None if action == "refresh" else _changed(win.hwnd, before) or None), ""
