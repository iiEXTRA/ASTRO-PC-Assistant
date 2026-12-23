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
