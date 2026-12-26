"""Discord voice controls through Windows UI Automation.

ASTRO operates Discord's own interface the way the user would (buttons, the quick
switcher, the screen-share picker) and reads the interface back to verify. No token,
bot, self-bot or private API is involved.

Speed: elements are found with native UIA searches (FindFirst / FindAll run inside the
UIA core in one call, ~10 ms) instead of walking Discord's tree from Python, and every
action passes waitTime=0 (uiautomation otherwise sleeps 0.5 s after each one). Waiting
is always "poll until the UI shows it", never a fixed sleep.

Never in the user's way: ASTRO is used while gaming, so nothing here moves the real
mouse, types on the real keyboard, or brings Discord to the front. Clicks and keys are
posted straight to Discord's window (PostMessage); UIA is only used to find and read
elements. (UIA Invoke/Toggle and SetFocus were measured to pull Discord to the front.)

Discord's accessibility names used here (English client):
  user panel: "Mute", "Deafen", "Disconnect", hidden labels "Share Your Screen"
  voice panel link: "<channel> / <server>"
  quick switcher: combobox "Quick Switcher", results "<name>, Voice Channel, <server>"
  share picker: tabs "Applications" / "Entire Screen", buttons per window / "Screen N"
  member menu: slider "User Volume" (0-200; Home = 0, Right = +1, PageUp = +20)
"""
from __future__ import annotations

import ctypes
import logging
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass

from rapidfuzz import fuzz

log = logging.getLogger(__name__)

# Button names in the English and Arabic Discord clients.
LABELS = {
    "mute": ("mute", "كتم الصوت", "كتم الميكروفون"),
    "deafen": ("deafen", "كتم السماعة", "إيقاف الصوت", "كتم الصوت الكامل"),
}
SHARE_LABELS = ("share your screen", "مشاركة شاشتك", "مشاركة الشاشة")
DISCONNECT_LABELS = ("disconnect", "قطع الاتصال")
GO_LIVE_LABELS = ("go live", "بث مباشر", "ابدأ البث")
STOP_STREAM_LABELS = ("stop streaming", "إيقاف البث")
INVITE_LABELS = ("invite to voice", "دعوة إلى الصوت")

DESCENDANTS = 4  # UIA TreeScope_Descendants
IGNORE_CASE = 1  # PropertyConditionFlags_IgnoreCase


class DiscordError(RuntimeError):
    """str(exc) is a short code; the tool layer turns it into a sentence."""


# ------------------------------------------------------------- plumbing ----
@contextmanager
def _uia():
    import uiautomation as auto

    with auto.UIAutomationInitializerInThread():
        yield auto


_hwnd = 0  # cached Discord main window


def _is_discord(h: int) -> bool:
    import win32gui

    try:
        return (win32gui.IsWindow(h) and win32gui.IsWindowVisible(h)
                and win32gui.GetClassName(h) == "Chrome_WidgetWin_1"
                and win32gui.GetWindowText(h).endswith("Discord"))
    except Exception:
        return False


def _find_hwnd() -> int:
    global _hwnd
    if _hwnd and _is_discord(_hwnd):
        return _hwnd
    import win32gui

    found: list[int] = []
    win32gui.EnumWindows(lambda h, _: found.append(h) if _is_discord(h) else None, None)
    _hwnd = found[0] if found else 0
    return _hwnd


def _find_window():
    import uiautomation as auto

    h = _find_hwnd()
    return auto.ControlFromHandle(h) if h else None


def _window():
    win = _find_window()
    if win is None:
        raise DiscordError("window_closed")
    return win


def _iuia():
    import uiautomation.uiautomation as U

    return U._AutomationClient.instance().IUIAutomation


def _cond(ctype: int | None = None, names=None):
    import uiautomation as auto

    ia = _iuia()
    cond = None
    for n in names or ():
        c = ia.CreatePropertyConditionEx(auto.PropertyId.NameProperty, n, IGNORE_CASE)
        cond = c if cond is None else ia.CreateOrCondition(cond, c)
    if ctype is not None:
        t = ia.CreatePropertyCondition(auto.PropertyId.ControlTypeProperty, ctype)
        cond = t if cond is None else ia.CreateAndCondition(t, cond)
    return cond if cond is not None else ia.CreateTrueCondition()


def _first(root, ctype: int | None = None, names=None, timeout: float = 0.0, poll: float = 0.08):
    """First descendant matching (control type, any of names), polled for up to timeout."""
    import uiautomation as auto

    deadline = time.monotonic() + timeout
    while True:
        try:
            el = root.Element.FindFirst(DESCENDANTS, _cond(ctype, names))
            if el:
                return auto.Control.CreateControlFromElement(el)
        except Exception:
            pass
        if time.monotonic() >= deadline:
            return None
        time.sleep(poll)


def _all(root, ctype: int | None = None, names=None) -> list:
    import uiautomation as auto

    try:
        arr = root.Element.FindAll(DESCENDANTS, _cond(ctype, names))
        out = [auto.Control.CreateControlFromElement(arr.GetElement(i)) for i in range(arr.Length)]
    except Exception:
        return []
    return [c for c in out if c is not None]


def _until(fn, timeout: float, poll: float = 0.08):
    """Poll fn() until it returns something truthy (returned) or timeout (None)."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            val = fn()
        except Exception:
            val = None
        if val:
            return val
        if time.monotonic() >= deadline:
            return None
        time.sleep(poll)


def _walk(root, depth: int = 12):
    """Small depth-first walk (only used inside one list item); skips stale elements."""
    stack = [(root, 0)]
    while stack:
        node, d = stack.pop()
        if node is not root:
            try:
                _ = node.ControlType
            except Exception:
                continue
            yield node
        if d >= depth:
            continue
        try:
            kids = node.GetChildren()
        except Exception:
            continue
        stack.extend((k, d + 1) for k in reversed(kids))


def _name(c) -> str:
    try:
        return (c.Name or "").strip()
    except Exception:
        return ""


def _type(c) -> str:
    try:
        return c.ControlTypeName
    except Exception:
        return ""


def _cls(c) -> str:
    try:
        return c.ClassName or ""
    except Exception:
        return ""


def _ct():
    import uiautomation as auto

    return auto.ControlType


# --------------------------------------------------- background input ----
WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP = 0x0200, 0x0201, 0x0202
WM_RBUTTONDOWN, WM_RBUTTONUP, WM_MOUSEWHEEL = 0x0204, 0x0205, 0x020A
WM_KEYDOWN, WM_KEYUP, WM_CHAR = 0x0100, 0x0101, 0x0102
VK = {"esc": 0x1B, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
      "left": 0x25, "right": 0x27, "up": 0x26, "down": 0x28, "enter": 0x0D}


def _render_hwnd(top: int) -> int:
    """Chromium's content window: keyboard messages go there."""
    import win32gui

    found: list[int] = []
    try:
        win32gui.EnumChildWindows(top, lambda c, _: found.append(c)
                                  if win32gui.GetClassName(c) == "Chrome_RenderWidgetHostHWND" else None, None)
    except Exception:
        pass
    return found[0] if found else top


def _restore_quietly(h: int) -> None:
    """A minimized Discord has no layout to click on: restore it without activating it
    and keep it at the bottom of the window stack (behind the game)."""
    user32 = ctypes.windll.user32
    if not user32.IsIconic(h):
        return
    user32.ShowWindow(h, 4)  # SW_SHOWNOACTIVATE
    user32.SetWindowPos(h, 1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # HWND_BOTTOM, NOSIZE|NOMOVE|NOACTIVATE
    time.sleep(0.3)


def _client_point(h: int, ctrl, rx: float = 0.5, ry: float = 0.5) -> tuple[int, int] | None:
    import win32gui

    try:
        r = ctrl.BoundingRectangle
    except Exception:
        return None
    if r.width() <= 0 or r.height() <= 0:
        return None
    x, y = win32gui.ScreenToClient(h, (int(r.left + r.width() * rx), int(r.top + r.height() * ry)))
    left, top, right, bottom = win32gui.GetClientRect(h)
    if not (left <= x < right and top <= y < bottom):
        return None
    return x, y


def _click(win, ctrl, right: bool = False, rx: float = 0.5, ry: float = 0.5) -> bool:
    """Click an element by posting mouse messages to Discord (the real cursor stays put)."""
    import win32api

    h = win.NativeWindowHandle
    _restore_quietly(h)
    pt = _client_point(h, ctrl, rx, ry)
    if pt is None:
        return False
    lp = (pt[1] << 16) | (pt[0] & 0xFFFF)
    down, up, flag = (WM_RBUTTONDOWN, WM_RBUTTONUP, 0x0002) if right else (WM_LBUTTONDOWN, WM_LBUTTONUP, 0x0001)
    win32api.PostMessage(h, WM_MOUSEMOVE, 0, lp)
    win32api.PostMessage(h, down, flag, lp)
    win32api.PostMessage(h, up, 0, lp)
    return True


def _click_until(win, find, done, waits: tuple[float, ...], before_retry=None, right: bool = False):
    """Click what find() returns until done() is truthy (returned); None when it never was. Discord
    sometimes swallows a click, mostly the first after a while (the same command, said again, then
    worked): so look, and click once more, instead of giving up."""
    clicked = False
    for i, wait in enumerate(waits):
        if i:
            if before_retry:
                before_retry()
            if got := _until(done, 0):
                return got
            log.info("discord: click %d had no effect, clicking again", i)
        ctrl = find()
        if ctrl is None or not (_click(win, ctrl, right=True) if right else _click(win, ctrl)):
            continue
        clicked = True
        if got := _until(done, wait, poll=0.04):
            return got
    if not clicked:
        raise DiscordError("not_clickable")
    return None


def _wheel(win, ctrl, notches: int) -> bool:
    """Scroll the list under ctrl (positive = up) without touching the real mouse."""
    import win32api

    try:
        r = ctrl.BoundingRectangle
    except Exception:
        return False
    x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
    delta = (120 * notches) & 0xFFFF
    win32api.PostMessage(win.NativeWindowHandle, WM_MOUSEWHEEL, delta << 16, ((y & 0xFFFF) << 16) | (x & 0xFFFF))
    return True


def _press(win, *keys: str) -> None:
    """Post key presses (names from VK) to Discord's content window."""
    import win32api

    t = _render_hwnd(win.NativeWindowHandle)
    for k in keys:
        vk = VK[k]
        sc = win32api.MapVirtualKey(vk, 0)
        win32api.PostMessage(t, WM_KEYDOWN, vk, 1 | (sc << 16))
        win32api.PostMessage(t, WM_KEYUP, vk, 1 | (sc << 16) | (0xC0 << 24))


def _state(btn) -> bool | None:
    try:
        return btn.GetTogglePattern().ToggleState == 1
    except Exception:
        return None


# ------------------------------------------------------- mute / deafen -----
def _voice_buttons(win) -> dict:
    found = {}
    every = [n for labels in LABELS.values() for n in labels]
    for c in _all(win, _ct().ButtonControl, every):
        low = _name(c).lower()
        for kind, labels in LABELS.items():
            if kind not in found and low in labels:
                found[kind] = c
    return found


def _close_stray_menu(win) -> bool:
    """A context menu left open (by ASTRO or the user) hides the rest of Discord from
    UI Automation. Close it with a background Esc. Returns True if one was closed."""
    ct = _ct()
    if _first(win, ct.MenuControl) is None and _first(win, ct.SliderControl) is None:
        return False
    _press(win, "esc")
    return _until(lambda: _first(win, ct.MenuControl) is None and _first(win, ct.SliderControl) is None,
                  1.0) is not None


def _ready(win, timeout: float = 2.5) -> dict:
    """Wait until Discord's user panel is readable (Chromium builds its accessibility tree
    lazily). Returns the mute/deafen buttons."""
    btns = _voice_buttons(win)
    if len(btns) == len(LABELS):
        return btns
    if _close_stray_menu(win):
        btns = _voice_buttons(win)
        if len(btns) == len(LABELS):
            return btns
    return _until(lambda: (lambda b: b if len(b) == len(LABELS) else None)(_voice_buttons(win)),
                  timeout) or btns


def set_voice(kind: str, on: bool) -> tuple[bool, bool]:
    """kind 'mute' or 'deafen'. Returns (state before, state after)."""
    with _uia():
        win = _window()
        btn = _ready(win).get(kind)
        if btn is None:
            raise DiscordError("controls_not_found")
        before = bool(_state(btn))
        if before != on:
            def now():
                return _voice_buttons(win).get(kind)
            _click_until(win, now, lambda: _state(now()) == on, (0.9, 1.5))
            btn = now() or btn
        return before, bool(_state(btn))


# --------------------------------------------------------- voice status ----
@dataclass
class VoiceStatus:
    connected: bool
    channel: str          # "<channel> / <server>" or ""
    muted: bool | None
    deafened: bool | None
    sharing: bool | None


def _share_button(win):
    label = _first(win, _ct().TextControl, SHARE_LABELS)
    if label is None:
        return None
    try:
        btn = label.GetParentControl().GetPreviousSiblingControl()
    except Exception:
        return None
    return btn if btn is not None and _type(btn) == "ButtonControl" else None


def _disconnect_button(win, timeout: float = 0.0):
    return _first(win, _ct().ButtonControl, DISCONNECT_LABELS, timeout=timeout)


def _channel_link(win, timeout: float = 0.0):
    """The '<channel> / <server>' link in the connected-voice panel."""
    disc = _disconnect_button(win, timeout)
    if disc is None:
        return None
    try:
        for sib in disc.GetParentControl().GetChildren():
            if _type(sib) == "HyperlinkControl" and _name(sib):
                return sib
    except Exception:
        return None
    return None


def _status(win) -> VoiceStatus:
    btns = _ready(win)
    link = _channel_link(win)
    return VoiceStatus(
        connected=link is not None,
        channel=_name(link) if link else "",
        muted=_state(btns["mute"]) if "mute" in btns else None,
        deafened=_state(btns["deafen"]) if "deafen" in btns else None,
        sharing=_sharing(win) if link else None,
    )


def voice_status() -> VoiceStatus:
    with _uia():
        return _status(_window())


def voice_state() -> dict[str, bool]:
    st = voice_status()
    return {"mute": bool(st.muted), "deafen": bool(st.deafened)}


# ------------------------------------------------------------ join room ----
_VOICE_BTN_RE = re.compile(r"^(?P<name>.+?) \(voice channel\)")


@dataclass
class VoiceChannel:
    name: str
    score: float
    index: int            # position in the list of names it was parsed from


def parse_voice_buttons(names: list[str], query: str) -> list[VoiceChannel]:
    """Voice channels of the channel list ('<name> (voice channel), ...'), best match first."""
    q = _plain(query)
    hits, seen = [], set()
    for i, n in enumerate(names):
        m = _VOICE_BTN_RE.match(n)
        if not m or m.group("name") in seen:
            continue
        name = m.group("name")
        seen.add(name)
        score = max(fuzz.WRatio(q, _plain(name)), fuzz.partial_ratio(q, _plain(name)))
        hits.append(VoiceChannel(name, score, i))
    return sorted(hits, key=lambda h: (-h.score, h.index))


def _plain(s: str) -> str:
    """Channel names are full of emoji and decorations: keep letters and digits only."""
    import unicodedata

    s = unicodedata.normalize("NFKC", s).lower()
    s = re.sub(r"[ً-ٟـ]", "", s)  # Arabic diacritics and tatweel (ـ)
    return re.sub(r"[^\w]+", " ", s).strip()


def _shown_server(win) -> str:
    """Name of the server whose channel list Discord is showing ('' on the DM screen)."""
    for c in _all(win, _ct().ButtonControl):
        n = _name(c)
        if n.endswith(", server actions"):
            return n[: -len(", server actions")]
    return ""


def _voice_buttons_in_list(win) -> list:
    return [c for c in _all(win, _ct().ButtonControl) if " (voice channel)" in _name(c)]


def _find_voice_channel(win, query: str):
    """(button, VoiceChannel, all channel names seen). The list is virtualised, so it is
    scrolled (background wheel messages) until the channel shows up."""
    seen: list[str] = []

    def look():
        btns = _voice_buttons_in_list(win)
        names = [_name(b) for b in btns]
        for n in names:
            m = _VOICE_BTN_RE.match(n)
            if m and m.group("name") not in seen:
                seen.append(m.group("name"))
        hits = parse_voice_buttons(names, query)
        if hits and hits[0].score >= 70 and _client_point(win.NativeWindowHandle, btns[hits[0].index]):
            return btns[hits[0].index], hits[0]
        return None

    found = look()
    if found:
        return found[0], found[1], seen
    anchor = (_voice_buttons_in_list(win) or [None])[0]
    if anchor is None:
        return None, None, seen
    _wheel(win, anchor, 15)                       # top of the list
    time.sleep(0.25)
    for _ in range(15):
        found = look()
        if found:
            return found[0], found[1], seen
        before = list(seen)
        anchor = (_voice_buttons_in_list(win) or [anchor])[0]
        _wheel(win, anchor, -3)
        time.sleep(0.25)
        if seen == before and look() is None and list(seen) == before:
            break
    return None, None, seen


def join_voice(query: str, server: str = "", timeout_s: float = 6.0) -> tuple[str, list[str]]:
    """Join a voice channel of the server Discord is showing (normally the one you are
    in), without bringing Discord to the front. Returns (joined '<channel> / <server>', [])."""
    with _uia():
        win = _window()
        _ready(win)
        shown = _shown_server(win)
        if server and shown and fuzz.WRatio(_plain(server), _plain(shown)) < 70:
            raise DiscordError("other_server:" + shown)
        if not shown:
            raise DiscordError("no_server_open")
        current = _channel_link(win)
        btn, hit, seen = _find_voice_channel(win, query)
        if btn is None:
            raise DiscordError("no_match:" + " | ".join(seen[:10]))
        if current is not None and _plain(hit.name) == _plain(_name(current).rsplit(" / ", 1)[0]):
            return _name(current), []
        def joined():
            link = _channel_link(win)
            return link if link and _plain(hit.name) in _plain(_name(link)) else None
        link = _click_until(win, lambda: btn if _name(btn) else _find_voice_channel(win, query)[0], joined,
                            (2.0, max(2.0, timeout_s - 2.0)))
        if link is not None:
            return _name(link), []
        link = _channel_link(win)
        raise DiscordError("join_unconfirmed:" + (_name(link) if link else ""))


def leave_voice() -> str:
    """Disconnect from voice. Returns the channel that was left ('' if not connected)."""
    with _uia():
        win = _window()
        _ready(win)
        link = _channel_link(win)
        if link is None:
            return ""
        was = _name(link)
        if _click_until(win, lambda: _disconnect_button(win), lambda: _disconnect_button(win) is None, (1.5, 2.5)):
            return was
        raise DiscordError("leave_unconfirmed")


# --------------------------------------------------------- member volume ---
_MEMBER_STATUS = re.compile(r"(?:,\s*(?:server\s+)?(?:muted|deafened|streaming|live|video|speaking|"
                            r"camera on|screen share)(?:\s+by you)?\s*)+$", re.I)


def member_name(label: str) -> str:
    """'Nova✨, Server Deafened' -> 'Nova✨' (Discord appends voice status to the button name)."""
    return _MEMBER_STATUS.sub("", label).strip()


_AR2LAT = {"ا": "a", "أ": "a", "إ": "e", "آ": "a", "ى": "a", "ة": "a", "ء": "", "ئ": "e", "ؤ": "o",
           "ب": "b", "ت": "t", "ث": "th", "ج": "j", "ح": "h", "خ": "kh", "د": "d", "ذ": "th", "ر": "r",
           "ز": "z", "س": "s", "ش": "sh", "ص": "s", "ض": "d", "ط": "t", "ظ": "z", "ع": "a", "غ": "gh",
           "ف": "f", "ق": "q", "ك": "k", "ل": "l", "م": "m", "ن": "n", "ه": "h", "و": "o", "ي": "i",
           "پ": "p", "گ": "g", "چ": "ch", "ڤ": "v"}


def _translit(s: str) -> str:
    return "".join(_AR2LAT.get(ch, ch) for ch in s)


def _skeleton(s: str) -> str:
    return re.sub(r"[aeiouy\s]+", "", s.lower())


_SAME_SOUND = str.maketrans({"v": "f", "p": "b", "q": "k", "c": "k", "g": "k", "j": "k", "z": "s", "y": "i", "w": "o",
                             "0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "h"})


def _sounds(s: str) -> str:
    """Latin letters by sound, so that one name written in two alphabets looks alike."""
    s = s.replace("ph", "f").replace("ck", "k").replace("x", "ks").translate(_SAME_SOUND)
    return re.sub(r"(.)\1+", r"\1", s)


def name_score(spoken: str, name: str) -> float:
    """How well a spoken name ('نوفا') matches a Discord display name ('Nova✨', '! ABC | NOVA')."""
    q, n = _plain(spoken), _plain(name)
    if len(q) > 4 and q.startswith("ال") and not re.search(r"(^| )ال", n):
        q = q[2:]                            # "الراكان"
    if not q or not n:
        return 0.0
    # partial matches of a very short name fit almost anything
    best = fuzz.WRatio(q, n) if min(len(q), len(n)) > 3 else fuzz.ratio(q, n)
    t = _sounds(_translit(q))
    words = [_sounds(_translit(w)) for w in re.sub(r"_|\d+(?= |$)", " ", n).split()]
    for w in [*words, "".join(words)]:
        if len(w) >= 3 and len(t) >= 3:
            a, b = _skeleton(t), _skeleton(w)
            bones = fuzz.ratio(a, b) if len(a) >= 2 and len(b) >= 2 else fuzz.ratio(t, w) - 20
            best = max(best, (bones + fuzz.ratio(t, w)) / 2)
    return best


def member_buttons(win, channel: str) -> list:
    """Member buttons listed under the connected voice channel in the channel list.
    `channel` is the '<channel> / <server>' text of the voice panel."""
    chan = channel.split(" / ")[0].strip()
    link = next((c for c in _all(win, _ct().HyperlinkControl)
                 if _name(c).startswith(chan + " (voice channel)")), None)
    if link is None:
        return []
    item = link
    try:
        while item is not None and _type(item) != "ListItemControl":
            item = item.GetParentControl()
    except Exception:
        return []
    if item is None:
        return []
    out = []
    for c in _walk(item, 12):
        if _cls(c).startswith("voiceUser"):
            try:
                kids = c.GetChildren()
            except Exception:
                continue
            for ch in kids:
                n = _name(ch)
                if _type(ch) == "ButtonControl" and n and n.lower() not in INVITE_LABELS:
                    out.append(ch)
    return out


def _members(win, link) -> list:
    """Members of the connected channel; opens that server if its list isn't showing."""
    channel = _name(link)
    members = member_buttons(win, channel)
    if not members:
        _click(win, link)  # members are only listed when that server's channel list is showing
        members = _until(lambda: member_buttons(win, channel), 2.5, poll=0.12) or []
    return members


def list_members() -> tuple[str, list[str]]:
    """(connected channel, member names) for the voice channel the user is in."""
    with _uia():
        win = _window()
        _ready(win)
        link = _channel_link(win)
        if link is None:
            raise DiscordError("not_connected")
        return _name(link), [member_name(_name(c)) for c in _members(win, link)]


def _slider_percent(slider) -> int | None:
    """The value Discord shows ('35%'), falling back to the range value."""
    try:
        m = re.search(r"\d+", slider.GetLegacyIAccessiblePattern().Value or "")
        if m:
            return int(m.group())
    except Exception:
        pass
    try:
        return int(round(slider.GetRangeValuePattern().Value))
    except Exception:
        return None


def volume_keys(percent: int) -> list[str]:
    """Keys that move Discord's user-volume slider to percent (Home=0, PageUp=+20,
    Right=+1). Keyboard input is what Discord saves; a UIA SetValue only moves the knob."""
    p = max(0, min(200, int(percent)))
    return ["home"] + ["pageup"] * (p // 20) + ["right"] * (p % 20)


def pick_member(spoken: str, names: list[str], sure: int = 78) -> int:
    """Index of the one member meant; never a guess between two people."""
    scored = sorted(((name_score(spoken, n), i) for i, n in enumerate(names)), key=lambda x: (-x[0], x[1]))
    if not scored or scored[0][0] < sure:
        raise DiscordError("member_not_found:" + " | ".join(names[:8]))
    if len(scored) > 1 and scored[0][0] - scored[1][0] < 6:
        raise DiscordError("member_ambiguous:" + " | ".join(names[i] for s, i in scored[:4] if scored[0][0] - s < 6))
    return scored[0][1]


def _by_id(root, automation_id: str):
    import uiautomation as auto

    try:
        cond = _iuia().CreatePropertyCondition(auto.PropertyId.AutomationIdProperty, automation_id)
        el = root.Element.FindFirst(DESCENDANTS, cond)
        return auto.Control.CreateControlFromElement(el) if el else None
    except Exception:
        return None


# Entries of a person's menu, by Discord's own ids (the same in every language). "Kick" and "Ban" (out of
# the server) are other entries: they are not here and are never touched.
MENU = {"volume": "user-context-user-volume",       # missing in the user's own menu
        "mute": "user-context-mute",                # only the user stops hearing them
        "server_mute": "user-context-voice-mute",   # for everybody; only shown to those who may
        "disconnect": "user-context-voice-disconnect"}


def _menu_item(win, key: str, timeout: float = 0.0):
    item = _until(lambda: _by_id(win, MENU[key]), timeout)
    if item is not None and _client_point(win.NativeWindowHandle, item) is None:
        try:
            item.GetScrollItemPattern().ScrollIntoView(waitTime=0)      # a long menu in a small window
        except Exception:
            pass
    return item


@contextmanager
def _member_menu(member: str):
    """The menu of one person in the user's room, open: (window, their name, room). Closed again afterwards."""
    ct = _ct()
    with _uia():
        win = _window()
        _ready(win)
        _close_stray_menu(win)               # the menu read below must be this person's
        link = _channel_link(win)
        if link is None:
            raise DiscordError("not_connected")
        channel = _name(link)
        members = _members(win, link)
        if not members:
            raise DiscordError("members_not_found")
        names = [member_name(_name(c)) for c in members]
        i = pick_member(member, names)
        try:
            if _click_until(win, lambda: members[i], lambda: _first(win, ct.MenuControl), (0.9, 1.5), right=True) is None:
                raise DiscordError("menu_not_found")
            if _menu_item(win, "volume", 0.6) is None:
                raise DiscordError("is_self")
            yield win, names[i], channel
        finally:
            _close_stray_menu(win)


def set_member_volume(member: str, percent: int | None = None, change: int = 0) -> tuple[str, int, int]:
    """One person's volume for the user (Discord's 0-200 % slider), to `percent` or by `change`.
    Returns (name, wanted, new value)."""
    with _member_menu(member) as (win, name, _):
        slider = _first(win, _ct().SliderControl, timeout=1.0)
        if slider is None:
            raise DiscordError("volume_slider_not_found")
        if percent is None:
            was = _slider_percent(slider)
            if was is None:
                raise DiscordError("volume_slider_not_found")
            percent = was + change
        percent = max(0, min(200, int(percent)))
        for _ in range(2):
            _click(win, slider, rx=0.02)     # focuses the slider (inside Discord only)
            time.sleep(0.1)
            _press(win, *volume_keys(percent))
            if _until(lambda: _slider_percent(slider) == percent, 1.0, poll=0.05):
                break
        now = _slider_percent(slider)
        return name, percent, int(now if now is not None else -1)


def mute_member(member: str, on: bool, everyone: bool = False) -> tuple[str, bool]:
    """Mute one person for the user only, or in the server for everybody. Returns (name, was it so already)."""
    key = "server_mute" if everyone else "mute"
    with _member_menu(member) as (win, name, _):
        item = _menu_item(win, key, 0.5)
        if item is None:
            raise DiscordError("not_allowed:" + name)
        if _state(item) == on:
            return name, True

        def done() -> bool:
            it = _by_id(win, MENU[key])
            return it is not None and _state(it) == on
        if not _click_until(win, lambda: _menu_item(win, key), done, (1.0, 1.5)):
            raise DiscordError("mute_unconfirmed:" + name)
        return name, False


def disconnect_member(member: str) -> str:
    """Put one person out of the voice room the user is in (they can come back). Returns the name."""
    with _member_menu(member) as (win, name, channel):
        if _menu_item(win, "disconnect", 0.5) is None:      # Discord only shows it to those who may
            raise DiscordError("not_allowed:" + name)

        def gone() -> bool:
            there = [member_name(_name(c)) for c in member_buttons(win, channel)]
            return bool(there) and name not in there
        if not _click_until(win, lambda: _menu_item(win, "disconnect"), gone, (2.0, 2.0)):
            raise DiscordError("kick_unconfirmed:" + name)
        return name


# ----------------------------------------------------------- screen share --
def _picker_tab(win, which: str, timeout: float = 3.0):
    names = {"apps": ("applications", "التطبيقات"), "screens": ("entire screen", "الشاشة بأكملها")}[which]
    return _first(win, _ct().TabItemControl, names, timeout=timeout)


def _picker_sources(tab) -> list:
    try:
        panel = tab.GetParentControl().GetParentControl()
    except Exception:
        return []
    return [c for c in _all(panel, _ct().ButtonControl)
            if _name(c) and _name(c).lower() not in ("options",)]


def pick_source(names: list[str], target: str) -> int | None:
    """Index of the best source button for 'screen 2' / an app name."""
    q = _plain(target)
    m = re.search(r"(\d+)", target)
    if m and any(n.lower().startswith("screen") for n in names):
        want = f"screen {m.group(1)}"
        for i, n in enumerate(names):
            if n.lower() == want:
                return i
    scored = sorted(((max(fuzz.partial_ratio(q, _plain(n)), fuzz.WRatio(q, _plain(n))), i)
                     for i, n in enumerate(names)), key=lambda s: (-s[0], s[1]))
    return scored[0][1] if scored and scored[0][0] >= 70 else None


def _stop_stream_button(win, timeout: float = 0.0):
    return _first(win, _ct().ButtonControl, STOP_STREAM_LABELS, timeout=timeout)


def _sharing(win) -> bool:
    """Streaming = Discord shows a "Stop Streaming" button. (Checked live 2026-12-05: while you
    stream, the "Share Your Screen" button is gone, so its toggle state cannot tell.)"""
    if _stop_stream_button(win) is not None:
        return True
    btn = _share_button(win)
    return bool(btn is not None and _state(btn))


def start_share(target: str = "screen 1", timeout_s: float = 8.0) -> str:
    """Share an app window (by name) or a whole screen ('screen' / 'screen 2').
    Returns what is being shared."""
    whole = target.strip().lower() in ("", "screen", "entire screen", "الشاشة") or \
        re.fullmatch(r"(screen|الشاشة|شاشة)\s*\d*", target.strip().lower()) is not None
    with _uia():
        win = _window()
        _ready(win)
        if _channel_link(win) is None:
            raise DiscordError("not_connected")
        if _sharing(win):
            raise DiscordError("already_sharing")
        if _until(lambda: _share_button(win), 1.0) is None:
            raise DiscordError("share_button_not_found")
        which = "screens" if whole else "apps"

        def unstick() -> None:       # it may have opened without showing up here: a second click would close it
            _press(win, "esc")
            time.sleep(0.25)
        # it opens in 0.4-0.7 s, or not at all
        tab = _click_until(win, lambda: _share_button(win), lambda: _picker_tab(win, which, timeout=0),
                           (1.3, 1.6, 2.5), unstick)
        if tab is None:
            raise DiscordError("picker_not_found")
        want = target if not whole or re.search(r"\d", target) else "screen 1"
        sources, names = [], []

        def source():                # the other tab's list may still be showing, or the names still loading
            nonlocal sources, names
            sources = _picker_sources(tab)
            names = [_name(c) for c in sources]
            if whole and not any(re.match(r"(screen|الشاشة|شاشة) ?\d", n, re.I) for n in names):
                return None
            i = pick_source(names, want)
            return None if i is None else (sources[i], names[i])
        hit = _click_until(win, lambda: tab, source, (1.5, 1.5))
        if hit is None:
            _press(win, "esc")
            raise DiscordError("source_not_found:" + " | ".join(names[:10]))
        button, chosen = hit
        _click(win, button)
        start = time.monotonic()
        pressed_go = again = False
        while time.monotonic() - start < timeout_s:
            if _sharing(win):
                return chosen
            if not pressed_go:
                go = _first(win, _ct().ButtonControl, GO_LIVE_LABELS)
                if go is not None:
                    pressed_go = _click(win, go)
                elif not again and time.monotonic() - start > 2 and _picker_tab(win, which, timeout=0) and (s := source()):
                    again = _click(win, s[0])      # the picker is still waiting for a choice
            time.sleep(0.08)
        raise DiscordError("share_unconfirmed")


def stop_share() -> bool:
    """Stop sharing. Returns False if nothing was being shared."""
    with _uia():
        win = _window()
        _ready(win)
        stop = _stop_stream_button(win)
        if stop is None:
            btn = _share_button(win)
            if btn is not None and _state(btn) is False:
                return False          # "Share Your Screen" is there and off: nothing to stop, no waiting
            stop = _stop_stream_button(win, timeout=0.8)
        if stop is not None:
            if _click_until(win, lambda: _stop_stream_button(win), lambda: not _sharing(win), (1.5, 2.5)):
                return True
        else:
            btn = _share_button(win)
            if btn is None or not _state(btn):
                return False
            if not _click(win, btn):
                raise DiscordError("not_clickable")
        if _until(lambda: not _sharing(win), 4.0, poll=0.12):
            return True
        raise DiscordError("stop_unconfirmed")
