"""The playlists saved in the user's own YouTube account.

They are read off youtube.com/feed/playlists as the user's own browser shows it (UI Automation):
no password, no cookies, no account access. Names and links are kept in a file on this PC, so the
page is opened only the first time and when a name is not among them.
"""
from __future__ import annotations

import json
import logging
import re
import time
import urllib.parse
from dataclasses import asdict, dataclass

from ..config import data_dir
from . import browser, web
from .windows import Win, list_windows

log = logging.getLogger(__name__)
PAGE = "https://www.youtube.com/feed/playlists"
_FILE = "my_playlists.json"
_PAGE_TITLE = re.compile(r"^(\(\d+\+?\) )?(playlists|قوائم التشغيل)\b", re.I)


@dataclass
class Saved:
    id: str
    title: str
    url: str            # as the page links it: with the first video, so it starts by itself


def load() -> tuple[list[Saved], float]:
    """(lists, when they were read); ([], 0) before the first time."""
    try:
        raw = json.loads((data_dir() / _FILE).read_text("utf-8"))
        return [Saved(**x) for x in raw["lists"]], float(raw["at"])
    except (OSError, ValueError, KeyError, TypeError):
        return [], 0.0


def _save(lists: list[Saved]) -> None:
    text = json.dumps({"at": time.time(), "lists": [asdict(x) for x in lists]}, ensure_ascii=False)
    (data_dir() / _FILE).write_text(text, "utf-8")


def from_links(links: list[tuple[str, str, str]]) -> list[Saved]:
    """(name, address, class) of the page's links -> its playlists. Only the title of each card counts:
    the others on it say 'view full playlist'."""
    out: dict[str, Saved] = {}
    for name, url, cls in links:
        p = urllib.parse.urlsplit(url)
        q = urllib.parse.parse_qs(p.query)
        lid = q.get("list", [""])[0]
        if "LockupMetadataViewModelTitle" not in cls or not name.strip() or p.hostname != "www.youtube.com" \
                or not re.fullmatch(r"[\w-]{2,64}", lid):
            continue
        vid = q.get("v", [""])[0]
        link = f"https://www.youtube.com/watch?v={vid}&list={lid}" if re.fullmatch(r"[\w-]{11}", vid) \
            else f"https://www.youtube.com/playlist?list={lid}&playnext=1&index=1"
        out.setdefault(lid, Saved(lid, name.strip(), link))
    return list(out.values())


def find(said: str, lists: list[Saved], at_least: float) -> Saved | None:
    """By name, the way speech recognition may have heard it (spaces and spelling differ)."""
    from rapidfuzz import fuzz

    from .youtube import _plain

    want = _plain(said)

    def fit(name: str) -> float:
        name = _plain(name)
        if not name or not want:
            return 0
        whole = fuzz.ratio(want, name)
        # part of a longer name ("الفجر" for "نسمات الفجر")
        return max(whole, 0.95 * fuzz.partial_ratio(want, name)) if 4 <= len(want) <= len(name) else whole

    best = max(lists, key=lambda x: fit(x.title), default=None)
    return best if best and fit(best.title) >= at_least else None


def _page_window(any_language: bool = False) -> Win | None:
    wins = [w for w in list_windows() if w.process.lower() in browser.NAMES | {web.default_browser().name}]
    hit = next((w for w in wins if _PAGE_TITLE.search(w.title)), None)
    if hit is None and any_language:         # YouTube in another language: the tab just opened, in front
        hit = next((w for w in wins[:1] if "YouTube" in w.title), None)
    return hit


def refresh() -> list[Saved]:
    """Open the page in the user's browser, read it, close it again. [] when it shows none (not signed in)."""
    import uiautomation as auto
    import win32gui

    web.open_url(PAGE)
    started = time.time()
    win = None
    while win is None and time.time() < started + 12:
        time.sleep(0.15)
        win = _page_window(any_language=time.time() > started + 4)
    if win is None:
        return []
    lists: list[Saved] = []
    with auto.UIAutomationInitializerInThread():
        it = auto.uiautomation._AutomationClient.instance().IUIAutomation
        is_link = it.CreatePropertyCondition(30003, 50005)
        still, deadline = 0, time.time() + 10
        while time.time() < deadline and still < 3:
            if not lists:            # an older tab of the same page may lie in a covered window: take the front one
                win = _page_window(any_language=time.time() > started + 4) or win
            inner: list[int] = []
            win32gui.EnumChildWindows(win.hwnd, lambda h, _: inner.append(h) or True, None)
            links, last = [], None
            for h in [h for h in inner if win32gui.GetClassName(h) == "Chrome_RenderWidgetHostHWND"] + [win.hwnd]:
                try:
                    found = auto.ControlFromHandle(h).Element.FindAll(4, is_link)
                except Exception:
                    continue
                for i in range(found.Length):
                    try:
                        el = found.GetElement(i)
                        cls = el.CurrentClassName or ""
                        if "LockupMetadataViewModelTitle" in cls:
                            last = auto.Control.CreateControlFromElement(el)
                            links.append((el.CurrentName or "", last.GetValuePattern().Value, cls))
                    except Exception:
                        continue            # the page is still being built
                if links:
                    break
            now = from_links(links)
            still = still + 1 if now and len(now) == len(lists) else 0
            lists = now if len(now) >= len(lists) else lists
            if last is not None:            # further down the page there may be more
                try:
                    last.GetScrollItemPattern().ScrollIntoView(waitTime=0)
                except Exception:
                    pass
            time.sleep(0.3)
    if lists:
        _save(lists)
    shown = _page_window()
    if lists and (shown and shown.hwnd == win.hwnd or win32gui.GetWindowText(win.hwnd) == win.title):
        browser.close_shown_tab(win)        # still our tab on show: put it away
    log.info("saved playlists read: %d in %.1f s", len(lists), time.time() - started)
    return lists


def pick(said: str, at_least: float, max_age_s: float) -> Saved | None:
    """From what is known; if it is not there and that is older than max_age_s, the page is read again."""
    lists, at = load()
    hit = find(said, lists, at_least)
    if hit is None and time.time() - at > max_age_s:
        hit = find(said, refresh(), at_least)
    return hit
