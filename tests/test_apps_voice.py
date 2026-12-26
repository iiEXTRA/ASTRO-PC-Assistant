import threading

import numpy as np
import pytest

from astro_ai.apps.index import AppEntry, AppIndex, merge, scan_shortcuts
from astro_ai.apps.tools import register_app_tools
from astro_ai.core.tools import ToolContext, ToolRegistry, ToolResult
from astro_ai.voice.audio_input import Endpointer, EndpointConfig
from astro_ai.voice.hotkey import HotkeyError, parse_combo
from astro_ai.voice.tts import is_arabic

ENTRIES = [
    AppEntry("Discord", "lnk", "d.lnk", exe=r"C:\d\Discord.exe"),
    AppEntry("Discord PTB", "lnk", "p.lnk"),
    AppEntry("Google Chrome", "lnk", "c.lnk"),
    AppEntry("Grand Theft Auto V", "steam", "271590"),
    AppEntry("Adobe Photoshop 2025", "lnk", "ps.lnk"),
    AppEntry("Steam", "lnk", "s.lnk"),
]


def index():
    i = AppIndex(aliases={"الديسكورد": "Discord"})
    i.set_entries(ENTRIES)
    return i


@pytest.mark.parametrize("query,expected", [
    ("Discord", "Discord"),
    ("discord", "Discord"),
    ("Google Chrome", "Google Chrome"),
    ("Grand Theft Auto V", "Grand Theft Auto V"),
    ("Photoshop", "Adobe Photoshop 2025"),
    ("الديسكورد", "Discord"),           # user alias
])
def test_resolve(query, expected):
    entry, _ = index().resolve(query)
    assert entry is not None and entry.name == expected


def test_unknown_app_returns_nothing_confident():
    entry, cands = index().resolve("Microsoft Flight Simulator")
    assert entry is None


def test_merge_prefers_game_launchers_over_shortcuts():
    merged = merge([[AppEntry("Steam Game", "lnk", "x.lnk")], [AppEntry("Steam Game", "steam", "1")]])
    assert len(merged) == 1 and merged[0].kind == "steam"


def test_launch_tool_uses_launcher_and_reports_ambiguity():
    launched = []
    reg = ToolRegistry()
    register_app_tools(reg, index(), launcher=lambda e, c: launched.append(e.name) or ToolResult(True, "ok", True))
    ctx = ToolContext(None, threading.Event())
    assert reg.get("launch_app").handler({"name": "Discord"}, ctx).ok
    assert launched == ["Discord"]
    r = reg.get("launch_app").handler({"name": "Flight Simulator 2024"}, ctx)
    assert not r.ok


def test_real_start_menu_scan_finds_something():
    """Smoke test on this PC: the Start Menu always has shortcuts."""
    assert len(scan_shortcuts()) > 0


# ------------------------------------------------------------- endpointer --
def run(levels, **kw):
    ep = Endpointer(EndpointConfig(**kw))
    for i, rms in enumerate(levels):
        state = ep.feed(rms)
        if state != "continue":
            return state, i
    return "continue", len(levels)


def test_endpointer_ends_after_silence():
    levels = [0.002] * 10 + [0.08] * 30 + [0.002] * 40
    state, i = run(levels, silence_ms=900)
    assert state == "end" and 40 + 29 <= i <= 40 + 31


def test_endpointer_no_speech_timeout():
    state, _ = run([0.002] * 400, no_speech_timeout_s=2)
    assert state == "no_speech"


def test_endpointer_max_length():
    state, _ = run([0.002] * 10 + [0.1] * 1000, max_record_s=3)
    assert state == "max_length"


def test_endpointer_ignores_short_click():
    levels = [0.002] * 10 + [0.2] + [0.002] * 300
    state, _ = run(levels, no_speech_timeout_s=3)
    assert state == "no_speech"


# ----------------------------------------------------------------- hotkey --
def test_parse_combo():
    assert parse_combo("Ctrl+Space") == (0x2, 0x20)
    assert parse_combo("Ctrl+Shift+Backspace") == (0x2 | 0x4, 0x08)
    assert parse_combo("ctrl + alt + a") == (0x2 | 0x1, ord("A"))
    assert parse_combo("F9") == (0, 0x78)
    for bad in ("Space", "Ctrl+", "Hyper+Space", ""):
        with pytest.raises(HotkeyError):
            parse_combo(bad)


def test_arabic_detection_for_voice_choice():
    assert is_arabic("تم، فتحت ديسكورد")
    assert not is_arabic("Done, Discord is open")


def test_is_running_matches_squirrel_stub_and_rejects_others():
    import os

    from astro_ai.apps.index import AppEntry
    from astro_ai.apps.launcher import is_running

    entry = AppEntry(name="Discord", kind="lnk", target="x.lnk",
                     exe=r"C:\Users\u\AppData\Local\Discord\Discord.exe", install_dir=None, extra={})
    real = os.path.normcase(r"C:\Users\u\AppData\Local\Discord\app-1.0.9271\Discord.exe")
    other = os.path.normcase(r"C:\Users\u\AppData\Local\Discord\app-1.0.9271\Update.exe")
    assert is_running(entry, {1: real})
    assert not is_running(entry, {1: other})
    assert not is_running(entry, {1: os.path.normcase(r"C:\Games\Discord.exe")})


# ------------------------------------------------------------------ games --
def _epic_pc(tmp_path, monkeypatch, new: list[dict] = (), old: dict | None = None):
    """A PC with Epic games, listed by the new launcher and / or the old one."""
    import json

    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "pd"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "lad"))
    game = tmp_path / "games" / "rl"
    game.mkdir(parents=True, exist_ok=True)
    (game / "Launcher.exe").write_bytes(b"")
    e2 = tmp_path / "lad" / "com.epicgames.eglv2"
    (e2 / "cache" / "prod").mkdir(parents=True, exist_ok=True)
    (e2 / "cache" / "prod" / "catalog-cache.json").write_text(
        json.dumps({"items": {"i1": {"item": {"title": "Rocket League®"}}}}), encoding="utf-8")
    rows = [{"version": 1, "entries": len(new)}] + [
        {"namespace": "n", "itemId": "i1", "artifactId": "Sugar", "dir": str(game), "complete": True,
         "launchExecutable": "Launcher.exe", **n} for n in new]
    (e2 / "installations.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    for sub, name in (old or {}).items():
        d = tmp_path / "pd" / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests" / sub
        d.mkdir(parents=True, exist_ok=True)
        (d / "a.item").write_text(json.dumps({
            "DisplayName": name, "AppName": "Sugar", "CatalogNamespace": "n", "CatalogItemId": "i1",
            "InstallLocation": str(game), "LaunchExecutable": "Launcher.exe"}), encoding="utf-8")


def test_epic_games_are_found_in_the_new_and_the_old_launcher(tmp_path, monkeypatch):
    from astro_ai.apps.index import scan_epic, update_state

    _epic_pc(tmp_path, monkeypatch, new=[{}], old={"": "Rocket League®"})
    (e,) = scan_epic()                               # once, although both list it
    assert e.name == "Rocket League®" and e.target.startswith("com.epicgames.launcher://apps/n%3Ai1%3ASugar?")
    assert update_state(e) is None
    _epic_pc(tmp_path, monkeypatch, new=[{"complete": False, "pendingVersion": "2"}])
    assert update_state(e) == -1
    _epic_pc(tmp_path, monkeypatch, new=[{"itemId": "unknown"}])
    assert scan_epic()[0].name == "rl"               # no title known yet: the folder's name
    _epic_pc(tmp_path, monkeypatch, new=[{"launchExecutable": "gone.exe"}])
    assert scan_epic() == []                         # listed, but its files are gone


def test_a_game_the_old_epic_launcher_is_updating_does_not_vanish(tmp_path, monkeypatch):
    from astro_ai.apps.index import scan_epic, update_state

    _epic_pc(tmp_path, monkeypatch, old={"Pending": "Rocket League®"})
    (e,) = scan_epic()
    assert update_state(e) == -1


def test_steam_update_state(tmp_path):
    from astro_ai.apps.index import update_state

    acf = tmp_path / "appmanifest_1.acf"
    e = AppEntry("G", "steam", "1", extra={"manifest": str(acf)})
    for flags, down, want in ((4, 200, None), (1542, 50, 25), (6, 0, 0)):
        acf.write_text(f'"StateFlags" "{flags}"\n"BytesToDownload" "200"\n"BytesDownloaded" "{down}"')
        assert update_state(e) == want


def test_a_game_that_needs_an_update_is_answered_at_once(monkeypatch):
    import time

    from astro_ai.apps import launcher

    started = []
    monkeypatch.setattr(launcher, "_start", lambda e: started.append(e.name))
    monkeypatch.setattr(launcher, "_process_paths", dict)
    monkeypatch.setitem(launcher.LAUNCH_TIMEOUT_S, "steam", 0.3)
    e = AppEntry("Some Game™", "steam", "1", install_dir=r"C:\\g")
    ctx = ToolContext(None, threading.Event())
    monkeypatch.setattr(launcher, "update_state", lambda e: 47)
    t = time.monotonic()
    r = launcher.launch(e, ctx)
    assert started == ["Some Game™"] and time.monotonic() - t < 0.2      # asked for, so the store updates it
    assert "Ask me again" in r.said["en"]
    monkeypatch.setattr(launcher, "epic_starts_after_update", lambda: True)
    assert "opens by itself" in launcher._updating(AppEntry("E", "epic", "x"), -1).said["en"]
    assert r.verified is None and "47%" in r.said["ar"] and "Some Game " in r.said["en"]
    monkeypatch.setattr(launcher, "update_state", lambda e: None)
    r = launcher.launch(e, ctx)
    assert r.verified is None and "has not opened yet" in r.said["en"]


def test_a_game_installed_while_astro_runs_is_found(monkeypatch):
    from astro_ai.apps import index as mod

    idx = index()
    monkeypatch.setattr(mod, "scan_steam", lambda: [AppEntry("Brand New Game", "steam", "7")])
    monkeypatch.setattr(mod, "scan_epic", list)
    reg = ToolRegistry()
    register_app_tools(reg, idx, launcher=lambda e, c: ToolResult(True, e.name, True))
    assert reg.get("launch_app").handler({"name": "Brand New Game"}, ToolContext(None, threading.Event())).ok


def test_game_names_in_arabic_are_understood_without_the_ai():
    from astro_ai.brain.fastpath import understand

    idx = AppIndex()
    idx.set_entries([AppEntry("Rocket League®", "epic", "x")])
    for text in ("شغل لي لعبة روكتليك.", "شغل روكت ليق", "افتح لعبة روكت ليج"):
        call = understand(text, idx)
        assert call and call.name == "launch_app" and "Rocket League" in call.args["name"], text
