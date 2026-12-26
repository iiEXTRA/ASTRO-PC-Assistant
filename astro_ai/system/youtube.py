"""Finding the right thing on YouTube without an API key: a channel's newest video, a song on YouTube Music."""
from __future__ import annotations

import json
import re
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Iterator

from . import history

_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept-Language": "ar,en"}
_COOKIES = {"SOCS": "CAI"}               # "no" to the cookie question
_ID = re.compile(r"[\w-]{11}")
_DATA = re.compile(r"var ytInitialData = (\{.*?\});</script>", re.S)
_LENGTH = re.compile(r'"text": "\d+(:\d\d)+"')
_MEMBERS = re.compile(r"للأعضاء|لأعضاء|Members (only|first)", re.I)
_LIVE_NOW = re.compile(r"BADGE_STYLE_(TYPE_)?LIVE|THUMBNAIL_OVERLAY_BADGE_STYLE_LIVE")
_TAB = {"video": ("videos", "UULF"), "short": ("shorts", "UUSH"), "live": ("streams", "UULV")}


@dataclass
class Channel:
    id: str
    name: str
    subs: float = 0
    path: str = ""


@dataclass
class Video:
    id: str
    title: str
    channel: str = ""


class Busy(Exception):
    """YouTube wants a pause: too many requests from this network."""


def _get(url: str, timeout: float = 6):
    import httpx

    r = httpx.get(url, timeout=timeout, follow_redirects=True, headers=_HEADERS, cookies=_COOKIES)
    if r.status_code == 429 or "/sorry/" in str(r.url):
        raise Busy
    r.raise_for_status()
    return r.text


def page_data(html: str) -> dict:
    m = _DATA.search(html)
    return json.loads(m.group(1)) if m else {}


def walk(node, key: str) -> Iterator[dict]:
    """Every value stored under `key`, in page order."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k == key:
                yield v
            else:
                yield from walk(v, key)
    elif isinstance(node, list):
        for v in node:
            yield from walk(v, key)


def _subs(text: str) -> float:
    m = re.search(r"([\d.,]+)\s*(مليون|ألف|مليار|[KMB])?", text or "")
    if not m:
        return 0
    scale = {"ألف": 1e3, "K": 1e3, "مليون": 1e6, "M": 1e6, "مليار": 1e9, "B": 1e9}.get(m.group(2), 1)
    return float(m.group(1).replace(",", "") or 0) * scale


def parse_channels(data: dict) -> list[Channel]:
    out = []
    for c in walk(data, "channelRenderer"):
        # the counts moved: "videoCountText" holds the subscribers when the other one holds the @name
        texts = [str(c.get(k, {}).get("simpleText", "")) for k in ("videoCountText", "subscriberCountText")]
        subs = next((_subs(t) for t in texts if re.search("مشترك|subscriber", t)), 0)
        path = c.get("navigationEndpoint", {}).get("browseEndpoint", {}).get("canonicalBaseUrl", "")
        out.append(Channel(c.get("channelId", ""), c.get("title", {}).get("simpleText", ""), subs, path))
    return [c for c in out if c.id.startswith("UC")]


def _plain(name: str) -> str:
    t = re.sub("[أإآ]", "ا", name.lower()).replace("ة", "ه").replace("ى", "ي")
    return re.sub(r"[\W_ً-ْـ]+", "", t)


def pick_channel(said: str, found: list[Channel], known=lambda c: False) -> Channel | None:
    """The channel meant. YouTube's own order already copes with Arabic spellings of English names
    ("فالكنز" -> Falcons); fan copies with the exact name but hardly any subscribers never win."""
    if not found:
        return None
    want, top = _plain(said), max(c.subs for c in found[:6])
    same = [c for c in found[:8] if want and want in [_plain(c.name)] + [_plain(p) for p in re.split(r"[|\-–(]", c.name)]]
    real = [c for c in same if c.subs >= max(1000, top * 0.05)]
    for c in real:
        if known(c):
            return c
    if real:
        return max(real, key=lambda c: c.subs)
    return next((c for c in found if c.subs >= 1000), None)


def find_channel(said: str) -> Channel | None:
    q = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(said)
    found = parse_channels(page_data(_get(q + "&sp=EgIQAg%3D%3D")))
    hit = pick_channel(said, found, lambda c: bool(c.path) and history.visited("https://www.youtube.com" + c.path))
    if hit:
        return hit
    # nothing well known by that name: whose videos come up?
    votes: dict[str, list] = {}
    for rank, v in enumerate(list(walk(page_data(_get(q)), "videoRenderer"))[:10]):
        run = (v.get("ownerText", {}).get("runs") or [{}])[0]
        cid = run.get("navigationEndpoint", {}).get("browseEndpoint", {}).get("browseId", "")
        if cid:
            votes.setdefault(cid, [0, run.get("text", "")])[0] += 10 - rank
    if votes:
        cid, (_score, name) = max(votes.items(), key=lambda kv: kv[1][0])
        return Channel(cid, name)
    return found[0] if found else None


def parse_newest(data: dict, kind: str) -> Video | None:
    """The first real entry of a channel's tab: not a premiere still to come, not for paying members."""
    tab = _TAB[kind][0]
    shown = [t for t in walk(data, "tabRenderer") if t.get("selected")]
    if not shown or not json.dumps(shown[0].get("endpoint", {})).split('"url": "')[-1].split('"')[0].endswith("/" + tab):
        return None                       # the channel has no such tab, YouTube showed another one
    if kind == "short":
        for s in walk(shown[0], "shortsLockupViewModel"):
            vid = s.get("entityId", "").rsplit("-item-", 1)[-1]
            if _ID.fullmatch(vid):
                return Video(vid, s.get("overlayMetadata", {}).get("primaryText", {}).get("content", ""))
        return None
    for item in walk(shown[0], "lockupViewModel"):
        raw = json.dumps(item, ensure_ascii=False)
        if not _ID.fullmatch(item.get("contentId", "")) or _MEMBERS.search(raw):
            continue
        if _LENGTH.search(raw) or (kind == "live" and _LIVE_NOW.search(raw)):
            title = item.get("metadata", {}).get("lockupMetadataViewModel", {}).get("title", {}).get("content", "")
            return Video(item["contentId"], title)
    return None


def parse_feed(xml: str) -> Video | None:
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
    e = ET.fromstring(xml).find("a:entry", ns)
    return None if e is None else Video(e.findtext("yt:videoId", "", ns), e.findtext("a:title", "", ns))


def newest(channel: Channel, kind: str = "video") -> Video | None:
    tab, playlist = _TAB[kind]
    video = None
    try:
        video = parse_newest(page_data(_get(f"https://www.youtube.com/channel/{channel.id}/{tab}")), kind)
    except Busy:
        raise
    except Exception:
        pass
    if video is None:                     # the feed can be some minutes behind, so it is only the second choice
        try:
            video = parse_feed(_get(f"https://www.youtube.com/feeds/videos.xml?playlist_id={playlist}{channel.id[2:]}"))
        except Exception:
            return None
    if video:
        video.channel = channel.name
    return video


# ---------------- playlists ----------------
@dataclass
class Playlist:
    id: str
    title: str
    owner: str = ""


_titles: dict[str, str] = {}             # list id -> name, looked up once


def parse_playlists(data: dict) -> list[Playlist]:
    out = []
    for item in walk(data, "lockupViewModel"):
        if item.get("contentType") != "LOCKUP_CONTENT_TYPE_PLAYLIST":
            continue
        meta = item.get("metadata", {}).get("lockupMetadataViewModel", {})
        parts = [p.get("text", {}).get("content", "") for row in walk(meta, "metadataParts") for p in row]
        out.append(Playlist(item.get("contentId", ""), meta.get("title", {}).get("content", ""), parts[0] if parts else ""))
    return [p for p in out if p.id and p.title]


def best_playlist(said: str, found: list[Playlist], at_least: float = 0) -> Playlist | None:
    """YouTube's first one, unless another fits the words clearly better."""
    from rapidfuzz import fuzz

    if not found:
        return None
    fits = [fuzz.token_set_ratio(_words(said), _words(p.title + " " + p.owner)) for p in found[:30]]
    top = max(fits)
    if top < at_least:
        return None
    return found[fits.index(top)] if top > fits[0] + 10 else found[0]


def search_playlist(said: str) -> Playlist | None:
    q = urllib.parse.quote_plus(said)
    return best_playlist(said, parse_playlists(page_data(
        _get(f"https://www.youtube.com/results?search_query={q}&sp=EgIQAw%3D%3D"))))


def channel_playlists(channel: Channel) -> list[Playlist]:
    data = page_data(_get(f"https://www.youtube.com/channel/{channel.id}/playlists"))
    shown = [t for t in walk(data, "tabRenderer") if t.get("selected")]
    found = parse_playlists(shown[0]) if shown and "/playlists" in json.dumps(shown[0].get("endpoint", {})) else []
    for p in found:
        p.owner = channel.name
    return found


def playlist_videos(list_id: str) -> list[Video]:
    """In order, up to the first hundred; nothing for a private one."""
    out = []
    for item in walk(page_data(_get("https://www.youtube.com/playlist?list=" + list_id)), "lockupViewModel"):
        if item.get("contentType") == "LOCKUP_CONTENT_TYPE_VIDEO" and _ID.fullmatch(item.get("contentId", "")) \
                and _LENGTH.search(json.dumps(item)):
            title = item.get("metadata", {}).get("lockupMetadataViewModel", {}).get("title", {}).get("content", "")
            out.append(Video(item["contentId"], title))
    return out


def playlist_title(list_id: str) -> str:
    if list_id not in _titles:
        try:
            url = urllib.parse.quote("https://www.youtube.com/playlist?list=" + list_id, safe="")
            _titles[list_id] = json.loads(_get(f"https://www.youtube.com/oembed?format=json&url={url}", 3)).get("title", "")
        except Exception as exc:
            if getattr(getattr(exc, "response", None), "status_code", 0) not in (400, 401, 403, 404):
                return ""                 # no connection just now: ask again next time
            _titles[list_id] = ""         # private, or gone
    return _titles[list_id]


def played_playlist(said: str, seen: list[history.Visit], ask: bool) -> tuple[Playlist, history.Visit] | None:
    """One the user has played before, by its name. Names the browser did not keep are asked from
    YouTube only with `ask`, and only for the latest few: many requests at once make it suspicious."""
    from concurrent.futures import ThreadPoolExecutor

    from rapidfuzz import fuzz

    mine = [v for v in seen if v.list_id.startswith("PL")][:40]
    wanted = [v.list_id for v in mine if not v.title and v.list_id not in _titles][:12] if ask else []
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(playlist_title, wanted))
    names = [v.title or _titles.get(v.list_id, "") for v in mine]
    fits = [(fuzz.ratio(_words(said), _words(n)) if n else 0, -i) for i, n in enumerate(names)]
    score, at = max(fits, default=(0, 0))
    return (Playlist(mine[-at].list_id, names[-at]), mine[-at]) if score >= 80 else None


def find_song(query: str) -> Video | None:
    """The song (not video) on YouTube Music that fits the words best."""
    import httpx

    r = httpx.post("https://music.youtube.com/youtubei/v1/search?prettyPrint=false", timeout=6,
                   headers={**_HEADERS, "Origin": "https://music.youtube.com"},
                   json={"context": {"client": {"clientName": "WEB_REMIX", "clientVersion": "1.20250101.01.00", "hl": "ar"}},
                         "query": query, "params": "EgWKAQIIAWoKEAkQBRAKEAMQBA=="})
    return parse_song(r.json(), query)


def parse_song(data: dict, query: str = "") -> Video | None:
    from rapidfuzz import fuzz

    songs = []
    for item in walk(data, "musicResponsiveListItemRenderer"):
        vid = item.get("playlistItemData", {}).get("videoId", "")
        texts = [r.get("text", "") for col in walk(item.get("flexColumns", []), "text") for r in col.get("runs", [])]
        if _ID.fullmatch(vid) and texts:
            songs.append(Video(vid, texts[0], texts[1] if len(texts) > 1 else ""))
    # the first one, unless a later one matches the words clearly better
    fits = [fuzz.token_set_ratio(_words(query), _words(s.title + " " + s.channel)) for s in songs[:8]]
    return songs[fits.index(max(fits))] if fits and max(fits) > fits[0] + 10 else songs[0] if songs else None


def _words(text: str) -> str:
    return " ".join(_plain(w) for w in text.split())


def title_of(video_id: str) -> str:
    """When the browser did not keep the title."""
    try:
        url = urllib.parse.quote(f"https://www.youtube.com/watch?v={video_id}", safe="")
        return json.loads(_get(f"https://www.youtube.com/oembed?format=json&url={url}", 3)).get("title", "")
    except Exception:
        return ""
