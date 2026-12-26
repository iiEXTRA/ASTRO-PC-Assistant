"""What was last watched or listened to on YouTube, from the browsers' own history on this PC.

Only YouTube addresses are ever read, only when the user asks for "the last video I watched",
and nothing of it leaves the PC (the AI gets no titles).
"""
from __future__ import annotations

import glob
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

_CHROME_EPOCH = 11_644_473_600          # seconds between 1601 and 1970
_PREFIX = {"video": ("https://www.youtube.com/watch?", "https://m.youtube.com/watch?"),
           "short": ("https://www.youtube.com/shorts/",),
           "song": ("https://music.youtube.com/watch?",)}
_ID = re.compile(r"[\w-]{11}")
_TITLE_NOISE = re.compile(r"[\u200e\u200f\u202a-\u202e]|^\(\d+\+?\)\s*|\s*[-|–]\s*YouTube( Music)?$")


@dataclass
class Visit:
    video_id: str
    title: str          # "" when the browser only kept "YouTube"
    when: float
    kind: str
    list_id: str = ""   # the playlist or mix it was playing in


def _chromium_files() -> list[str]:
    local, roaming = os.environ.get("LOCALAPPDATA", ""), os.environ.get("APPDATA", "")
    found = []
    for pattern in (rf"{local}\*\User Data\*\History", rf"{local}\*\*\User Data\*\History",      # Chrome, Edge, Brave, Vivaldi...
                    rf"{roaming}\Opera Software\*\History", rf"{roaming}\Opera Software\*\*\History",
                    rf"{roaming}\Opera Software\*\_side_profiles\*\*\History"):
        found += glob.glob(pattern)
    return found


def _firefox_files() -> list[str]:
    return glob.glob(rf"{os.environ.get('APPDATA', '')}\Mozilla\Firefox\Profiles\*\places.sqlite")


def _rows(db: str, sql: str, args: tuple) -> list[tuple]:
    # The running browser keeps its history locked: read the file as it is, without locks.
    con = sqlite3.connect(Path(db).as_uri() + "?immutable=1", uri=True, timeout=1)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def _chromium(db: str, prefix: str, limit: int) -> list[tuple[str, str, float]]:
    end = prefix[:-1] + chr(ord(prefix[-1]) + 1)            # a range uses the index: a few milliseconds
    rows = _rows(db, "SELECT url, title, last_visit_time FROM urls WHERE url >= ? AND url < ? AND last_visit_time > 0 "
                     "ORDER BY last_visit_time DESC LIMIT ?", (prefix, end, limit))
    return [(u, t or "", w / 1e6 - _CHROME_EPOCH) for u, t, w in rows]


def _firefox(db: str, prefix: str, limit: int) -> list[tuple[str, str, float]]:
    """Firefox writes to a side file first, so its two files are read from a short-lived copy."""
    with tempfile.TemporaryDirectory(prefix="astro-") as tmp:
        copy = os.path.join(tmp, "p.sqlite")
        shutil.copyfile(db, copy)
        if os.path.exists(db + "-wal"):
            shutil.copyfile(db + "-wal", copy + "-wal")
        con = sqlite3.connect(copy)
        try:
            rows = con.execute("SELECT url, title, last_visit_date FROM moz_places WHERE url >= ? AND url < ? AND "
                               "last_visit_date > 0 ORDER BY last_visit_date DESC LIMIT ?",
                               (prefix, prefix + "\uffff", limit)).fetchall()
        finally:
            con.close()
    return [(u, t or "", w / 1e6) for u, t, w in rows]


def _video_id(url: str) -> str:
    p = urllib.parse.urlsplit(url)
    vid = p.path.split("/")[2] if p.path.startswith("/shorts/") else urllib.parse.parse_qs(p.query).get("v", [""])[0]
    return vid if _ID.fullmatch(vid) else ""


def _list_id(url: str) -> str:
    found = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get("list", [""])[0]
    # TL...: a queue YouTube made up for that one visit
    return found if re.fullmatch(r"[\w-]{2,64}", found) and not found.startswith("TL") else ""


def clean_title(title: str) -> str:
    t = title.strip()
    for _ in range(3):
        t = _TITLE_NOISE.sub("", t).strip()
    return "" if t in ("YouTube", "YouTube Music") or "youtube.com/" in t else t


def _read_all(prefix: str, limit: int) -> list[tuple[str, str, float]]:
    rows = []
    for files, read in ((_chromium_files(), _chromium), (_firefox_files(), _firefox)):
        for db in files:
            for attempt in range(2):        # the browser may be writing at this very moment
                try:
                    rows += read(db, prefix, limit)
                    break
                except (sqlite3.Error, OSError) as exc:
                    if attempt:
                        log.info("a browser history could not be read: %s", type(exc).__name__)
                    time.sleep(0.05)
    return rows


def last_played(kind: str = "video", limit: int = 40) -> list[Visit]:
    """Newest first, over every browser and profile, each video once."""
    rows = [r for prefix in _PREFIX[kind] for r in _read_all(prefix, limit)]
    out: dict[str, Visit] = {}
    for url, title, when in sorted(rows, key=lambda r: -r[2]):
        vid = _video_id(url)
        if not vid or when > time.time() + 86400:
            continue
        seen = out.setdefault(vid, Visit(vid, clean_title(title), when, kind, _list_id(url)))
        seen.title = seen.title or clean_title(title)
    return list(out.values())[:limit]


def lists_played(music: bool = False) -> list[Visit]:
    """Playlists and mixes, newest first, each once: with the video that was last on in it
    (video_id "" when only the list's own page was opened)."""
    host = "https://music.youtube.com/" if music else "https://www.youtube.com/"
    out: dict[str, Visit] = {}
    for url, _title, when in sorted(_read_all(host + "watch?", 5000), key=lambda r: -r[2]):
        lid, vid = _list_id(url), _video_id(url)
        if lid and vid:
            out.setdefault(lid, Visit(vid, "", when, "list", lid))
    for url, title, when in sorted(_read_all(host + "playlist?", 500), key=lambda r: -r[2]):
        lid = _list_id(url)
        if lid:
            seen = out.setdefault(lid, Visit("", "", when, "list", lid))
            seen.title = seen.title or clean_title(title)      # here, unlike above, it is the list's name
    return sorted(out.values(), key=lambda v: -v.when)


def visited(url_prefix: str) -> bool:
    """Whether the user has opened this address (used to tell channels of the same name apart)."""
    return any(True for db in _chromium_files() for _ in _safe(db, url_prefix))


def _safe(db: str, prefix: str) -> list:
    try:
        return _chromium(db, prefix, 1)
    except (sqlite3.Error, OSError):
        return []
