"""The window, the overlay and the shortcut picker, on an invisible screen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

import pytest
import PySide6.QtQuick  # noqa: F401 - windows arrive as QQuickWindow
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QKeyEvent
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from astro_ai import app as astro
from astro_ai.apps.index import AppIndex
from astro_ai.brain.orchestrator import Orchestrator
from astro_ai.core.executor import Executor
from astro_ai.core.permissions import PermissionManager
from astro_ai.core.secrets import SecretStore
from astro_ai.core.storage import Storage
from astro_ai.core.tools import ToolRegistry
from astro_ai.rgb.engine import LightingEngine
from astro_ai.ui import bridge
from astro_ai.voice.hotkey import HotkeyError, combo_name, parse_combo

CTRL, ALT, SHIFT = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.AltModifier, Qt.KeyboardModifier.ShiftModifier


class FakeHotkey:
    taken = ("Ctrl+F8",)

    def __init__(self, on_press, on_release=None):
        self.on_press, self.combo, self.on, self.push_to_talk = on_press, "", False, False

    def start(self, combo):
        parse_combo(combo)
        self.on = False
        if combo in self.taken:
            raise HotkeyError("taken", "taken")
        self.combo, self.on = combo, True

    def stop(self):
        self.on = False


@pytest.fixture
def ui(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(bridge, "GlobalHotkey", FakeHotkey)
    storage = Storage(tmp_path / "ui.db")
    storage.set("rgb.fan_type", "dual")
    perms = PermissionManager()
    b = bridge.Backend(storage, SecretStore(storage), AppIndex(),
                       Orchestrator(lambda: None, Executor(ToolRegistry(), perms, storage)), perms)
    b.lights = LightingEngine(port=6799)
    monkeypatch.setattr(bridge, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(b, "_start_voice", lambda: b._begin("listening"))
    b.apply_hotkey(storage.get("hotkey.combo"), save=False)
    engine, warnings = QQmlApplicationEngine(), []
    engine.warnings.connect(lambda ws: warnings.extend(w.toString() for w in ws))
    ctx = engine.rootContext()
    ctx.setContextProperty("backend", b)
    ctx.setContextProperty("fonts", astro._load_fonts())
    ctx.setContextProperty("assetsUrl", QUrl.fromLocalFile(str(astro.ASSETS) + "/").toString())
    for f in ("Main.qml", "Overlay.qml"):
        engine.load(QUrl.fromLocalFile(str(astro.QML_DIR / f)))
    assert len(engine.rootObjects()) == 2, warnings
    main, overlay = engine.rootObjects()
    yield b, main, overlay, warnings
    b.cancelHotkeyCapture()
    main.hide()
    overlay.hide()
    engine.deleteLater()
    app.processEvents()
    storage.close()


def key(window, vk, mods=Qt.KeyboardModifier.NoModifier, release=True):
    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease)[:2 if release else 1]:
        QApplication.sendEvent(window, QKeyEvent(kind, 0, mods, 0, vk, 0))
    QTest.qWait(5)


def test_shortcut_shows_the_overlay_even_over_astros_own_window(ui):
    b, _main, overlay, warnings = ui
    b.setDashboardActive(True)
    b.hotkey.on_press()
    QTest.qWait(300)
    assert b._state == "listening" and overlay.isVisible()
    b._set(state="idle")
    QTest.qWait(320)
    assert not overlay.isVisible()
    b.talk()                             # the microphone inside the window: the window shows it
    QTest.qWait(30)
    assert not overlay.isVisible()
    assert not warnings


def test_overlay_is_not_left_see_through_when_called_again_while_fading(ui):
    b, _main, overlay, _w = ui
    capsule = overlay.contentItem().childItems()[0]
    b.hotkey.on_press()
    QTest.qWait(260)
    assert capsule.opacity() == 1
    b._set(state="idle")
    QTest.qWait(60)
    b.hotkey.on_press()
    QTest.qWait(450)
    assert overlay.isVisible() and capsule.opacity() == 1


def test_overlay_stays_small(ui, monkeypatch):
    b, _main, overlay, warnings = ui
    monkeypatch.setattr(bridge, "foreground_is_fullscreen", lambda: True)
    b.hotkey.on_press()
    QTest.qWait(30)
    assert overlay.width() <= 150 and overlay.height() <= 48
    b._set(state="thinking", transcript="كلام طويل " * 30)
    QTest.qWait(30)
    assert overlay.width() <= 60         # in a game: only the spinner
    b._set(state="done", reply="رد طويل " * 40)
    QTest.qWait(30)
    assert overlay.width() <= 350 and overlay.height() <= 48
    assert not warnings


def test_new_shortcut_is_pressed_not_typed(ui):
    b, main, _o, warnings = ui
    toasts = []
    b.toastRequested.connect(toasts.append)
    b.startHotkeyCapture()
    assert not b.hotkey.on               # or the old one would start a command
    key(main, 0x11, CTRL, release=False)
    assert b.captureText == "Ctrl + …"
    key(main, ord("K"), CTRL | ALT, release=False)
    assert b.storage.get("hotkey.combo") == "Ctrl+Shift+Backspace"      # only when let go
    key(main, ord("K"), CTRL | ALT)
    assert not b.capturing and b.hotkey.on
    assert b.hotkey.combo == b.storage.get("hotkey.combo") == b.hotkeyText == "Ctrl+Alt+K"

    b.startHotkeyCapture()
    key(main, ord("K"))                  # a plain letter: explains and keeps waiting
    assert b.capturing and "Ctrl" in b.captureText
    key(main, 0x1B)                      # Esc: as it was
    assert not b.capturing and b.hotkey.on and b.hotkey.combo == "Ctrl+Alt+K"

    b.startHotkeyCapture()
    key(main, 0x77, CTRL)                # used by another program: says so, the old one goes on
    assert b.hotkey.combo == b.storage.get("hotkey.combo") == "Ctrl+Alt+K" and b.hotkey.on
    assert not b.hotkeyError and len(toasts) == 2
    assert not warnings


def test_shortcut_names():
    for combo in ("Ctrl+Space", "Ctrl+Shift+Backspace", "Alt+`", "F9", "Pause", "Ctrl+PageDown", "Ctrl+Alt+Num5", "Win+Left",
                  "Ctrl+NumPlus", "Shift+F2"):
        assert combo_name(*parse_combo(combo)) == combo
    for combo in ("Ctrl+C", "Alt+F4", "Shift+A"):
        with pytest.raises(HotkeyError):
            combo_name(*parse_combo(combo))


@pytest.mark.parametrize("lang", ["ar", "en"])
def test_every_page_opens_without_warnings(ui, lang):
    b, main, _o, warnings = ui
    b.setLanguage(lang)
    main.show()
    for page in range(7):
        main.setProperty("page", page)
        QTest.qWait(60)
    assert not warnings


def test_founder_page_names_the_owner_and_links_to_them(ui):
    _b, main, _o, warnings = ui
    main.show()
    main.setProperty("page", 6)
    QTest.qWait(80)
    links = {n: main.findChild(QObject, n).property("url") for n in ("tiktok", "instagram")}
    assert links == {"tiktok": "https://www.tiktok.com/@u.exz", "instagram": "https://www.instagram.com/u_exz"}
    assert not warnings


SCREENS = [{"number": 1, "rect": [0, 0, 1920, 1080], "primary": True}, {"number": 2, "rect": [1920, 0, 3000, 1920], "primary": False},
           {"number": 3, "rect": [0, 1080, 1920, 2160], "primary": False}]
APPS = [{"app": n, "kind": "lnk", "target": n, "running": i == 0} for i, n in enumerate(("Browser", "Editor", "Chat"))]


def modes_page(b, main, monkeypatch, lang="ar"):
    monkeypatch.setattr(b, "refreshModes", lambda: None)
    b.setLanguage(lang)
    b._show_modes(SCREENS, APPS)
    main.show()
    main.setProperty("page", 3)
    QTest.qWait(250)
    return main.findChild(QObject, "modeMap").parentItem().parentItem().parentItem().parentItem()


def drag(main, start, end):
    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    QTest.mousePress(main, left, none, start)
    for k in range(1, 6):
        QTest.mouseMove(main, start + (end - start) * k / 5)
        QTest.qWait(10)
    QTest.mouseRelease(main, left, none, end)
    QTest.qWait(60)


def row_of(main, i):
    """The middle of an app in the list: 0 = 'Browser' under 'running', then the title 'not running'."""
    y = 38 + 24 if i == 0 else 38 + 48 + 38 + 48 * (i - 1) + 24
    return main.findChild(QObject, "modeApps").mapToScene(QPointF(120, y)).toPoint()


def on_screen(main, page, n, dx=0.5, dy=0.5):
    r = page.screenRect(n).toVariant() if hasattr(page.screenRect(n), "toVariant") else page.screenRect(n)
    p = main.findChild(QObject, "modeMap").mapToScene(QPointF(r.x() + r.width() * dx, r.y() + r.height() * dy))
    return p.toPoint()


def items(page):
    d = page.property("draft")
    d = d.toVariant() if hasattr(d, "toVariant") else d
    return [(i["app"], int(i["screen"])) for i in d["items"]]


@pytest.mark.parametrize("lang", ["ar", "en"])
def test_a_mode_is_made_by_dragging_apps_to_screens(ui, monkeypatch, lang):
    b, main, _o, warnings = ui
    page = modes_page(b, main, monkeypatch, lang)
    drag(main, row_of(main, 1), on_screen(main, page, 0))
    drag(main, row_of(main, 0), on_screen(main, page, 1))
    drag(main, row_of(main, 2), on_screen(main, page, 2))
    assert items(page) == [("Editor", 1), ("Browser", 2), ("Chat", 3)]
    drag(main, on_screen(main, page, 2), on_screen(main, page, 0, 0.1))        # from one screen to the left of another
    assert items(page) == [("Browser", 2), ("Chat", 1), ("Editor", 1)]
    drag(main, on_screen(main, page, 1), row_of(main, 2))                      # off the screens: out of the mode
    assert items(page) == [("Chat", 1), ("Editor", 1)]
    page.save()
    assert b.modes == []                 # no name yet
    page.put({"name": "Work"})
    page.save()
    assert [(m["name"], [i["app"] for i in m["items"]]) for m in b.modes] == [("Work", ["Chat", "Editor"])]
    assert not page.property("dirty")
    page.removeMode()
    assert b.modes == [] and items(page) == []
    assert not warnings


def test_unsaved_changes_wait_when_another_mode_is_opened(ui, monkeypatch):
    b, main, _o, warnings = ui
    it = {"app": "Chat", "kind": "lnk", "target": "Chat", "screen": 4, "rect": [-1920, 0, 0, 1080]}      # an unplugged screen
    one, two = (b.saveMode({"name": n, "items": [it]}) for n in ("one", "two"))
    assert one and two and not b.saveMode({"name": "One", "items": [it]})
    page = modes_page(b, main, monkeypatch)
    page.open(b.modes[0])
    drag(main, row_of(main, 1), on_screen(main, page, 0))
    page.open(b.modes[1])
    assert items(page) == [("Chat", 4)]
    page.open(b.modes[0])
    assert items(page) == [("Chat", 4), ("Editor", 1)] and page.property("dirty")
    assert not warnings
