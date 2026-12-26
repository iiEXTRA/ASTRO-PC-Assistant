"""Phase 2 logic that needs no real hardware: URL safety, matching, layout, power plans,
permission levels and tool schemas."""
import threading

import pytest

from astro_ai.core.permissions import PermissionManager
from astro_ai.core.tools import Permission, ToolRegistry, validate_args
from astro_ai.system import audio, settings, web
from astro_ai.system import windows as winmod
from astro_ai.system.tools import register_system_tools


# ------------------------------------------------------------------ web ----
@pytest.mark.parametrize("raw,expected", [
    ("youtube.com", "https://youtube.com"),
    ("https://github.com/x?y=1", "https://github.com/x?y=1"),
    ("http://example.org", "http://example.org"),
])
def test_normalize_url_accepts_web_addresses(raw, expected):
    assert web.normalize_url(raw) == expected


@pytest.mark.parametrize("raw", ["file:///C:/Windows/System32/cmd.exe", "javascript:alert(1)",
                                 "C:\\Windows\\notepad.exe", "cmd /c del", "localhost", "",
                                 "ms-settings:display", "https://exa mple.com"])
def test_normalize_url_rejects_everything_else(raw):
    assert web.normalize_url(raw) is None


def test_search_url_encodes_arabic():
    url = web.search_url("أغاني طلال مداح", "youtube")
    assert url.startswith("https://www.youtube.com/results?search_query=")
    assert " " not in url and "أ" not in url


# ---------------------------------------------------------------- audio ----
def test_clamp_level():
    assert audio.clamp_level(50, None, 10) == 60
    assert audio.clamp_level(95, None, 25) == 100
    assert audio.clamp_level(5, None, -20) == 0
    assert audio.clamp_level(50, 30, None) == 30


def test_match_app_by_spoken_name():
    names = ["Discord.exe", "opera.exe", "steam.exe", "ExtraMixer.exe"]
    assert audio.match_app("discord", names) == ["Discord.exe"]
    assert audio.match_app("Steam", names) == ["steam.exe"]
    assert audio.match_app("spotify", names) == []


def test_match_device():
    devs = [{"name": "Headset Earphone (HyperX Virtual Surround Sound)", "id": "1"},
            {"name": "15M (NVIDIA High Definition Audio)", "id": "2"}]
    assert [d["id"] for d in audio.match_device("HyperX", devs)] == ["1"]
    assert [d["id"] for d in audio.match_device("nvidia", devs)] == ["2"]
    assert audio.match_device("bluetooth speaker", devs) == []


# -------------------------------------------------------------- windows ----
def test_snap_rect_halves():
    assert winmod.snap_rect((0, 0, 1920, 1040), "left") == (0, 0, 960, 1040)
    assert winmod.snap_rect((0, 0, 1921, 1040), "right") == (960, 0, 961, 1040)
    assert winmod.snap_rect((1920, 0, 3840, 1080), "left") == (1920, 0, 960, 1080)


def _s(l, t, w, h, primary=False):
    return winmod.Screen((l, t, l + w, t + h), (l, t, l + w, t + h - 48), primary)


def test_screens_are_counted_from_the_main_one_and_found_by_side():
    panel, below, right, main = (_s(-1920, 1526, 1920, 480), _s(0, 1080, 1920, 1080), _s(1920, 0, 1080, 1920),
                                 _s(0, 0, 1920, 1080, True))
    screens = winmod.order_screens([panel, below, right, main])
    assert screens == [main, right, below, panel]
    pick = lambda w: winmod.pick_screen(w, screens)  # noqa: E731
    assert pick("main") is pick("1") is main
    assert pick("2") is pick("right") is right
    assert pick("below") is below and pick("left") is panel
    assert pick("above") is main             # the others are all lower
    assert pick("5") is None and pick("nonsense") is None


def test_the_main_screen_can_be_the_one_on_a_side():
    main, left = _s(0, 0, 1920, 1080, True), _s(-1920, 0, 1920, 1080)
    screens = winmod.order_screens([left, main])
    assert winmod.pick_screen("right", screens) is main
    assert winmod.pick_screen("left", screens) is left
    assert winmod.pick_screen("above", screens) is None


def test_fit_rect_keeps_size_and_place_and_never_overflows():
    a, b = (0, 0, 1920, 1032), (1920, 0, 3000, 1872)
    assert winmod.fit_rect((0, 0, 800, 600), a, b) == (1920, 0, 800, 600)
    assert winmod.fit_rect((1120, 432, 1920, 1032), a, b) == (2200, 1272, 800, 600)
    assert winmod.fit_rect((0, 0, 1920, 1032), a, b) == (1920, 0, 1080, 1032)


def _w(pid, proc, title, exe=""):
    return winmod.Win(hwnd=pid, title=title, pid=pid, process=proc, exe=exe)


def test_match_windows_prefers_app_index_then_process_then_title():
    wins = [_w(1, "Code.exe", "main.py - Visual Studio Code", r"c:\apps\vscode\code.exe"),
            _w(2, "opera.exe", "YouTube - Opera"), _w(3, "steamwebhelper.exe", "Steam")]
    owns = lambda p: p == r"c:\apps\vscode\code.exe"  # noqa: E731
    assert [w.pid for w in winmod.match_windows("Visual Studio Code", wins, owns)] == [1]
    assert [w.pid for w in winmod.match_windows("opera", wins)] == [2]
    assert [w.pid for w in winmod.match_windows("steam", wins)] == [3]
    assert winmod.match_windows("photoshop", wins) == []


# ---------------------------------------------------------------- power ----
POWERCFG = """
Existing Power Schemes (* Active)
-----------------------------------
Power Scheme GUID: 381b4222-f694-41f0-9685-ff5bb260df2e  (Balanced) *
Power Scheme GUID: 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c  (High performance)
Power Scheme GUID: 11111111-2222-3333-4444-555555555555  (Ultimate Performance)
"""


def test_parse_and_pick_power_plans():
    plans = settings.parse_power_plans(POWERCFG)
    assert [p.name for p in plans] == ["Balanced", "High performance", "Ultimate Performance"]
    assert plans[0].active and not plans[1].active
    assert settings.pick_plan("high_performance", plans).name == "High performance"
    assert settings.pick_plan("ultimate_performance", plans).guid.startswith("1111")  # matched by name
    assert settings.pick_plan("power_saver", plans) is None


# ----------------------------------------------------------- tools/perm ----
@pytest.fixture
def registry():
    r = ToolRegistry()
    register_system_tools(r)
    return r


def test_all_tool_schemas_are_declared(registry):
    names = {d["name"] for d in registry.declarations()}
    assert {"set_volume", "set_app_volume", "set_output_device", "window_action", "move_window", "close_app",
            "force_close_app", "play_youtube", "media_control", "set_brightness", "set_wireless",
            "power_action"} <= names


def test_permission_levels(registry):
    assert registry.get("close_app").level({"app": "Steam"}) == Permission.SAFE
    assert registry.get("force_close_app").level({"app": "Steam"}) == Permission.CONFIRM
    wifi = registry.get("set_wireless")
    assert wifi.level({"radio": "wifi", "on": False}) == Permission.CONFIRM
    assert wifi.level({"radio": "wifi", "on": True}) == Permission.SAFE
    assert wifi.level({"radio": "bluetooth", "on": False}) == Permission.SAFE
    assert registry.get("power_action").level({"action": "restart"}) == Permission.CONFIRM


def test_confirm_prompt_is_bilingual_and_waits(registry):
    asked = []
    pm = PermissionManager(lambda prompt, level: (asked.append((prompt, level)), pm.answer(False)),
                           timeout_s=2)
    ok, why = pm.authorize(registry.get("set_wireless"), {"radio": "wifi", "on": False}, threading.Event())
    assert not ok and why == "declined by user"
    prompt, level = asked[0]
    assert level == Permission.CONFIRM and "الواي فاي" in prompt["ar"] and "Wi-Fi" in prompt["en"]


def test_volume_schema_rejects_out_of_range(registry):
    schema = registry.get("set_volume").parameters
    assert validate_args(schema, {"level": 40.0}) == {"level": 40}
    with pytest.raises(ValueError):
        validate_args(schema, {"level": 140})
    with pytest.raises(ValueError):
        validate_args(registry.get("power_action").parameters, {"action": "format_disk"})


def test_discord_tool_declared_and_safe(registry):
    t = registry.get("discord_voice")
    assert t.level({"action": "unmute"}) == Permission.SAFE
    assert "discord_voice" in registry.get("set_mic_mute").description


def test_discord_room_tools_permissions(registry):
    for name in ("discord_join_voice", "discord_leave_voice", "discord_voice_members",
                 "discord_member_volume", "discord_stop_share"):
        assert registry.get(name).level({}) == Permission.SAFE, name
    with pytest.raises(Exception):
        validate_args(registry.get("discord_member_volume").parameters, {"member": "x", "level": 500})


def test_discord_voice_buttons_parsing():
    from astro_ai.system import discord as dc
    names = ["〣╾⊹⊱ عـــــام ⊰⊹╼〣 (category)",
             "🔊┃➋ المحــادثة العــامة (voice channel), Private Channel (locked)",
             "🔊┃➋ المحــادثة العــامة (voice channel), Private Channel (locked)",
             "الديوانية (voice channel), 2 users",
             "بث (voice channel), Private Channel (locked)"]
    hits = dc.parse_voice_buttons(names, "المحادثة العامة")
    assert hits[0].name == "🔊┃➋ المحــادثة العــامة" and hits[0].index == 1
    assert len(hits) == 3                       # duplicates and categories skipped
    assert dc.parse_voice_buttons(names, "الديوانية")[0].index == 3
    assert dc.parse_voice_buttons(names, "zzzz")[0].score < 70
    assert dc._plain("المحــادثةُ") == dc._plain("المحادثة")


def test_discord_member_name_strips_status():
    from astro_ai.system import discord as dc
    assert dc.member_name("Nova✨, Server Deafened") == "Nova✨"
    assert dc.member_name("Ali, Muted, Streaming") == "Ali"
    assert dc.member_name("someone") == "someone"
    assert dc.member_name("Nova✨, Muted by you") == "Nova✨"


def test_discord_arabic_spoken_member_names():
    from astro_ai.system import discord as dc
    assert dc.name_score("نوفا", "Nova✨") >= 70
    assert dc.name_score("نوفا", "Nova✨") > dc.name_score("نوفا", "someone")
    assert dc.name_score("محمد", "Mohammed") >= 70
    assert dc.name_score("فهد", "someone") < 70


def test_discord_volume_keys():
    from astro_ai.system import discord as dc
    assert dc.volume_keys(0) == ["home"]
    assert dc.volume_keys(100) == ["home"] + ["pageup"] * 5
    assert dc.volume_keys(45) == ["home"] + ["pageup"] * 2 + ["right"] * 5
    assert dc.volume_keys(500) == ["home"] + ["pageup"] * 10


def test_discord_share_needs_no_confirm(registry):
    assert registry.get("discord_share_screen").level({"target": "screen"}) == Permission.SAFE


def test_discord_pick_source():
    from astro_ai.system import discord as dc
    screens = ["Screen 1", "Screen 2"]
    assert dc.pick_source(screens, "screen 2") == 1
    assert dc.pick_source(screens, "screen") == 0
    apps = ["VALORANT", "Discord", "Opera GX - YouTube"]
    assert dc.pick_source(apps, "valorant") == 0
    assert dc.pick_source(apps, "opera") == 2
    assert dc.pick_source(apps, "photoshop") is None


def test_every_step_label_has_arabic(registry):
    import re
    samples = {"level": 40, "change": -10, "muted": True, "app": "Discord", "action": "minimize",
               "name": "HyperX", "url": "youtube.com", "query": "x", "dark": True, "mode": "balanced",
               "radio": "wifi", "on": False, "page": "display", "channel": "Lounge",
               "member": "Ali", "target": "Valorant"}
    for tool in registry.all():
        args = {k: v for k, v in samples.items() if k in tool.parameters["properties"]}
        if tool.name == "discord_voice":
            args["action"] = "unmute"
        if tool.name == "media_control":
            args["action"] = "pause"
        if tool.name == "power_action":
            args["action"] = "restart"
        if tool.name == "browser_control":
            args["action"] = "new_tab"
        label = tool.step_label(args)
        assert isinstance(label, dict), tool.name
        assert re.search(r"[؀-ۿ]", label["ar"]), (tool.name, label)
        assert label["en"] and not re.search(r"[؀-ۿ]", label["en"]), tool.name


def test_discord_names_inside_tags():
    from astro_ai.system import discord as dc
    assert dc.name_score("طارق", "! ABC | TARIQ") >= 70
    assert dc.name_score("فيلكس", "! 𝑭𝑬𝑳𝑰𝑿🌙") >= 70
    assert dc.name_score("طارق", "! ABC | Nova") < 70


def test_discord_clicks_again_when_a_click_is_swallowed(monkeypatch):
    from astro_ai.system import discord as dc
    clicks, state = [], {"open": False, "works_from": 2}

    def click(win, ctrl):
        clicks.append(ctrl)
        state["open"] = len(clicks) >= state["works_from"]
        return True
    monkeypatch.setattr(dc, "_click", click)
    assert dc._click_until(None, lambda: "btn", lambda: state["open"], (0.05, 0.05, 0.05)) and len(clicks) == 2
    clicks.clear()
    state.update(open=False, works_from=1)
    assert dc._click_until(None, lambda: "btn", lambda: state["open"], (0.05, 0.05)) and len(clicks) == 1
    clicks.clear()
    state.update(open=False, works_from=9)
    assert dc._click_until(None, lambda: "btn", lambda: state["open"], (0.05, 0.05)) is None and len(clicks) == 2
    monkeypatch.setattr(dc, "_click", lambda win, ctrl: False)
    with pytest.raises(dc.DiscordError, match="not_clickable"):
        dc._click_until(None, lambda: "btn", lambda: False, (0.05,))


def test_discord_names_heard_in_arabic():
    from astro_ai.system import discord as dc
    for said, shown in (("راكان", "RAKAN⁹⁹☕"), ("الراكان", "RAKAN⁹⁹☕"), ("خالد", "khaled_x"), ("علي", "Ali"), ("احمد", "Ahmed"),
                        ("محمد", "Mohammed"), ("سعد", "Saad99"), ("تركي", "Turki"), ("عمر", "Omar"), ("نوفا", "نوفا ⚡")):
        assert dc.name_score(said, shown) >= 78, (said, shown, dc.name_score(said, shown))
    for said, shown in (("احمد", "Mohammed"), ("محمد", "Ahmed"), ("علي", "Waleed"), ("زرافة", "EXTRA")):
        assert dc.name_score(said, shown) < 78, (said, shown, dc.name_score(said, shown))


def test_discord_disconnects_only_the_one_person_meant():
    from astro_ai.system import discord as dc
    assert dc.pick_member("نوفا", ["someone", "! ABC | Nova"]) == 1
    with pytest.raises(dc.DiscordError, match="member_not_found"):
        dc.pick_member("نوفا", ["someone", "other"])
    with pytest.raises(dc.DiscordError, match="member_ambiguous"):
        dc.pick_member("نوفا", ["Nova", "Nova2"])
    assert not any("kick" in v or "ban" in v for v in dc.MENU.values())


def test_discord_disconnect_without_permission_is_said_plainly(registry, monkeypatch):
    from astro_ai.system import discord as dc

    def no(member):
        raise dc.DiscordError("not_allowed:Nova")
    monkeypatch.setattr(dc, "disconnect_member", no)
    r = registry.get("discord_disconnect_member").handler({"member": "نوفا"}, None)
    assert not r.ok and "Nova" in r.said["ar"] and "صلاحية" in r.said["ar"]
