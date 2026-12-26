import json
import threading
import time

from astro_ai.core.tools import ToolContext, ToolRegistry
from astro_ai.rgb import engine as eng
from astro_ai.rgb.colors import find_theme, parse_color
from astro_ai.rgb.engine import (LightingEngine, LightState, gradient, hub_channel,
                                 restrict_detectors, ring_colors)
from astro_ai.rgb.slinf import FAN_FX
from astro_ai.rgb.orgb import Controller, Mode, Zone
from astro_ai.rgb.tools import register_rgb_tools


def test_arabic_and_english_colors():
    assert parse_color("الأبيض") == (255, 255, 255)
    assert parse_color("أخضر") == (0, 255, 0)
    assert parse_color("حمرا") == (255, 0, 0)
    assert parse_color("بنفسجي") == parse_color("purple")
    assert parse_color("Light Blue") == parse_color("سماوي")
    assert parse_color("#00ff88") == (0, 255, 136)
    assert parse_color("banana") is None


def test_themes_found_by_arabic_or_english():
    assert find_theme("cozy")[0] == "cozy"
    assert find_theme("كوزي")[0] == "cozy"
    assert find_theme("ذهبي وبنفسجي")[0] == "gold purple"
    assert find_theme("gold-purple")[0] == "gold purple"
    assert find_theme("ثيمي", {"ثيمي": {"ar": "ثيمي", "colors": ["red"]}})[0] == "ثيمي"
    assert find_theme("zzz") is None


def test_two_colours_go_to_inner_and_outer_rings():
    st = LightState([(255, 255, 255), (0, 255, 0)], "static")
    assert ring_colors(st, "inner") == [(255, 255, 255)] and ring_colors(st, "outer") == [(0, 255, 0)]
    st.outer = [(255, 0, 0), (0, 0, 255)]
    assert ring_colors(st, "inner") == [(255, 255, 255), (0, 255, 0)] and ring_colors(st, "outer")[1] == (0, 0, 255)
    assert gradient([(0, 0, 0), (255, 255, 255)], 0.5) == (128, 128, 128)


def test_state_round_trip():
    st = LightState([(255, 0, 0), (0, 0, 255)], "breathing", 40, 10)
    back = LightState.from_json(json.loads(json.dumps(st.to_json())))
    assert back.colors == st.colors and back.effect == "breathing" and back.brightness == 40


def test_detectors_restricted_to_ram(tmp_path):
    p = tmp_path / "OpenRGB.json"
    p.write_text('{"Detectors": {"detectors": {"ENE SMBus DRAM": false, "Gigabyte RGB Fusion 2 USB": false, '
                 '"Lian Li Uni Hub - SL Infinity": true}}, "Server": {}}')
    assert restrict_detectors(p)
    det = json.loads(p.read_text())["Detectors"]["detectors"]
    assert det == {"ENE SMBus DRAM": True, "Gigabyte RGB Fusion 2 USB": False,
                   "Lian Li Uni Hub - SL Infinity": False}   # ASTRO drives the hub itself


def test_an_installed_copy_is_never_limited_to_the_ram(tmp_path):
    """After an update people's fans were gone: the second start limited ASTRO to the RAM."""
    from astro_ai.core.storage import Storage
    from astro_ai.rgb.engine import undo_wrong_limit

    cfg = tmp_path / "OpenRGB.json"
    all_on = '{"Detectors": {"detectors": {"ENE SMBus DRAM": true, "Corsair Commander": true}}, "Server": {}}'
    cfg.write_text(all_on)
    s = Storage(tmp_path / "a.db")
    s.set("rgb.state", {"fans": {}})                 # the lights were changed, then ASTRO started again
    assert not undo_wrong_limit(s, False, cfg) and not s.get("rgb.restricted")
    s.set("rgb.restricted", True)                    # what the old versions left behind
    restrict_detectors(cfg)
    assert not undo_wrong_limit(s, True, cfg) and s.get("rgb.restricted")      # limited on purpose
    assert undo_wrong_limit(s, False, cfg) and s.get("rgb.restricted") is False
    assert json.loads(cfg.read_text()) == {"Detectors": {"detectors": {}}, "Server": {}}
    cfg.write_text(all_on)
    s.set("rgb.restricted", True)
    undo_wrong_limit(s, False, cfg)
    assert cfg.read_text() == all_on                 # the user's own choice is not touched
    s.close()


class FakeHub:
    name = "Lian Li Uni Hub - SL Infinity"

    def __init__(self):
        self.alive = False
        self.writes = []      # (channel, effect, data, speed, direction, brightness)

    def open(self):
        self.alive = True
        return True

    def close(self):
        self.alive = False

    def set_channel(self, ch, fans, effect, data, speed=2, direction=0, brightness=4):
        assert fans == 3
        self.writes.append((ch, effect, data, speed, direction, brightness))

    def last(self, ch):
        return [w for w in self.writes if w[0] == ch][-1]


def _rgb_at(data, led):
    r, b, g = data[led * 3: led * 3 + 3]
    return (r, g, b)


class FakeClient:
    def __init__(self, port=0, name=""):
        self.alive = False
        self.sent = {}
        self.modes_sent = []
        import threading
        self.device_list_changed = threading.Event()

    def connect(self):
        self.alive = True

    def close(self):
        self.alive = False

    def controllers(self):
        out = []
        for i, (t, n, leds) in enumerate([(1, "ENE DRAM", 5), (1, "ENE DRAM", 8), (0, "B550", 3)]):
            c = Controller(i)
            c.type, c.name, c.location = t, n, f"loc{i}"
            c.leds = ["x"] * leds
            c.zones = [Zone("z", 1, leds)]
            m = Mode()
            m.name, m.flags, m.speed_min, m.speed_max = "Breathing", 0x21, 4, 0
            c.modes = [m]
            out.append(c)
        hub = Controller(3)   # OpenRGB may still list the hub: ASTRO must not drive it through OpenRGB
        hub.type, hub.name, hub.vendor = 3, "Lian Li Uni Hub - SL Infinity", "Lian Li"
        hub.zones = [Zone(f"Channel {k + 1}", 1, 48, 0, 96) for k in range(8)]
        hub.leds = ["x"] * 384
        out.append(hub)
        return out

    def update_mode(self, idx, mode_idx, mode):
        self.modes_sent.append((idx, mode.name))

    def set_custom_mode(self, idx):
        pass

    def update_leds(self, idx, cols):
        self.sent[idx] = cols


def _engine(monkeypatch, restricted=True):
    monkeypatch.setattr(eng, "_port_open", lambda port: True)
    monkeypatch.setattr(eng, "stop_old_ram_app", lambda: False)
    saved = {}
    e = LightingEngine(load=lambda: None, save=saved.update, client_factory=FakeClient, hub_factory=FakeHub,
                       restricted=restricted)
    e.start(launch_if_needed=False)
    assert e.wait_ready(3)
    end = time.time() + 3
    while len(e.devices) < 3 and time.time() < end:
        time.sleep(0.05)
    return e, saved


def test_engine_paints_ram_and_fans_not_motherboard(monkeypatch):
    e, saved = _engine(monkeypatch)
    try:
        e.apply(LightState([(0, 255, 0)], "static", 100))
        time.sleep(0.3)
        assert set(e.client.sent) == {0, 1}            # RAM only through OpenRGB (no B550, no hub)
        assert all(c == (0, 255, 0) for cols in e.client.sent.values() for c in cols)
        assert sorted({w[0] for w in e.hub.writes}) == list(range(8))   # all 8 hub channels
        assert _rgb_at(e.hub.last(0)[2], 0) == (0, 255, 0)
        e._save_now()                       # saving is delayed so sliders do not hammer the disk
        assert saved["fans"]["colors"] == ["#00ff00"] and saved["ram"]["colors"] == ["#00ff00"]
        e.set_overlay("listening")          # purple pulse while ASTRO listens
        time.sleep(0.3)
        assert e.hub.last(0)[1] == FAN_FX["breathing"][0]
        assert (0, "Breathing") in e.client.modes_sent
        e.set_overlay(None)
        time.sleep(0.3)
        assert e.hub.last(0)[1] == FAN_FX["static"][0] and e.client.sent[0][0] == (0, 255, 0)
    finally:
        e.stop()


def test_effect_keeps_different_inner_and_outer_colours(monkeypatch):
    e, _ = _engine(monkeypatch)
    try:
        e.apply(LightState([(255, 255, 255), (0, 255, 0)], "meteor", 100, 100))
        time.sleep(0.3)
        inner, outer = e.hub.last(0), e.hub.last(1)
        assert inner[1] == outer[1] == FAN_FX["meteor"][0]
        assert _rgb_at(inner[2], 0) == (153, 153, 153)     # white (LED limiter) on the inner ring
        assert _rgb_at(outer[2], 0) == (0, 255, 0)         # green on the outer ring
        assert inner[3] == 4                               # very fast
        e.apply(LightState([(255, 0, 0), (0, 0, 255)], "breathing", 100))
        time.sleep(0.3)
        assert _rgb_at(e.hub.last(2)[2], 47) == (255, 0, 0) and _rgb_at(e.hub.last(3)[2], 0) == (0, 0, 255)
    finally:
        e.stop()


def test_moving_effects_are_one_command_per_channel(monkeypatch):
    e, _ = _engine(monkeypatch)
    try:
        e.hub.writes.clear()
        e.apply(LightState([(255, 0, 0)], "breathing", 100, 100))
        time.sleep(0.4)
        n = len(e.hub.writes)
        assert n == 8                                       # nothing streamed while it animates
        time.sleep(1.2)
        assert len(e.hub.writes) == 16                      # ...except the one confirmation resend
    finally:
        e.stop()


def test_ram_has_its_own_look(monkeypatch):
    e, saved = _engine(monkeypatch)
    try:
        e.set(fans=LightState([(255, 255, 255)], "static"),
              ram=LightState([(255, 0, 0), (0, 0, 255)], "static", 100))
        time.sleep(0.3)
        stick = e.client.sent[1]
        assert stick[0] == (255, 0, 0) and stick[-1] == (0, 0, 255)   # blends along the stick
        assert _rgb_at(e.hub.last(0)[2], 0) == (153, 153, 153)
        e._save_now()
        assert saved["ram"]["colors"] == ["#ff0000", "#0000ff"]
        e.set(ram=LightState([(255, 0, 0)], "meteor"))               # a fan effect asked of the RAM
        assert e.ram.effect == "chase"
    finally:
        e.stop()


def test_hub_channel_packets():
    st = LightState([(255, 0, 0), (0, 0, 255)], "color_cycle", 50, 0, direction=1)
    code, data, speed, direction, bright = hub_channel(st, 1, 3)
    assert code == 0x23 and speed == 0 and direction == 1 and bright == 2
    assert _rgb_at(data, 0) == (0, 0, 255) and len(data) == 72
    off = hub_channel(LightState(on=False), 0, 3)
    assert set(off[1]) == {0}


def test_tools_white_with_green_and_unknown_colour(monkeypatch):
    e, _ = _engine(monkeypatch)

    class Store(dict):
        def get(self, k, d=None):
            return super().get(k, d)

        def set(self, k, v):
            self[k] = v
    reg = ToolRegistry()
    store = Store()
    register_rgb_tools(reg, e, store)
    import threading
    ctx = ToolContext(None, threading.Event())
    try:
        r = reg.get("rgb_set_lighting").handler({"colors": ["white", "green"]}, ctx)
        assert r.ok and e.state.colors == [(255, 255, 255), (0, 255, 0)]
        r = reg.get("rgb_set_lighting").handler({"colors": ["banana"]}, ctx)
        assert not r.ok
        r = reg.get("rgb_apply_theme").handler({"name": "كوزي"}, ctx)
        assert r.ok and e.state.effect == "breathing"
        r = reg.get("rgb_save_theme").handler({"name": "ليلي"}, ctx)
        assert r.ok and "ليلي" in store["rgb.themes"]
        r = reg.get("rgb_power").handler({"on": False}, ctx)
        assert r.ok and not e.state.on
    finally:
        e.stop()


class _Store(dict):
    def get(self, k, d=None):
        return super().get(k, d)

    def set(self, k, v):
        self[k] = v


def test_tools_ram_only_and_theme_with_ram(monkeypatch):
    import threading
    e, _ = _engine(monkeypatch)
    reg = ToolRegistry()
    store = _Store()
    register_rgb_tools(reg, e, store)
    ctx = ToolContext(None, threading.Event())
    try:
        r = reg.get("rgb_set_lighting").handler({"colors": ["red"], "effect": "flashing", "target": "ram"}, ctx)
        assert r.ok and e.ram.effect == "flashing" and e.fans.effect != "flashing"
        r = reg.get("rgb_set_lighting").handler({"colors": ["white"], "outer_colors": ["green"], "effect": "meteor",
                                                 "target": "fans"}, ctx)
        assert r.ok and e.fans.outer == [(0, 255, 0)] and e.ram.colors == [(255, 0, 0)]
        assert reg.get("rgb_save_theme").handler({"name": "ليلي"}, ctx).ok
        assert store["rgb.themes"]["ليلي"]["ram"]["effect"] == "flashing"
        reg.get("rgb_apply_theme").handler({"name": "كوزي"}, ctx)
        assert e.ram.effect == "breathing"
        assert reg.get("rgb_apply_theme").handler({"name": "ليلي"}, ctx).ok
        assert e.ram.effect == "flashing" and e.fans.effect == "meteor"
    finally:
        e.stop()


def test_every_fan_effect_has_a_ram_twin():
    from astro_ai.rgb.engine import FAN_EFFECTS, RAM_FX, ram_effect, fan_effect
    for eff in FAN_EFFECTS:
        assert ram_effect(eff) in RAM_FX
    for eff in RAM_FX:
        assert fan_effect(eff) in FAN_EFFECTS
    assert fan_effect("flow") == "mixing" and fan_effect("wave") == "rainbow"   # older saves


def test_single_fan_colour(monkeypatch):
    import threading
    e, _ = _engine(monkeypatch)
    reg = ToolRegistry()
    register_rgb_tools(reg, e, _Store())
    ctx = ToolContext(None, threading.Event())
    try:
        e.apply(LightState([(255, 255, 255)], "static"))
        r = reg.get("rgb_set_fans").handler({"fans": [2], "inner": "red"}, ctx)
        assert r.ok and e.fans.effect == "custom"
        time.sleep(0.3)
        data = e.hub.last(0)[2]                   # channel 1 = port 1 inner ring
        assert _rgb_at(data, 16) == (255, 0, 0)  # fan 2 = LEDs 16..31
        assert _rgb_at(data, 0) != (255, 0, 0)
        assert not reg.get("rgb_set_fans").handler({"fans": [13]}, ctx).ok
    finally:
        e.stop()


def test_other_devices_are_painted_unless_switched_off(monkeypatch):
    """A public install: the motherboard (and anything else OpenRGB finds) follows too."""
    e, _ = _engine(monkeypatch, restricted=False)
    try:
        time.sleep(0.2)
        assert not e.client.sent                       # untouched until the user asks for something
        e.apply(LightState([(255, 0, 0)], "static", 100))
        assert e.flush()
        assert set(e.client.sent) == {0, 1, 2} and e.client.sent[2][0] == (255, 0, 0)
        board = next(d for d in e.devices if d.what == "motherboard")
        e.set_enabled(board.key, False)
        e.client.sent.clear()
        e.apply(LightState([(0, 0, 255)], "static", 100))
        assert e.flush() and set(e.client.sent) == {0, 1}   # left to its own program
        assert not e.has("other")
        e.set_enabled(board.key, True)
        e.set(other=LightState([(0, 255, 0)], "static", 50))
        assert e.flush() and e.client.sent[2][0] == (0, 128, 0) and e.ram.colors == [(0, 0, 255)]
    finally:
        e.stop()


def test_empty_argb_header_gets_a_length(monkeypatch):
    e, _ = _engine(monkeypatch, restricted=False)
    try:
        calls = []
        e.client.resize_zone = lambda dev, zone, n: calls.append((dev, zone, n))
        c = Controller(7)
        c.name, c.location = "Board", "x"
        c.zones = [Zone("ARGB", 1, 0, 0, 120), Zone("Logo", 1, 1, 1, 1)]
        assert e._size_empty_headers([c]) and calls == [(7, 0, 60)]
        assert not e._size_empty_headers([c])          # once only: a header the user left at 0 stays
    finally:
        e.stop()


# ------------------------------------------------------- kinds of fans --
def test_ready_themes_fit_every_kind_of_fan():
    from astro_ai.rgb.colors import THEMES
    from astro_ai.rgb.engine import states_from_theme
    for name, th in THEMES.items():
        st = states_from_theme(th)["fans"]
        for kind, dark in (("inner", 1), ("outer", 0)):
            lit = hub_channel(st, 1 - dark, 3, kind)
            off = hub_channel(st, dark, 3, kind)
            assert not any(off[1]) and off[0] == 0x01, name       # the ring these fans do not have
            assert lit[0] != 0x01 or any(lit[1]), name
        # a two-colour theme keeps both colours, from fan to fan
        if th["effect"] == "static" and len(th["colors"]) == 2:
            data = hub_channel(st, 0, 3, "inner")[1]
            assert _rgb_at(data, 0) != _rgb_at(data, 16), name


def test_voice_colours_follow_the_kind_of_fans(monkeypatch):
    from astro_ai.core.tools import ToolContext, ToolRegistry
    from astro_ai.rgb.tools import register_rgb_tools
    e, _ = _engine(monkeypatch)
    try:
        reg = ToolRegistry()
        register_rgb_tools(reg, e, _Store())
        ctx = ToolContext(None, threading.Event())
        light, single = reg.get("rgb_set_lighting").handler, reg.get("rgb_set_fans").handler
        e.set_fan_type("inner")
        assert light({"colors": ["red"], "target": "fans"}, ctx).ok
        assert _rgb_at(e.hub.last(0)[2], 0) == (255, 0, 0) and not any(e.hub.last(1)[2])
        assert not light({"outer_colors": ["blue"], "target": "fans"}, ctx).ok      # no such ring: say so
        assert not single({"outer": "blue"}, ctx).ok
        e.set_fan_type("outer")
        assert light({"colors": ["green"], "target": "fans"}, ctx).ok
        assert _rgb_at(e.hub.last(1)[2], 0) == (0, 255, 0) and not any(e.hub.last(0)[2])
        assert single({"fans": [2], "color": "red"}, ctx).ok
        assert _rgb_at(e.hub.last(1)[2], 16) == (255, 0, 0)
    finally:
        e.stop()


class _Store(dict):
    def set(self, k, v):
        self[k] = v


class _NoHub(FakeHub):
    def open(self):
        return False


def test_fans_of_other_makers(monkeypatch):
    monkeypatch.setattr(eng, "_port_open", lambda port: False)
    e = LightingEngine(client_factory=FakeClient, hub_factory=_NoHub, fan_type="outer")
    cooler = eng.Device(1, "Corsair Commander Core", "other", 4, "c", [4], [], "cooler", ["Channel 1"])
    board = eng.Device(2, "Motherboard", "other", 4, "b", [4], [], "motherboard", ["Header"])
    e._orgb_devices = [cooler, board]
    e._rebuild()
    assert cooler.kind == "fans" and board.kind == "other" and not e.has_hub
    e.set(fans=LightState([(255, 0, 0)], "flashing"))
    assert e.fans.effect == "flashing"                       # not a Lian Li effect, but theirs
    e.set(fans=LightState([(255, 0, 0)], "static", outer=[(0, 0, 255)]))
    assert e._plan(cooler)[1][0] == (255, 0, 0) and e._plan(cooler)[1][-1] == (0, 0, 255)
    e.set_fan_device(board.key, True)
    e.set_fan_device(cooler.key, False)
    assert board.kind == "fans" and cooler.kind == "other"
    e.set_fan_type("none")
    assert not e.has("fans")


def test_named_ring_zones(monkeypatch):
    e = LightingEngine(client_factory=FakeClient, hub_factory=_NoHub, fan_type="dual")
    d = eng.Device(1, "Fan hub", "other", 4, "c", [2, 2], [], "cooler", ["Fan 1 Inner", "Fan 1 Outer"])
    e._orgb_devices = [d]
    e._rebuild()
    e.set(fans=LightState([(255, 0, 0)], "static", outer=[(0, 0, 255)]))
    assert e._plan(d)[1] == [(255, 0, 0)] * 2 + [(0, 0, 255)] * 2
