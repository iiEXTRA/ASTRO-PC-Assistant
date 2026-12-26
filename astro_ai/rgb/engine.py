"""Lighting engine: every device OpenRGB supports, plus the Lian Li SL Infinity fans (directly).

Never touches the mouse, keyboard or window focus, so it is safe while gaming. Only lighting
is sent, never fan or pump speeds. Any device can be switched off in ASTRO (`disabled`), and
"restricted" installs only ever look for the RAM.

Three parts, each with its own look: the Lian Li fans, the RAM, and everything else
(motherboard, graphics card, strips, keyboard, mouse...). Fan effects are the hub's own firmware effects, set
per channel: 4 ports x 2 channels, even channel = inner ring, odd = outer ring, 16 LEDs per
fan, so the inner and outer rings can run an effect in different colours, like L-Connect.

Not everybody has such fans, so the user says which kind theirs are (`fan_type`): light inside and
outside, inside only, outside only, or no lights at all. Every look stays stored as it was asked
for; it is fitted to the fans when it is shown, so themes and voice commands suit any kind. Without
a Lian Li hub, the fan controllers OpenRGB finds play the part of "the fans".
"""
from __future__ import annotations

import ctypes
import logging
import os
import re
import socket
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ..config import ROOT_DIR
from .colors import RGB, hex_of, parse_color
from .orgb import DEVICE_TYPE_DRAM, OpenRGBClient, OpenRGBError
from .slinf import FAN_FX, HubError, SLInfinityHub, effect_colour_block, level, rbg

log = logging.getLogger(__name__)

PORT = 6742
# The setup puts OpenRGB under Program Files: it runs with admin rights, so ordinary programs must
# not be able to replace it. The older self-contained install kept it next to ASTRO.
SAFE_ENGINE = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "ASTRO AI Lighting"
_LOCAL_EXE = ROOT_DIR / "engine" / "OpenRGB" / "OpenRGB Windows 64-bit" / "OpenRGB.exe"
_SAFE_EXE = SAFE_ENGINE / "OpenRGB Windows 64-bit" / "OpenRGB.exe"


def openrgb_exe() -> Path:
    return _SAFE_EXE if _SAFE_EXE.is_file() else _LOCAL_EXE


OPENRGB_CONFIG = Path(os.environ.get("APPDATA", "")) / "OpenRGB" / "OpenRGB.json"
# "Restricted" installs: OpenRGB only looks for the RAM. The Lian Li SL Infinity hub is always
# driven by ASTRO itself (slinf.py): OpenRGB could only give all 8 channels the same look.
KEEP_DETECTORS = {"ENE SMBus DRAM"}
OLD_RAM_APP_PORT = 6790  # the user's RAM RGB Control, replaced by this engine

# ------------------------------------------------------------------ effects --
FAN_EFFECTS = tuple(FAN_FX) + ("off",)
# RAM effect -> the ENE DRAM mode in OpenRGB (None = per-LED colours)
RAM_FX = {"static": None, "breathing": "Breathing", "flashing": "Flashing", "spectrum": "Spectrum Cycle",
          "rainbow": "Rainbow", "chase_fade": "Chase Fade", "chase": "Chase",
          "random_flicker": "Random Flicker", "off": "Off"}
RAM_EFFECTS = tuple(RAM_FX)
LEGACY_FX = {"flow": "mixing", "wave": "rainbow"}
EFFECTS = tuple(dict.fromkeys(FAN_EFFECTS + RAM_EFFECTS + tuple(LEGACY_FX)))
# one effect asked for "everything": the closest one on the other device
FAN_TO_RAM = {"custom": "static", "rainbow_morph": "spectrum", "staggered": "chase", "tide": "chase_fade",
              "runway": "chase", "mixing": "chase_fade", "stack": "chase", "stack_multi": "rainbow",
              "neon": "spectrum", "color_cycle": "chase_fade", "meteor": "chase", "groove": "chase",
              "render": "chase_fade", "tunnel": "chase"}
RAM_TO_FAN = {"flashing": "breathing", "spectrum": "rainbow_morph", "chase_fade": "mixing", "chase": "runway",
              "random_flicker": "neon"}

# everything else (motherboard, GPU, strips, keyboard...): makers name their modes differently
OTHER_FX: dict[str, tuple[str, ...]] = {
    "static": (), "breathing": ("Breathing", "Breath", "Pulse", "Fade"),
    "flashing": ("Flashing", "Flash", "Strobe", "Blinking", "Blink"),
    "spectrum": ("Spectrum Cycle", "Color Cycle", "Spectrum", "Cycle", "Color Shift", "Rainbow"),
    "rainbow": ("Rainbow Wave", "Rainbow", "Wave", "Spectrum Cycle", "Color Cycle"), "off": ("Off",)}
OTHER_EFFECTS = tuple(OTHER_FX)
RAM_TO_OTHER = {"chase_fade": "rainbow", "chase": "rainbow", "random_flicker": "flashing"}
KINDS = {0: "motherboard", 1: "ram", 2: "gpu", 3: "cooler", 4: "strip", 5: "keyboard", 6: "mouse", 7: "mousemat",
         8: "headset", 9: "headset_stand", 10: "gamepad", 11: "light", 12: "speaker", 15: "case"}
EMPTY_HEADER_LEDS = 60   # a motherboard's ARGB header reports 0 LEDs until someone says how many

RAINBOW = [(255, 0, 0), (255, 200, 0), (0, 255, 0), (0, 200, 255), (60, 0, 255), (255, 0, 160)]
RESEND_AFTER_S = 1.2   # send every change a second time: a dropped USB packet must not leave a fan behind
LISTEN_COLOR: RGB = (124, 60, 255)  # ASTRO Nebula purple
PARTS = ("fans", "ram", "other")
TARGETS = ("all",) + PARTS
LEDS_PER_FAN = 16
FANS_PER_PORT = 3   # what L-Connect reports for this PC (4 ports x 3 fans)
PORTS = 4
FAN_TYPES = ("dual", "inner", "outer", "none")
# devices (OpenRGB kinds / names) that light the case fans when there is no Lian Li hub
FAN_KINDS = ("cooler", "strip", "case")
_FAN_NAME = re.compile(r"\bfans?\b|uni ?hub|lighting node|commander|smart device|\bhue\b|riing|aer rgb", re.I)


def fan_effect(e: str) -> str:
    e = LEGACY_FX.get(e, e)
    return e if e in FAN_EFFECTS else RAM_TO_FAN.get(e, "static")


def ram_effect(e: str) -> str:
    e = LEGACY_FX.get(e, e)
    return e if e in RAM_FX else FAN_TO_RAM.get(e, "static")


def other_effect(e: str) -> str:
    e = ram_effect(e)
    e = RAM_TO_OTHER.get(e, e)
    return e if e in OTHER_FX else "static"


@dataclass
class LightState:
    colors: list[RGB] = field(default_factory=lambda: [(124, 60, 255)])
    effect: str = "static"
    brightness: int = 100   # 0..100
    speed: int = 40         # 0..100
    on: bool = True
    fans: list[dict] | None = None   # effect "custom": per fan {"inner": RGB, "outer": RGB}
    outer: list[RGB] | None = None   # fans: outer-ring colours (colors = inner ring); None = split colors
    direction: int = 0               # 0 = one way, 1 = the other (effects that have a direction)

    def to_json(self) -> dict:
        d = {"colors": [hex_of(c) for c in self.colors], "effect": self.effect,
             "brightness": self.brightness, "speed": self.speed, "on": self.on}
        if self.fans:
            d["fans"] = [{"inner": hex_of(f["inner"]), "outer": hex_of(f["outer"])} for f in self.fans]
        if self.outer:
            d["outer"] = [hex_of(c) for c in self.outer]
        if self.direction:
            d["direction"] = self.direction
        return d

    def copy(self) -> "LightState":
        return LightState(list(self.colors), self.effect, self.brightness, self.speed, self.on,
                          [dict(f) for f in self.fans] if self.fans else None,
                          list(self.outer) if self.outer else None, self.direction)

    @classmethod
    def from_json(cls, d: dict | None) -> "LightState":
        s = cls()
        if not d:
            return s
        cols = [parse_color(c) for c in d.get("colors", [])]
        s.colors = [c for c in cols if c] or s.colors
        eff = LEGACY_FX.get(d.get("effect"), d.get("effect"))
        s.effect = eff if eff in EFFECTS else s.effect
        s.brightness = _clamp(d.get("brightness", s.brightness))
        s.speed = _clamp(d.get("speed", s.speed))
        s.on = bool(d.get("on", True))
        s.direction = 1 if d.get("direction") else 0
        if d.get("outer"):
            outer = [parse_color(c) for c in d["outer"]]
            s.outer = [c for c in outer if c] or None
        if d.get("fans"):
            fans = []
            for f in d["fans"]:
                inner, outer = parse_color(f.get("inner", "")), parse_color(f.get("outer", ""))
                fans.append({"inner": inner or (0, 0, 0), "outer": outer or inner or (0, 0, 0)})
            s.fans = fans
        if s.effect == "custom" and not s.fans:
            s.effect = "static"
        return s


def _clamp(v, lo=0, hi=100) -> int:
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return lo


def _scale(c, k: float) -> RGB:
    return tuple(max(0, min(255, round(v * k))) for v in c)  # type: ignore[return-value]


def gradient(colors: list[RGB], pos: float) -> RGB:
    """Colour at pos 0..1 along the colours, blended (the RAM sticks)."""
    if not colors:
        return (0, 0, 0)
    if len(colors) == 1:
        return colors[0]
    x = max(0.0, min(1.0, pos)) * (len(colors) - 1)
    i = min(int(x), len(colors) - 2)
    a, b, t = colors[i], colors[i + 1], x - i
    return tuple(round(a[j] + (b[j] - a[j]) * t) for j in range(3))  # type: ignore[return-value]


def ring_colors(st: LightState, ring: str, fan_type: str = "dual") -> list[RGB]:
    """The colours one ring uses. Without explicit outer colours: 1st colour inner, 2nd outer, ...
    Fans with one ring show all the colours on it."""
    cols = st.colors or [(255, 255, 255)]
    if fan_type != "dual":
        return list(dict.fromkeys(list(cols) + list(st.outer or [])))
    if st.outer:
        return list(cols) if ring == "inner" else list(st.outer)
    if len(cols) >= 2:
        return list(cols[0::2]) if ring == "inner" else list(cols[1::2])
    return list(cols)


def fan_static(st: LightState, fan: int, ring: str, fan_type: str = "dual") -> RGB:
    """The colour one fan ring shows in a still picture (static / custom / breathing)."""
    if st.effect == "custom" and st.fans:
        return st.fans[fan % len(st.fans)][ring]
    rc = ring_colors(st, ring, fan_type)
    return rc[fan % len(rc)]


def hub_channel(st: LightState, channel: int, fans_per_port: int, fan_type: str = "dual") -> tuple:
    """(effect code, colour bytes, speed 0..4, direction, brightness 0..4) for one hub channel."""
    port, ring = channel // 2, ("inner" if channel % 2 == 0 else "outer")
    missing = fan_type in ("inner", "outer") and ring != fan_type   # these fans have no such ring
    if not st.on or st.effect == "off" or missing:
        return (0x01, bytes(fans_per_port * LEDS_PER_FAN * 3), 0, 0, 4)
    eff = fan_effect(st.effect)
    code, n, has_dir = FAN_FX[eff]
    if n == "leds":
        k = st.brightness / 100.0
        leds: list[RGB] = []
        for f in range(fans_per_port):
            leds += [_scale(fan_static(st, port * fans_per_port + f, ring, fan_type), k)] * LEDS_PER_FAN
        return (code, rbg(leds), level(st.speed), 0, 4)
    rc = ring_colors(st, ring, fan_type)
    cols = (rc * 4)[:n] if n else []
    bright = level(st.brightness) if st.brightness <= 0 else max(1, level(st.brightness))
    return (code, effect_colour_block(cols, n), level(st.speed), st.direction if has_dir else 0, bright)


def ram_from(st: LightState) -> LightState:
    """What the RAM shows when one look is asked for the whole PC."""
    cols = list(st.colors)
    if st.effect == "custom" and st.fans:
        cols = [st.fans[0]["inner"], st.fans[0]["outer"]]
    elif st.outer:
        cols = list(st.colors) + list(st.outer)
    return LightState(cols, ram_effect(st.effect), st.brightness, st.speed, st.on, direction=st.direction)


def _boot_minutes() -> float:
    """Minutes since Windows started."""
    try:
        f = ctypes.windll.kernel32.GetTickCount64
        f.restype = ctypes.c_ulonglong
        return f() / 60000
    except (AttributeError, OSError):
        return 99.0


def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            return True
    except OSError:
        return False


def restrict_detectors(path: Path = OPENRGB_CONFIG, keep: set[str] = KEEP_DETECTORS) -> bool:
    """Switch every OpenRGB detector off except `keep`; edits only the detectors block."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return False
    m = re.search(r'"detectors"\s*:\s*\{', text)
    if not m:
        return False
    end = text.index("}", m.end())
    block = text[m.end():end]
    new = re.sub(r'"([^"]+)"\s*:\s*(true|false)',
                 lambda x: f'"{x.group(1)}": {"true" if x.group(1) in keep else "false"}', block)
    if new != block:
        path.write_text(text[:m.end()] + new + text[end:], encoding="utf-8")
    return True


def undo_restricted_detectors(path: Path = OPENRGB_CONFIG, keep: set[str] = KEEP_DETECTORS) -> bool:
    """Take back restrict_detectors(): OpenRGB fills an empty list with its own defaults. A list the
    user made (anything but exactly ours) stays as it is."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return False
    m = re.search(r'"detectors"\s*:\s*\{', text)
    if not m:
        return False
    end = text.index("}", m.end())
    found = re.findall(r'"([^"]+)"\s*:\s*(true|false)', text[m.end():end])
    if len(found) < 2 or any((on == "true") != (name in keep) for name, on in found):
        return False
    path.write_text(text[:m.end()] + text[end:], encoding="utf-8")
    return True


def undo_wrong_limit(storage, own_copy: bool, config: Path = OPENRGB_CONFIG) -> bool:
    """1.0.0 to 1.0.2 took every install whose lights had been changed once for one from before 1.0, and
    from its next start on showed only the RAM and the Lian Li hub: fans on the motherboard or on
    another maker's controller were gone. Only the developer's own copy is limited on purpose."""
    if own_copy or not storage.get("rgb.restricted"):
        return False
    storage.set("rgb.restricted", False)
    log.info("lighting: all devices are back (limited by mistake before); detectors freed: %s",
             undo_restricted_detectors(config))
    return True


def stop_old_ram_app() -> bool:
    """Ask the user's old RAM RGB Control to quit: both driving the RAM makes them flicker."""
    if not _port_open(OLD_RAM_APP_PORT):
        return False
    import urllib.request
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{OLD_RAM_APP_PORT}/api/quit", data=b"{}",
                                     headers={"X-App": "ram-rgb", "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=2).read()
        log.info("asked RAM RGB Control to quit (ASTRO drives the RAM now)")
        return True
    except OSError:
        return False


OPENRGB_TASK = r"\ASTRO AI\OpenRGB"   # logon task made at setup (runs elevated, no prompt)


def _run_task(name: str) -> bool:
    import subprocess
    try:
        r = subprocess.run(["schtasks", "/run", "/tn", name], capture_output=True, timeout=10,
                           creationflags=0x08000000)   # CREATE_NO_WINDOW
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def launch_openrgb(restricted: bool = False) -> bool:
    """Start OpenRGB elevated (RAM and motherboards need its driver): through the setup's logon
    task when it exists (no prompt), else with one Windows admin prompt."""
    if restricted:
        restrict_detectors()
    if _run_task(OPENRGB_TASK):
        log.info("started OpenRGB through its logon task")
        return True
    exe = openrgb_exe()
    if not exe.is_file():
        log.info("OpenRGB is not installed")
        return False
    args = f"--server --server-host 127.0.0.1 --server-port {PORT} --startminimized"
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", str(exe), args, str(exe.parent), 0)
    return rc > 32


@dataclass
class Device:
    index: int
    name: str
    kind: str          # "ram" | "fans" | "other"
    leds: int
    location: str = ""
    zones: list[int] = field(default_factory=list)   # LEDs per zone (fans: per channel)
    modes: list = field(default_factory=list)          # the device's own modes (hardware effects)
    what: str = ""                                     # motherboard | gpu | keyboard | ...
    zone_names: list[str] = field(default_factory=list)
    hub: bool = False                                  # the Lian Li hub ASTRO drives itself

    @property
    def key(self) -> str:
        return f"{self.name}|{self.location}"

    @property
    def fan_count(self) -> int:
        return (len(self.zones) // 2) * (self.zones[0] // LEDS_PER_FAN) if self.hub and self.zones else 0


class LightingEngine:
    def __init__(self, load: Callable[[], dict | None] | None = None,
                 save: Callable[[dict], None] | None = None, client_factory=OpenRGBClient,
                 hub_factory=SLInfinityHub, restricted: bool = False, disabled: set[str] | None = None,
                 port: int = PORT, on_change: Callable[[], None] | None = None,
                 fans_per_port: int = FANS_PER_PORT, fan_type: str = "", fan_devices: dict | None = None):
        self.fan_type = fan_type if fan_type in FAN_TYPES else ""   # "" = the user was not asked yet
        self.fan_devices: dict = dict(fan_devices or {})   # Device.key -> is it fans? (the user's word)
        self.fans_per_port = max(1, min(4, fans_per_port))   # Lian Li hub: fans on each port
        self.restricted = restricted              # only the RAM (and the hub), nothing else
        self.disabled: set[str] = set(disabled or ())   # Device.key the user switched off in ASTRO
        self.port = port
        self.on_change = on_change                # devices or status changed (any thread)
        self._load, self._save = load, save
        self._client_factory, self._hub_factory = client_factory, hub_factory
        saved = load() if load else None
        if saved and "fans" in saved and isinstance(saved["fans"], dict):
            self.fans = LightState.from_json(saved["fans"])
            self.ram = LightState.from_json(saved.get("ram") or saved["fans"])
        else:   # one look for everything (older saves)
            self.fans = LightState.from_json(saved)
            self.ram = ram_from(self.fans)
        # a new install leaves the lights as they are until the user asks for something
        self._touched = bool(saved)
        other = saved.get("other") if saved else None
        self.other = LightState.from_json(other) if isinstance(other, dict) else ram_from(self.fans)
        self.other.effect = other_effect(self.other.effect)
        self.ram.effect = ram_effect(self.ram.effect)
        self.overlay: str | None = None            # "listening" pulse
        self.listen_pulse = True
        self.client: OpenRGBClient | None = None
        self.hub = None
        self.devices: list[Device] = []
        self._orgb_devices: list[Device] = []
        self._sized: set[str] = set()   # empty ARGB headers already given a length
        self.status = "idle"   # idle | starting | ready | no_openrgb | error
        self._lock = threading.RLock()
        self._dirty = True
        self._gen = self._sent_gen = 0      # flush(): has the last change reached the devices?
        self._save_at = 0.0
        self._last: dict = {}      # device / hub channel -> signature of what was last sent
        self._resend_at = 0.0
        self._next_hub_try = 0.0
        self._next_orgb_try = 0.0
        self._stop = threading.Event()
        self._wake = threading.Event()   # set on every change: the loop sleeps until then
        self._thread: threading.Thread | None = None
        self._launched = False
        self._launch_if_needed = True

    # back-compat: "the" state is the fans' one
    @property
    def state(self) -> LightState:
        return self.fans

    # ------------------------------------------------------------ lifecycle --
    def start(self, launch_if_needed: bool = True) -> None:
        self._launch_if_needed = launch_if_needed

        def run() -> None:
            if self.restricted:
                stop_old_ram_app()
            self._open_hub()                 # needs nobody else: the fans light up right away
            self._next_hub_try = time.time() + 3
            if launch_if_needed and (openrgb_exe().is_file() or _port_open(self.port)):
                if self.restricted:
                    restrict_detectors()
                # right after Windows starts, the OpenRGB logon task may still be starting
                def bring_up() -> None:
                    for _ in range(30 if _boot_minutes() < 3 else 0):
                        if _port_open(self.port) or self._stop.is_set():
                            break
                        time.sleep(1)
                    if not self._stop.is_set():
                        self.ensure_openrgb()
                threading.Thread(target=bring_up, name="openrgb-start", daemon=True).start()
            self._loop()
        self._thread = threading.Thread(target=run, name="rgb", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread and self._thread.is_alive() and self._thread is not threading.current_thread():
            self._thread.join(2)
        self._save_now()
        if self.client:
            self.client.close()
        if self.hub:
            self.hub.close()

    def ensure_openrgb(self) -> bool:
        """True when OpenRGB answers; launches it (one admin prompt) at most once per run."""
        if _port_open(self.port):
            return True
        if not self._launched:
            self._launched = True
            if not self.devices:
                self.status = "starting"
            if not launch_openrgb(self.restricted):
                self.status = "no_openrgb" if not self.devices else self.status
                return False
        for _ in range(40):
            if _port_open(self.port):
                self._next_orgb_try = 0.0
                self._wake.set()
                return True
            time.sleep(0.5)
        return False

    def wait_ready(self, timeout: float = 8.0) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            if self.status == "ready" and self.devices:
                return True
            time.sleep(0.1)
        return self.status == "ready" and bool(self.devices)

    # ----------------------------------------------------------- fan kinds --
    @property
    def has_hub(self) -> bool:
        return any(d.hub for d in self.devices)

    @property
    def kind_of_fans(self) -> str:
        """What the looks are fitted to; before the user chose: what the hardware suggests."""
        return self.fan_type or ("dual" if self.has_hub or not self.devices else "inner")

    def _fan_fx(self, effect: str) -> str:
        """The hub has its own effects; other makers' fans have the common ones."""
        return other_effect(effect) if self.has("fans") and not self.has_hub else fan_effect(effect)

    def _is_fan(self, d: Device, hub: bool) -> bool:
        if d.key in self.fan_devices:
            return bool(self.fan_devices[d.key])
        return not hub and self.fan_type != "none" and (d.what in FAN_KINDS or bool(_FAN_NAME.search(d.name)))

    def set_fan_type(self, kind: str) -> None:
        if kind not in FAN_TYPES:
            return
        with self._lock:
            self.fan_type = kind
            self._rebuild()
        self._wake.set()

    def set_fan_device(self, key: str, is_fan: bool) -> None:
        """The user says whether a device lights the case fans (e.g. fans on a motherboard header)."""
        with self._lock:
            self.fan_devices[key] = bool(is_fan)
            self._rebuild()
        self._wake.set()

    # --------------------------------------------------------------- public --
    def get(self, target: str) -> LightState:
        return {"ram": self.ram, "other": self.other}.get(target, self.fans)

    def set(self, fans: LightState | None = None, ram: LightState | None = None,
            other: LightState | None = None) -> None:
        """New look for some parts. Returns at once: the lighting thread sends it."""
        with self._lock:
            if fans is not None:
                if fans.effect != "custom" or not fans.fans:
                    fans.effect = self._fan_fx(fans.effect)
                self.fans = fans
            if ram is not None:
                ram.effect = ram_effect(ram.effect)
                self.ram = ram
            if other is not None:
                other.effect = other_effect(other.effect)
                self.other = other
            self._touched = True
            self._gen += 1
            self._dirty = True
            self._save_at = time.time() + 0.6   # dragging a slider must not write the disk 20x/s
        self._wake.set()

    def _save_now(self) -> None:
        with self._lock:
            if not self._save_at:
                return
            self._save_at = 0.0
            data = {"fans": self.fans.to_json(), "ram": self.ram.to_json(), "other": self.other.to_json()}
        if self._save:
            self._save(data)

    def flush(self, timeout: float = 1.5) -> bool:
        """True once the last change was really sent to the devices."""
        gen, end = self._gen, time.time() + timeout
        while time.time() < end:
            if self._sent_gen >= gen:
                return True
            time.sleep(0.01)
        return False

    def set_enabled(self, key: str, on: bool) -> None:
        """Let ASTRO control one device, or leave it to its own program."""
        with self._lock:
            (self.disabled.discard if on else self.disabled.add)(key)
            self._last.clear()
            self._gen += 1
            self._dirty = True
        self._wake.set()

    def set_fans_per_port(self, n: int) -> None:
        with self._lock:
            self.fans_per_port = max(1, min(4, int(n)))
            self._rebuild()
        self._wake.set()

    def rescan(self) -> None:
        """Look for devices again (OpenRGB may have been installed meanwhile)."""
        self._launched = False
        self._next_orgb_try = self._next_hub_try = 0.0
        self._wake.set()
        threading.Thread(target=self.ensure_openrgb, name="openrgb-start", daemon=True).start()

    def apply(self, state: LightState, target: str = "all") -> None:
        if target == "ram":
            self.set(ram=state)
        elif target == "fans":
            self.set(fans=state)
        elif target == "other":
            self.set(other=state)
        else:
            self.set(fans=state, ram=ram_from(state), other=ram_from(state))

    def set_overlay(self, name: str | None) -> None:
        if not self.listen_pulse:
            name = None
        with self._lock:
            if name != self.overlay:
                self.overlay = name
                self._gen += 1
                self._dirty = True
        self._wake.set()

    def summary(self) -> dict:
        with self._lock:
            return {"status": self.status, "state": self.fans.to_json(), "ram": self.ram.to_json(),
                    "other": self.other.to_json(),
                    "devices": [{"name": d.name, "kind": d.kind, "what": d.what or d.kind, "leds": d.leds,
                                 "fans": d.fan_count, "hub": d.hub, "key": d.key, "enabled": d.key not in self.disabled}
                                for d in self.devices]}

    def has(self, part: str) -> bool:
        return any(d.kind == part and d.key not in self.disabled for d in self.devices) \
            and not (part == "fans" and self.fan_type == "none")

    def can_start(self) -> bool:
        """Whether there is a lighting engine to wait for at all."""
        return self.status == "starting" or openrgb_exe().is_file() or _port_open(self.port)

    def fan_count(self) -> int:
        return sum(d.fan_count for d in self.devices)

    def ring_colors(self) -> dict:
        kind = self.kind_of_fans
        return {"inner": ring_colors(self.fans, "inner", kind), "outer": ring_colors(self.fans, "outer", kind)}

    def current_fan_colors(self) -> list[dict]:
        """What every fan shows (still picture of the current state), to edit from."""
        n, kind = self.fan_count() or FANS_PER_PORT * PORTS, self.kind_of_fans
        st = self.fans
        if st.effect == "custom" and st.fans and len(st.fans) == n:
            return [dict(f) for f in st.fans]
        return [{"inner": fan_static(st, i, "inner", kind), "outer": fan_static(st, i, "outer", kind)}
                for i in range(n)]

    def ram_colors(self) -> list[list[RGB]]:
        """Per RAM stick, its LEDs' colours (still picture) for the page."""
        return [self._ram_leds(self.ram, d.leds, 1.0) for d in self._orgb_devices if d.kind == "ram"]

    # ------------------------------------------------------------- devices --
    def _open_hub(self) -> None:
        try:
            hub = self._hub_factory()
            if hub.open():
                self.hub = hub
                self._rebuild()
        except OSError as e:
            log.warning("SL Infinity hub: %s", e)

    def _connect(self) -> None:
        if not _port_open(self.port):
            return
        try:
            c = self._client_factory(port=self.port, name="ASTRO AI")
            c.connect()
            self.client = c
            self._refresh()
        except (OSError, OpenRGBError) as e:
            log.warning("OpenRGB connect failed: %s", e)
            self.client = None

    def _refresh(self) -> None:
        found = self.client.controllers()
        if not self.restricted and self._size_empty_headers(found):
            time.sleep(0.3)
            found = self.client.controllers()
        devs = []
        for c in found:
            kind = "ram" if c.type == DEVICE_TYPE_DRAM else "other"
            if not c.leds or (kind == "other" and self.restricted):
                continue
            if "sl infinity" in c.name.lower() and self.hub is not None:
                continue   # ASTRO drives this hub itself
            devs.append(Device(c.index, c.name, kind, len(c.leds), c.location,
                               [z.leds_count for z in c.zones], list(c.modes), KINDS.get(c.type, "light"),
                               [str(getattr(z, "name", "") or "") for z in c.zones]))
        devs.sort(key=lambda d: (d.kind != "ram", d.what, d.location))
        with self._lock:
            self._orgb_devices = devs
            self._rebuild()

    def _size_empty_headers(self, found: list) -> bool:
        """Fans and strips on a motherboard's ARGB header stay dark until it has a LED count."""
        done = False
        for c in found:
            for zi, z in enumerate(c.zones):
                key = f"{c.name}|{c.location}|{zi}"
                if z.leds_count == 0 and z.leds_max > 0 and key not in self._sized \
                        and f"{c.name}|{c.location}" not in self.disabled:
                    self._sized.add(key)
                    self.client.resize_zone(c.index, zi, min(z.leds_max, EMPTY_HEADER_LEDS))
                    done = True
        return done

    def _rebuild(self) -> None:
        with self._lock:
            devs = list(self._orgb_devices)
            hub = self.hub is not None and self.hub.alive
            for d in devs:
                if d.kind != "ram":
                    d.kind = "fans" if self._is_fan(d, hub) else "other"
            if hub:
                per = self.fans_per_port * LEDS_PER_FAN
                devs.append(Device(-1, getattr(self.hub, "name", "Lian Li"), "fans", per * PORTS * 2,
                                   "USB", [per] * (PORTS * 2), what="fans", hub=True))
            self.devices = devs
            self._last.clear()
            self._dirty = True
            self._gen += 1
            self.status = "ready" if devs else ("starting" if self.status == "starting" else "no_openrgb")
            log.info("rgb devices: %s", ", ".join(f"{d.name} ({d.what or d.kind}, {d.leds} LEDs)" for d in devs))
        if self.on_change:
            self.on_change()

    # ------------------------------------------------------------- sending --
    def _effective(self, kind: str) -> LightState:
        if self.overlay == "listening" and (kind != "other" or not (self.has("fans") or self.has("ram"))):
            return LightState([LISTEN_COLOR], "breathing", max(60, self.get(kind).brightness), 85)
        return self.get(kind)

    @staticmethod
    def _ram_leds(st: LightState, n: int, k: float) -> list[RGB]:
        cols = st.colors or [(255, 255, 255)]
        return [_scale(gradient(cols, i / (n - 1) if n > 1 else 0.0), k) for i in range(n)]

    def _plan(self, d: Device) -> tuple:
        """("direct", colours) or ("mode", index, Mode, led colours | None)."""
        st = self._effective(d.kind)
        rings: list[str] = []
        if d.kind == "fans":
            kind = self.kind_of_fans
            if kind == "dual" and st.on:   # some makers name the zones of the two rings
                rings = [next((r for r in ("inner", "outer") if r in n.lower()), "") for n in d.zone_names]
                rings = rings if all(rings) and {"inner", "outer"} <= set(rings) else []
            by_ring = {r: ring_colors(st, r) for r in ("inner", "outer")}
            st = st.copy()
            st.colors = ring_colors(st, "inner", "inner")   # one light: it shows all the colours
        if d.kind == "ram":
            eff = "off" if not st.on else ram_effect(st.effect)
            names = (RAM_FX.get(eff),)
        else:
            eff = "off" if not st.on else other_effect(st.effect)
            names = OTHER_FX[eff]
            if eff == "static" and all(_mode_index(d.modes, n) < 0 for n in ("Direct", "Custom")):
                names = ("Static",)   # no per-LED control: the device's own solid mode
        idx = next((i for i in (_mode_index(d.modes, n) for n in names if n) if i >= 0), -1)
        if idx < 0:
            k = 0.0 if eff == "off" else st.brightness / 100.0
            if eff in ("rainbow", "spectrum"):   # no such mode on this device: a still rainbow
                st = LightState(RAINBOW)
            if rings and eff == "static":
                leds: list[RGB] = []
                for r, n in zip(rings, d.zones):
                    leds += self._ram_leds(LightState(by_ring[r]), n, k)
                return ("direct", leds)
            return ("direct", self._ram_leds(st, d.leds, k))
        m = _copy_mode(d.modes[idx])
        if eff == "off":
            return ("mode", idx, m, None)
        m.speed = round(m.speed_min + (m.speed_max - m.speed_min) * st.speed / 100)
        if m.brightness_max:
            m.brightness = max(1, round(m.brightness_max * st.brightness / 100))
        leds = None   # type: ignore[assignment]
        if m.colors_max:
            want = m.colors_max
            cols = st.colors or [LISTEN_COLOR]
            k = 1.0 if m.brightness_max else st.brightness / 100.0   # no brightness of its own: dim the colours
            m.colors = [_scale(c, k) for c in (cols * want)[:want]]
            m.color_mode = 2
        elif m.flags & 0x20:  # per-LED colours: brightness goes into the colours
            leds = self._ram_leds(st, d.leds, st.brightness / 100.0)
            m.color_mode = 1
        return ("mode", idx, m, leds)

    @staticmethod
    def _signature(plan: tuple) -> tuple:
        if plan[0] == "direct":
            return ("direct", tuple(plan[1]))
        _, idx, m, leds = plan
        return ("mode", idx, m.speed, m.brightness, tuple(map(tuple, m.colors)), tuple(leds or ()))

    def _send(self, d: Device, plan: tuple) -> None:
        if plan[0] == "direct":
            self.client.set_custom_mode(d.index)
            self.client.update_leds(d.index, plan[1])
        else:
            _, idx, m, leds = plan
            self.client.update_mode(d.index, idx, m)
            if leds:
                self.client.update_leds(d.index, leds)

    def _push(self, force: bool = False) -> bool:
        """Send what changed. Runs without the lock: the window never waits for USB."""
        with self._lock:
            devices, disabled = list(self.devices), set(self.disabled)
        sent = False
        for d in devices:
            if d.key in disabled or self._stop.is_set():
                continue
            if d.kind == "fans" and self.fan_type == "none":
                continue               # no lights in these fans: nothing to send
            if d.hub:
                st = self._effective("fans")
                for ch in range(len(d.zones)):
                    plan = hub_channel(st, ch, self.fans_per_port, self.kind_of_fans)
                    key = ("hub", ch)
                    if force or self._last.get(key) != plan:
                        self.hub.set_channel(ch, self.fans_per_port, plan[0], plan[1], plan[2], plan[3], plan[4])
                        self._last[key] = plan
                        sent = True
            elif self.client is not None:
                plan = self._plan(d)
                sig = self._signature(plan)
                if force or self._last.get(d.index) != sig:
                    self._send(d, plan)
                    self._last[d.index] = sig
                    sent = True
        return sent

    def _loop(self) -> None:
        while not self._stop.is_set():
            now = time.time()
            if (self.hub is None or not self.hub.alive) and now >= self._next_hub_try:
                self._next_hub_try = now + 3
                had = self.hub is not None
                self.hub = None
                if had:
                    self._rebuild()
                self._open_hub()
            if (self.client is None or not self.client.alive) and now >= self._next_orgb_try:
                self._next_orgb_try = now + 3
                if self.client is not None:
                    self.client = None
                    self._orgb_devices = []
                    self._rebuild()
                self._connect()
            try:
                if self.client is not None and self.client.device_list_changed.is_set():
                    self.client.device_list_changed.clear()
                    time.sleep(0.5)
                    self._refresh()
                with self._lock:
                    work, gen = bool(self.devices and self._dirty and self._touched), self._gen
                    if work:
                        self._dirty = False
                if work:
                    if self._push():
                        self._resend_at = time.time() + RESEND_AFTER_S
                    self._sent_gen = gen
                elif self._resend_at and time.time() >= self._resend_at:
                    self._resend_at = 0.0
                    self._push(force=True)
                if self._save_at and time.time() >= self._save_at:
                    self._save_now()
            except HubError as e:
                log.warning("rgb hub: %s", e)
                self._dirty = True
            except (OSError, OpenRGBError) as e:
                log.warning("rgb engine: %s", e)
                try:
                    self.client.close()
                except Exception:
                    pass
                self._dirty = True
            # idle: wake on a change (or every 0.5 s for reconnects); only a pending resend polls fast
            busy = self._resend_at or self._save_at or (self._dirty and self.devices and self._touched)
            self._wake.wait(0.05 if busy else 0.5)
            self._wake.clear()


def _mode_index(modes: list, name: str | None) -> int:
    for i, m in enumerate(modes):
        if name and m.name.lower() == name.lower():
            return i
    return -1


def _copy_mode(m):
    import copy
    return copy.copy(m)


def states_from_theme(th: dict, current: LightState | None = None) -> dict[str, LightState]:
    """A theme -> {"fans", "ram", "other"} looks. Parts the theme does not mention follow the fans."""
    fans = LightState.from_json({k: v for k, v in th.items() if k not in ("ram", "other")} | {
        "effect": th.get("effect", "static"), "brightness": th.get("brightness", 100), "speed": th.get("speed", 40)})
    if not th.get("colors") and current is not None:
        fans.colors = list(current.colors)
    return {"fans": fans, **{part: LightState.from_json(th[part]) if isinstance(th.get(part), dict) else ram_from(fans)
                             for part in ("ram", "other")}}


def theme_json(engine: "LightingEngine") -> dict:
    return {**engine.fans.to_json(), "ram": engine.ram.to_json(), "other": engine.other.to_json()}
