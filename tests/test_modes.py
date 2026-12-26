"""Modes: saving them, understanding their names, and putting windows in place (no real window is touched)."""
import threading

import pytest

from astro_ai.apps.index import AppEntry, AppIndex
from astro_ai.apps.launcher import entry_owns_path
from astro_ai.brain.fastpath import understand
from astro_ai.core.tools import ToolContext
from astro_ai.system import modes
from astro_ai.system.windows import Screen, Win

MAIN = Screen((0, 0, 1920, 1080), (0, 0, 1920, 1040), True)
TALL = Screen((1920, 0, 3000, 1920), (1920, 0, 3000, 1880))
APPS = [AppEntry(n, "lnk", rf"c:\menu\{n}.lnk", exe=rf"c:\apps\{n}\{n}.exe".lower()) for n in ("Editor", "Browser", "Chat")]


def item(app, screen=MAIN, number=1):
    return {"app": app, "kind": "lnk", "target": rf"c:\menu\{app}.lnk", "screen": number, "rect": list(screen.rect)}


@pytest.fixture
def index():
    i = AppIndex()
    i.set_entries(APPS)
    return i


# ------------------------------------------------------------------ layout ---
def test_apps_share_a_screen_evenly():
    assert modes.tiles(1, 16, 9) == [[0, 0, 1, 1]]
    assert modes.tiles(2, 16, 9) == [[0, 0, .5, 1], [.5, 0, .5, 1]]
    assert modes.tiles(2, 9, 16) == [[0, 0, 1, .5], [0, .5, 1, .5]]
    for n in range(1, 5):
        for shape in ((16, 9), (9, 16)):
            assert sum(w * h for _x, _y, w, h in modes.tiles(n, *shape)) == pytest.approx(1)
    assert modes.area_of([.5, 0, .5, 1], MAIN.work) == (960, 0, 1920, 1040)


def test_clean_keeps_only_what_makes_sense():
    m = modes.clean({"name": "  مونتاج؟ ", "items": [item("Editor"), item("Editor"), {"app": "x"}, item("Chat", TALL, 2)]})
    assert m["name"] == "مونتاج" and m["id"] and [i["app"] for i in m["items"]] == ["Editor", "Chat"]
    for bad in ({"name": "؟", "items": [item("Chat")]}, {"name": "x", "items": []}):
        with pytest.raises(ValueError):
            modes.clean(bad)


def test_plan_with_a_missing_app_and_an_unplugged_screen():
    far = Screen((-1920, 0, 0, 1080), (-1920, 0, 0, 1080))
    m = {"name": "m", "items": [item("Editor"), item("Chat", far, 4), item("Gone")]}
    jobs, missing, absent = modes.plan(m, APPS, [MAIN, TALL])
    assert missing == ["Gone"] and absent == 1
    assert [(j.entry.name, j.screen, j.area) for j in jobs] == [("Editor", MAIN, (0, 0, 960, 1040)), ("Chat", MAIN, (960, 0, 1920, 1040))]
    jobs, _, absent = modes.plan({"name": "m", "items": [item("Chat", far, 2)]}, APPS, [MAIN, TALL])
    assert jobs[0].screen is TALL and jobs[0].area is None and not absent      # its number is still there


def test_an_updater_shortcut_still_owns_its_program():
    chat = AppEntry("Chat", "lnk", "x", exe=r"c:\users\me\chat\Update.exe")
    assert entry_owns_path(chat, r"c:\users\me\chat\app-1.2\chat.exe")
    assert not entry_owns_path(chat, r"c:\users\me\other\app-1.2\chat.exe")


# ----------------------------------------------------------------- running ---
class Desktop:
    """Windows that appear some time after their app is started."""

    def __init__(self, monkeypatch, open_now=(), opens=None, screens=(MAIN, TALL), refuses=()):
        self.now, self.wins, self.queue, self.started, self.placed = 0.0, [], [], [], {}
        self.opens, self.refuses, self.splash = opens or {}, refuses, set()
        for n in open_now:
            self.show(n)
        monkeypatch.setattr(modes.winmod, "list_windows", lambda: list(self.wins))
        monkeypatch.setattr(modes.winmod, "list_screens", lambda: list(screens))
        monkeypatch.setattr(modes.winmod, "is_main_window", lambda h: h not in self.splash)
        monkeypatch.setattr(modes.winmod, "place", self.place)
        monkeypatch.setattr(modes, "_start", self.start)
        monkeypatch.setattr(modes.time, "monotonic", lambda: self.now)
        monkeypatch.setattr(modes.time, "sleep", self.sleep)

    def show(self, name, splash=False):
        hwnd = 100 + len(self.queue) + len(self.wins) + len(self.placed) * 50
        self.wins.append(Win(hwnd, name, hwnd, name + ".exe", rf"c:\apps\{name}\{name}.exe".lower()))
        if splash:
            self.splash.add(hwnd)

    def start(self, entry):
        self.started.append(entry.name)
        for after, what in self.opens.get(entry.name, [(1, "main")]):
            self.queue.append((self.now + after, entry.name, what))

    def sleep(self, s):
        self.now += s
        for job in [q for q in self.queue if q[0] <= self.now]:
            self.queue.remove(job)
            self.wins = [w for w in self.wins if w.hwnd not in self.splash or w.title != job[1]]
            self.show(job[1], splash=job[2] == "splash")

    def place(self, hwnd, screen, screens, area, raise_=True):
        w = next(w for w in self.wins if w.hwnd == hwnd)
        if w.title in self.refuses:
            raise OSError("access denied")
        self.placed[w.title] = (screen, area, hwnd in self.splash)
        return True


def run(index, *its):
    r = modes.Runner(index).run({"name": "مونتاج", "items": list(its)}, ToolContext(None, threading.Event()))
    for t in threading.enumerate():
        if t.name == "mode":
            t.join(5)
    return r


def test_open_apps_are_moved_and_closed_ones_opened(monkeypatch, index):
    d = Desktop(monkeypatch, open_now=["Browser"])
    r = run(index, item("Editor"), item("Browser", TALL, 2))
    assert d.started == ["Editor"]
    assert d.placed == {"Editor": (MAIN, None, False), "Browser": (TALL, None, False)}
    assert r.ok and r.verified and r.said["ar"] == "تم، وضع مونتاج جاهز."


def test_the_splash_picture_is_not_the_window(monkeypatch, index):
    d = Desktop(monkeypatch, opens={"Editor": [(1, "splash"), (6, "main")]})
    r = run(index, item("Editor"))
    assert d.placed["Editor"][2] is False and r.verified


def test_a_window_that_closes_while_it_is_looked_at(monkeypatch, index):
    d = Desktop(monkeypatch, opens={"Editor": [(1, "splash"), (3, "main")]})

    def is_main(hwnd):
        if hwnd in d.splash:
            raise OSError("invalid window handle")
        return True
    monkeypatch.setattr(modes.winmod, "is_main_window", is_main)
    assert run(index, item("Editor")).verified and d.placed["Editor"][0] is MAIN


def test_a_slow_app_is_put_in_place_after_the_answer(monkeypatch, index):
    d = Desktop(monkeypatch, opens={"Editor": [(40, "main")]})
    r = run(index, item("Editor", TALL, 2), item("Chat"))
    assert r.ok and r.verified is None and "Editor" in r.said["ar"] and "Chat" not in r.said["ar"]
    assert d.placed["Editor"][0] is TALL            # later, without asking again


def test_says_what_did_not_work(monkeypatch, index):
    Desktop(monkeypatch, open_now=["Chat", "Browser"], refuses=["Chat"])
    r = run(index, item("Chat"), item("Browser"), item("Gone"))
    assert r.ok and r.verified is None and "Chat" in r.said["ar"] and "Gone" in r.said["en"]
    r = run(index, item("Gone"))
    assert not r.ok and "تم" not in r.said["ar"]


# ----------------------------------------------------------- understanding ---
NAMES = ["مونتاج", "القيمنق", "Night work"]


@pytest.mark.parametrize("text,name", [
    ("شغل وضع المونتاج", "مونتاج"), ("وضع مونتاج", "مونتاج"), ("حولي لوضع القيمنق", "القيمنق"), ("فعّل وضع قيمنق", "القيمنق"),
    ("مونتاج", "مونتاج"), ("شغل المونتاج", "مونتاج"), ("يا استرو شغل لي وضع المونتاج", "مونتاج"), ("مود القيمنق", "القيمنق"),
    ("شغل وضع المنتاج", "مونتاج"), ("run night work mode", "Night work"), ("Night work", "Night work"),
])
def test_modes_by_voice(index, text, name):
    call = understand(text, index, {}, NAMES)
    assert call and (call.name, call.args) == ("run_mode", {"name": name})


@pytest.mark.parametrize("text", ["فعل الوضع الداكن", "وضع الطيران", "لا تشغل وضع المونتاج", "شغل وضع المونتاج وافتح كروم",
                                  "مود كوزي", "افتح Chat", "وش وضع المونتاج؟", "شغل اغنية مونتاج"])
def test_other_sentences_are_not_modes(index, text):
    call = understand(text, index, {}, [*NAMES, "Chat"])
    assert call is None or call.name != "run_mode"
