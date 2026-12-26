"""Default browser, web search, YouTube and media playback control."""
from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
import time
import urllib.parse
from dataclasses import dataclass

import psutil

SEARCH_URLS = {
    "google": "https://www.google.com/search?q={}",
    "youtube": "https://www.youtube.com/results?search_query={}",
    "bing": "https://www.bing.com/search?q={}",
}
_YT_WATCH = re.compile(r"^https://(www\.)?youtube\.com/watch\?v=[\w-]{6,20}$")


# ------------------------------------------------------------- browser ------
@dataclass
class Browser:
    prog_id: str
    exe: str           # normcased path, '' if unknown
    name: str          # e.g. "opera.exe"


def default_browser() -> Browser:
    import winreg

    prog_id, exe = "", ""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice") as k:
            prog_id = winreg.QueryValueEx(k, "ProgId")[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, prog_id + r"\shell\open\command") as k:
            cmd = winreg.QueryValueEx(k, "")[0]
        exe = shlex.split(cmd, posix=False)[0].strip('"')
    except OSError:
        pass
    exe = os.path.normcase(exe) if exe else ""
    return Browser(prog_id, exe, os.path.basename(exe) if exe else "")


def normalize_url(raw: str) -> str | None:
    """Only plain web addresses: http(s), a real host, no spaces or control chars.
    'youtube.com' -> 'https://youtube.com'. Anything else (file:, javascript:, ...) -> None."""
    s = raw.strip()
    if not s or any(c.isspace() or ord(c) < 32 for c in s):
        return None
    if "://" not in s:
        s = "https://" + s
    p = urllib.parse.urlsplit(s)
    if p.scheme not in ("http", "https") or not p.hostname or "." not in p.hostname:
        return None
    return urllib.parse.urlunsplit(p)


def search_url(query: str, engine: str = "google") -> str:
    return SEARCH_URLS[engine].format(urllib.parse.quote_plus(query))


def browser_running(b: Browser) -> bool:
    if not b.name:
        return False
    for p in psutil.process_iter(["name"]):
        if (p.info.get("name") or "").lower() == b.name.lower():
            return True
    return False


def open_url(url: str, wait_s: float = 6.0) -> bool | None:
    """Open in the default browser. True = browser process confirmed, None = unknown."""
    os.startfile(url)  # Windows hands http(s) URLs to the default browser
    b = default_browser()
    if not b.name:
        return None
    deadline = time.time() + wait_s
    while time.time() < deadline:
        if browser_running(b):
            return True
        time.sleep(0.2)
    return None


# -------------------------------------------------------------- YouTube -----
def youtube_first(query: str, timeout_s: float = 15.0) -> tuple[str, str] | None:
    """(title, watch URL) of the first YouTube search result, without an API key."""
    quick = _youtube_quick(query)
    if quick:
        return quick
    import yt_dlp

    opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True,
            "socket_timeout": timeout_s, "noplaylist": True}
    with yt_dlp.YoutubeDL(opts) as y:
        info = y.extract_info("ytsearch1:" + query, download=False)
    for e in (info or {}).get("entries") or []:
        url = e.get("url") or ""
        if not url and e.get("id"):
            url = "https://www.youtube.com/watch?v=" + e["id"]
        if _YT_WATCH.match(url):
            return e.get("title") or query, url
    return None


_YT_FIRST = re.compile(r'"videoRenderer":\{"videoId":"([\w-]{11})".*?"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"', re.S)


def parse_youtube_results(html: str) -> tuple[str, str] | None:
    m = _YT_FIRST.search(html)
    if not m:
        return None
    return json.loads(f'"{m.group(2)}"'), "https://www.youtube.com/watch?v=" + m.group(1)


def _youtube_quick(query: str) -> tuple[str, str] | None:
    """The first result from YouTube's own results page: under a second. None = use yt-dlp."""
    import httpx

    try:
        r = httpx.get(search_url(query, "youtube"), timeout=4, follow_redirects=True,
                      headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept-Language": "ar,en"},
                      cookies={"SOCS": "CAI"})
        return parse_youtube_results(r.text)
    except Exception:
        return None


# ---------------------------------------------------------------- media -----
@dataclass
class NowPlaying:
    app: str
    title: str
    artist: str
    status: str       # playing / paused / stopped / ...


_STATUS = {0: "closed", 1: "opened", 2: "changing", 3: "stopped", 4: "playing", 5: "paused"}


async def _manager():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M

    return await M.request_async()


async def _describe(s) -> NowPlaying:
    props = await s.try_get_media_properties_async()
    status = _STATUS.get(int(s.get_playback_info().playback_status), "unknown")
    return NowPlaying(s.source_app_user_model_id or "", props.title or "", props.artist or "", status)


def now_playing() -> list[NowPlaying]:
    async def run():
        m = await _manager()
        return [await _describe(s) for s in m.get_sessions()]
    return asyncio.run(run())


def media_command(action: str) -> tuple[NowPlaying, NowPlaying] | None:
    """play / pause / play_pause / next / previous / stop on the current media session.
    Returns (state before, state after), or None when no app has a media session."""
    async def run():
        m = await _manager()
        s = m.get_current_session()
        if s is None:
            return None
        before = await _describe(s)
        op = {"play": s.try_play_async, "pause": s.try_pause_async,
              "play_pause": s.try_toggle_play_pause_async, "next": s.try_skip_next_async,
              "previous": s.try_skip_previous_async, "stop": s.try_stop_async}[action]
        await op()
        want = {"play": "playing", "pause": "paused", "stop": "stopped",
                "play_pause": "paused" if before.status == "playing" else "playing"}.get(action)
        now = before
        for _ in range(12):   # done as soon as the player shows it, 1.2 s at most
            await asyncio.sleep(0.1)
            now = await _describe(s)
            if now.status == want or (want is None and now.title != before.title):
                break
        return before, now
    return asyncio.run(run())


def can_skip(action: str) -> tuple[bool, NowPlaying] | None:
    """Whether the current player lets Windows go to the next / previous one."""
    async def run():
        s = (await _manager()).get_current_session()
        if s is None:
            return None
        c = s.get_playback_info().controls
        return bool(c.is_next_enabled if action == "next" else c.is_previous_enabled), await _describe(s)
    return asyncio.run(run())


def playing_now() -> set[tuple[str, str]]:
    try:
        return {(np.app, np.title) for np in now_playing() if np.status == "playing"}
    except Exception:
        return set()


def wait_for_playing(title_hint: str, timeout_s: float = 10.0, before: set | None = None) -> NowPlaying | None:
    """Poll the media sessions until something whose title resembles title_hint plays. With `before`
    (playing_now() from before the page was opened) anything new in the default browser counts too:
    an advert first, or the title in another language."""
    stem = default_browser().name.removesuffix(".exe") if before is not None else ""
    from rapidfuzz import fuzz

    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            for np in now_playing():
                if np.status != "playing":
                    continue
                if np.title and fuzz.partial_ratio(title_hint.lower(), np.title.lower()) >= 70:
                    return np
                if stem and np.title and stem in np.app.lower() and (np.app, np.title) not in before:
                    return np
        except Exception:
            pass
        time.sleep(0.3)
    return None
