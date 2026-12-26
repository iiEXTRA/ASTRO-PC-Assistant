"""Last watched, newest upload, and the browser's tabs (no network, no real browser)."""
import json
import sqlite3
import threading
import time

import pytest

from astro_ai.brain.fastpath import understand
from astro_ai.brain.orchestrator import Orchestrator
from astro_ai.core.executor import Executor
from astro_ai.core.permissions import PermissionManager
from astro_ai.core.storage import Storage
from astro_ai.core.tools import ToolRegistry
from astro_ai.system import browser, history, mylists, web, youtube
from astro_ai.system.tools import register_system_tools
from astro_ai.system.windows import Win


def _chrome_history(path, rows):
    path.parent.mkdir(parents=True)
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE urls (id INTEGER PRIMARY KEY, url TEXT, title TEXT, last_visit_time INTEGER)")
    con.execute("CREATE INDEX i ON urls (url)")
    for url, title, ago in rows:
        con.execute("INSERT INTO urls (url, title, last_visit_time) VALUES (?,?,?)",
                    (url, title, int((time.time() - ago + 11_644_473_600) * 1e6)))
    con.commit()
    return con


@pytest.fixture
def pc(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "L"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "R"))
    chrome = _chrome_history(tmp_path / "L/Google/Chrome/User Data/Profile 2/History", [
        ("https://www.youtube.com/watch?v=AAAAAAAAAAA&t=30s", "(50) Older - YouTube", 9000),
        ("https://www.youtube.com/watch?v=CCCCCCCCCCC", "Third - YouTube", 20000),
        ("https://www.youtube.com/@Falcons", "Falcons", 5),
        ("https://bank.example/secret", "private", 1),
        ("https://music.youtube.com/watch?v=SSSSSSSSSSS&list=RD1", "المسافر | YouTube Music", 90 * 86400)])
    opera = _chrome_history(tmp_path / "R/Opera Software/Opera GX Stable/Default/History", [
        ("https://www.youtube.com/watch?v=BBBBBBBBBBB", "YouTube", 60),
        ("https://www.youtube.com/watch?v=BBBBBBBBBBB&pp=x", "(3) \u202bالأخير\u202c - YouTube", 70)])
    fox = tmp_path / "R/Mozilla/Firefox/Profiles/x/places.sqlite"
    fox.parent.mkdir(parents=True)
    con = sqlite3.connect(fox)
    con.execute("CREATE TABLE moz_places (url TEXT, title TEXT, last_visit_date INTEGER)")
    con.execute("INSERT INTO moz_places VALUES (?,?,?)",
                ("https://www.youtube.com/watch?v=FFFFFFFFFFF", "Fox - YouTube", int((time.time() - 600) * 1e6)))
    con.commit()
    con.close()
    opera.execute("BEGIN EXCLUSIVE")            # a running browser keeps it locked
    yield
    opera.close()
    chrome.close()


def test_last_watched_over_all_browsers(pc):
    seen = history.last_played("video")
    assert [(v.video_id[0], v.title) for v in seen] == [("B", "الأخير"), ("F", "Fox"), ("A", "Older"), ("C", "Third")]
    assert [(v.video_id[0], v.title) for v in history.last_played("song")] == [("S", "المسافر")]
    assert history.last_played("short") == []
    assert history.visited("https://www.youtube.com/@Falcons") and not history.visited("https://www.youtube.com/@Nobody")


@pytest.fixture
def ask(pc, monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr(web, "open_url", lambda url, wait_s=0: opened.append(url))
    monkeypatch.setattr(youtube, "title_of", lambda vid: "")
    monkeypatch.setattr(web, "wait_for_playing", lambda title, timeout_s=0, before=None: title)
    monkeypatch.setattr(web, "playing_now", set)
    storage = Storage(tmp_path / "a.db")
    registry = ToolRegistry()
    register_system_tools(registry)
    o = Orchestrator(lambda: pytest.fail("the AI was asked"), Executor(registry, PermissionManager(), storage), local=understand)
    yield (lambda text: o.handle(text, None, threading.Event())), opened, o
    storage.close()


def test_last_video_plays_exactly_that_one(ask):
    run, opened, o = ask
    r = run("شغل لي اخر مقطع شفته انا في اليوتيوب")
    assert opened == ["https://www.youtube.com/watch?v=BBBBBBBBBBB"] and r.reply == "تم، شغلت «الأخير»."
    assert r.speech == "تم، شغلت آخر مقطع شفته."  # the title is not sent to the online voice
    assert "الأخير" not in str(o._history)      # what was watched is not told to the AI later


def test_last_song_and_nothing_found(ask):
    run, opened, _o = ask
    r = run("شغل اخر اغنية سمعتها في يوتيوب ميوزك")
    assert opened == ["https://music.youtube.com/watch?v=SSSSSSSSSSS&list=RD1"] and "قبل 3 أشهر" in r.reply
    r = run("شغل اخر شورت شفته")
    assert r.status == "failed" and "ما لقيت" in r.reply and len(opened) == 1


def test_newest_upload_says_which(ask, monkeypatch):
    run, opened, _o = ask
    asked = []
    monkeypatch.setattr(youtube, "find_channel", lambda name: asked.append(name) or youtube.Channel("UC1", "MjrmGames"))
    monkeypatch.setattr(youtube, "newest", lambda ch, kind: youtube.Video("NNNNNNNNNNN", "الجديد"))
    r = run("شغل اخر مقطع لريان مجرم قيمز")
    assert asked == ["ريان مجرم قيمز"] and opened == ["https://www.youtube.com/watch?v=NNNNNNNNNNN"]
    assert r.reply == "تم، آخر مقطع من MjrmGames: «الجديد»."


C = youtube.Channel


@pytest.mark.parametrize("said,found,want", [
    ("فالكنز", [C("1", "Falcons", 4e6), C("2", "HamadSenpai", 7e5)], "1"),                  # YouTube's order
    ("ثمانية", [C("1", "رياضة ثمانية", 6e5), C("2", "ثمانية", 1.3e6)], "2"),                # the exact name
    ("ريان مجرم قيمز", [C("1", "MjrmGames", 12e6), C("2", "ريان مجرم قيمز", 30)], "1"),     # not a fan copy
    ("سكيب", [C("1", "سكيب", 10)], None), ("x", [], None),
])
def test_picks_the_channel_meant(said, found, want):
    hit = youtube.pick_channel(said, found)
    assert (hit.id if hit else None) == want


def _tab(url, items):
    return {"tabs": [{"tabRenderer": {"endpoint": {"x": {"url": url}}, "selected": True, "content": items}}]}


def _item(vid, *texts):
    return {"lockupViewModel": {"contentId": vid, "badges": [{"text": t} for t in texts],
                                "metadata": {"lockupMetadataViewModel": {"title": {"content": vid[0]}}}}}


def test_newest_skips_premieres_and_members_only():
    items = [_item("P" * 11, "العرض الأول"), _item("M" * 11, "12:00", "للأعضاء فقط"), _item("V" * 11, "29:13"), _item("W" * 11, "5:00")]
    assert youtube.parse_newest(_tab("/@x/videos", items), "video").id == "V" * 11
    assert youtube.parse_newest(_tab("/@x/featured", items), "video") is None        # no such tab


def test_song_fits_the_words():
    def song(vid, *texts):
        return {"musicResponsiveListItemRenderer": {"playlistItemData": {"videoId": vid * 11}, "flexColumns": [
            {"text": {"runs": [{"text": t}]}} for t in texts]}}
    data = json.loads(json.dumps([song("a", "أبعاد", "محمد عبده"), song("b", "مقادير", "طلال مداح")]))
    assert youtube.parse_song(data, "مقادير طلال مداح").title == "مقادير"
    assert youtube.parse_song(data, "").title == "أبعاد"


def test_browser_window_choice():
    ops, chrome, game = (Win(i, "t", i, p, "c:/" + p) for i, p in ((1, "opera.exe"), (2, "chrome.exe"), (3, "game.exe")))
    assert browser.pick_window([game, chrome, ops], game, "opera.exe") is ops
    assert browser.pick_window([chrome, ops], chrome, "opera.exe") is chrome         # the one in front
    assert browser.pick_window([game], game, "opera.exe") is None


@pytest.mark.parametrize("text,name,args", [
    ("شغّل آخر مقطع فالكنز في اليوتيوب.", "play_latest", {"channel": "فالكنز", "what": "video"}),
    ("افتح لي اليوتيوب على آخر مقطع نزله فالكنز.", "play_latest", {"channel": "فالكنز", "what": "video"}),
    ("افتح آخر مقطع لمجرم جيمز في قناته في اليوتيوب.", "play_latest", {"channel": "مجرم جيمز", "what": "video"}),
    ("شغل آخر بث للعكراوي", "play_latest", {"channel": "العكراوي", "what": "live"}),
    ("شغل آخر مقطع كنت أشوفه", "play_last", {"what": "video"}),
    ("شغل المسافر في يوتيوب ميوزك", "play_youtube", {"query": "المسافر", "service": "music"}),
    ("افتح يوتيوب", "open_website", {"url": "youtube.com"}),
    ("ابحث في قوقل عن سعر الذهب", "web_search", {"query": "سعر الذهب", "engine": "google"}),
    ("سكر التاب", "browser_control", {"action": "close_tab"}),
    ("ارجع للصفحة السابقة", "browser_control", {"action": "back"}),
    ("افتح المتصفح", "browser_control", {"action": "open"}),
    ("play the last video i watched", "play_last", {"what": "video"}),
])
def test_browser_sentences(text, name, args):
    call = understand(text)
    assert call is not None and (call.name, call.args) == (name, args)


@pytest.mark.parametrize("text", ["شغل آخر مقطع لمباراة الهلال والنصر", "شغل آخر مقطع لريان وافتح ديسكورد", "حدث",
                                  "شغل آخر مقطع", "ابحث عن سعر الذهب", "شغل آخر اغنية"])
def test_unsure_browser_sentences_go_to_the_ai(text):
    assert understand(text) is None


# ---------------- playlists ----------------
def _list(lid, title, owner):
    return {"lockupViewModel": {"contentType": "LOCKUP_CONTENT_TYPE_PLAYLIST", "contentId": lid, "metadata": {
        "lockupMetadataViewModel": {"title": {"content": title}, "metadata": {"rows": [
            {"metadataParts": [{"text": {"content": owner}}, {"text": {"content": "قائمة تشغيل"}}]}]}}}}}


def test_playlist_fits_the_words():
    found = youtube.parse_playlists({"x": [_list("PL1", "حكاية لوفي", "انمي"), _list("PL2", "Lofi House", "Lofi Girl")]})
    assert [(p.id, p.owner) for p in found] == [("PL1", "انمي"), ("PL2", "Lofi Girl")]
    assert youtube.best_playlist("lofi", found).id == "PL2"
    assert youtube.best_playlist("xyz", found).id == "PL1" and youtube.best_playlist("xyz", found, 60) is None


@pytest.fixture
def lists(ask, monkeypatch):
    run, opened, o = ask
    now = time.time()
    seen = [history.Visit("MMMMMMMMMMM", "", now, "list", "RDabc"), history.Visit("KKKKKKKKKKK", "روقان", now, "list", "PLmine"),
            history.Visit("WWWWWWWWWWW", "", now, "list", "WL")]
    monkeypatch.setattr(history, "lists_played", lambda music=False: seen)
    monkeypatch.setattr(youtube, "search_playlist", lambda q: youtube.Playlist("PLfound", "بودكاست فنجان", "ثمانية"))
    monkeypatch.setattr(youtube, "playlist_videos", lambda lid: [youtube.Video(c * 11, c) for c in "abc"])
    monkeypatch.setattr(youtube, "playlist_title", lambda lid: "")
    monkeypatch.setattr(mylists, "load", lambda: ([], time.time()))
    monkeypatch.setattr(mylists, "refresh", lambda: [])
    return run, opened, seen, o


@pytest.mark.parametrize("text,url,reply", [
    ("شغل قائمة بودكاست فنجان", "https://www.youtube.com/watch?v=aaaaaaaaaaa&list=PLfound", "تم، شغلت قائمة «بودكاست فنجان» من ثمانية."),
    ("شغل قائمة بودكاست فنجان في يوتيوب ميوزك", "https://music.youtube.com/watch?v=aaaaaaaaaaa&list=PLfound", None),
    ("شغل قائمتي روقان", "https://www.youtube.com/watch?v=aaaaaaaaaaa&list=PLmine", "تم، شغلت قائمة «روقان»."),
    ("كمل اخر قائمة تشغيل", "https://www.youtube.com/watch?v=KKKKKKKKKKK&list=PLmine", "تم، شغلت قائمة «روقان» من آخر مقطع وقفت عنده."),
    ("شغل المشاهدة لاحقا", "https://www.youtube.com/watch?v=WWWWWWWWWWW&list=WL", None),
    ("شغل الميكس", "https://www.youtube.com/watch?v=MMMMMMMMMMM&list=RDabc", "تم، شغلت الميكس من آخر مقطع وقفت عنده."),
    ("شغل المقاطع اللي اعجبتني", "https://www.youtube.com/playlist?list=LL", None),
])
def test_playlists(lists, text, url, reply):
    run, opened, _seen, o = lists
    r = run(text)
    assert opened == [url] and (reply is None or r.reply == reply)
    if "روقان" in r.reply:                  # the user's own list: neither spoken nor told to the AI
        assert "روقان" not in r.speech and "روقان" not in str([h[1] for h in o._history])


def test_shuffled_playlist(lists):
    run, opened, _seen, _o = lists
    run("شغل قائمة بودكاست فنجان عشوائي")
    ids = opened[0].removeprefix("https://www.youtube.com/watch_videos?video_ids=").split(",")
    assert sorted(ids) == ["a" * 11, "b" * 11, "c" * 11]


def test_lists_in_the_history(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "L"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "R"))
    y = "https://www.youtube.com/"
    _chrome_history(tmp_path / "L/Google/Chrome/User Data/Default/History", [
        (y + "watch?v=AAAAAAAAAAA&list=PL1&index=4", "a - YouTube", 50), (y + "watch?v=BBBBBBBBBBB&list=PL1", "b - YouTube", 90),
        (y + "watch?v=CCCCCCCCCCC&list=TLPQabc", "c - YouTube", 10), (y + "playlist?list=PL1", "روقان - YouTube", 99)]).close()
    assert [(v.list_id, v.video_id, v.title) for v in history.lists_played()] == [("PL1", "A" * 11, "روقان")]
    assert [(v.video_id[0], v.list_id) for v in history.last_played("video")] == [("C", ""), ("A", "PL1"), ("B", "PL1")]


@pytest.mark.parametrize("text", ["افتح قائمة ابدا", "شغل قائمة الدراسة وارفع الصوت", "شغل المقطع الثالث من قائمة فنجان"])
def test_not_a_simple_playlist_sentence(text):
    assert understand(text) is None


def test_next_inside_the_page_when_windows_cannot(ask, monkeypatch):
    run, _opened, _o = ask
    pressed, reach = [], [True]
    now = web.NowPlaying(app="OperaSoftware.OperaGXWebBrowser.1", title="x", artist="", status="playing")
    monkeypatch.setattr(web, "can_skip", lambda action: (False, now))
    monkeypatch.setattr(web, "media_command", lambda action: pytest.fail("Windows cannot do it here"))
    monkeypatch.setattr(browser, "press_player_button", lambda action, title: pressed.append((action, title)) or reach[0])
    assert run("المقطع التالي").status == "ok" and pressed == [("next", "x")]
    reach[0] = False
    assert "ما قدرت" in run("المقطع السابق").reply


def test_says_when_youtube_wants_a_pause(ask, monkeypatch):
    run, opened, _o = ask
    monkeypatch.setattr(youtube, "_get", lambda *a: (_ for _ in ()).throw(youtube.Busy()))
    assert "مؤقت" in run("شغل اخر مقطع لفالكنز").reply and not opened


_CARD = "ytLockupMetadataViewModelTitle"
_SAVED_LINKS = [("نسمات الفجر", "https://www.youtube.com/watch?v=LLLLLLLLLLL&list=PLnas&pp=x", _CARD),
                ("عرض قائمة التشغيل بالكامل", "https://www.youtube.com/playlist?list=PLnas", "ytAttributedStringLink"),
                ("روقان المساء", "https://www.youtube.com/playlist?list=PLroq&playnext=1&index=1", _CARD),
                ("x", "https://evil.example/watch?v=LLLLLLLLLLL&list=PLbad", _CARD)]


def test_saved_playlists_from_the_page():
    got = mylists.from_links(_SAVED_LINKS)
    assert [(x.id, x.title) for x in got] == [("PLnas", "نسمات الفجر"), ("PLroq", "روقان المساء")]
    assert got[0].url == "https://www.youtube.com/watch?v=LLLLLLLLLLL&list=PLnas"
    for heard in ("نسمات الفجر", "نسمة تلفجر", "نسمات"):
        assert mylists.find(heard, got, 62).id == "PLnas", heard
    assert mylists.find("طلال مداح", got, 62) is None


@pytest.mark.parametrize("text", ["شغل قائمة التشغيل المحفوظة عندي نسمات الفجر.", "شغل قائمة نسمات الفجر",
                                  "شغل بلايلست نسمات الفجر المحفوظة عندي", "شغل قائمتي نسمات"])
def test_saved_playlist_is_read_once_then_known(lists, monkeypatch, text):
    run, opened, _seen, o = lists
    kept, reads = [], []
    monkeypatch.setattr(mylists, "load", lambda: (kept, time.time() if kept else 0.0))
    monkeypatch.setattr(mylists, "refresh", lambda: reads.append(1) or kept.extend(mylists.from_links(_SAVED_LINKS)) or kept)
    for _ in range(2):
        r = run(text)
        assert opened[-1] == "https://www.youtube.com/watch?v=LLLLLLLLLLL&list=PLnas" and "نسمات الفجر" in r.reply
        assert "نسمات" not in r.speech
    assert reads == [1]


def test_unknown_saved_playlist_never_plays_another(lists, monkeypatch):
    run, opened, _seen, _o = lists
    monkeypatch.setattr(mylists, "load", lambda: (mylists.from_links(_SAVED_LINKS), time.time()))
    r = run("شغل قائمتي طلال مداح")
    assert r.status == "failed" and "ما لقيت" in r.reply and not opened
