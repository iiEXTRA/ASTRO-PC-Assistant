"""Direct driver for the Lian Li Uni Hub - SL Infinity (USB 0CF2:A102), lighting only.

OpenRGB sends one effect with one colour list to all 8 channels, so the inner and outer
rings could not run an effect in different colours (2026-12-05: "wrong colours" whenever
the rings differed). The hub's own firmware takes an effect per channel, which is how
L-Connect does it, so ASTRO talks to the hub itself. Protocol as documented in OpenRGB's
LianLiUniHubSLInfinityController (GPL): per channel a start packet (port + fan count),
a colour packet (RBG bytes) and a commit packet (effect, speed, direction, brightness).
Fan and pump SPEEDS are never touched; L-Connect keeps those.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import logging
import time

log = logging.getLogger(__name__)

VID, PID = 0x0CF2, 0xA102
USAGE_PAGE = 0xFF72
REPORT_ID = 0xE0
CHANNELS = 8
LEDS_PER_FAN = 16

# effect key -> (firmware code, colours: "leds" = one colour per LED | number of effect colours, has direction)
# The names follow L-Connect 3 for this hub.
FAN_FX: dict[str, tuple[int, object, bool]] = {
    "static": (0x01, "leds", False),
    "custom": (0x01, "leds", False),
    "breathing": (0x02, "leds", False),
    "rainbow_morph": (0x04, 0, False),
    "rainbow": (0x05, 0, True),
    "staggered": (0x18, 2, False),
    "tide": (0x1A, 2, False),
    "runway": (0x1C, 2, False),
    "mixing": (0x1E, 2, False),
    "stack": (0x20, 1, True),
    "stack_multi": (0x21, 0, True),
    "neon": (0x22, 0, False),
    "color_cycle": (0x23, 3, True),
    "meteor": (0x24, 2, False),
    "groove": (0x27, 2, True),
    "render": (0x28, 4, True),
    "tunnel": (0x29, 4, True),
}
LCONNECT_NAMES = {"static": "Static Color", "custom": "Static Color", "breathing": "Breathing",
                  "rainbow_morph": "Rainbow Morph", "rainbow": "Rainbow", "staggered": "Staggered",
                  "tide": "Tide", "runway": "Runway", "mixing": "Mixing", "stack": "Stack",
                  "stack_multi": "Stack Multi Color", "neon": "Neon", "color_cycle": "Color Cycle",
                  "meteor": "Meteor", "groove": "Groove", "render": "Render", "tunnel": "Tunnel"}
SPEED_CODES = (0x02, 0x01, 0x00, 0xFF, 0xFE)        # very slow .. very fast
BRIGHTNESS_CODES = (0x08, 0x03, 0x02, 0x01, 0x00)   # off, 25%, 50%, 75%, 100%


def fx_colours(effect: str) -> object:
    return FAN_FX.get(effect, (0, 0, False))[1]


def fx_has_direction(effect: str) -> bool:
    return FAN_FX.get(effect, (0, 0, False))[2]


def limit(c) -> tuple[int, int, int]:
    """The hub's LED limiter (as L-Connect): very bright whites are capped to protect the LEDs."""
    s = sum(c)
    k = 460.0 / s if s > 460 else 1.0
    return tuple(int(v * k) for v in c)  # type: ignore[return-value]


def rbg(colours) -> bytes:
    out = bytearray()
    for c in colours:
        r, g, b = limit(c)
        out += bytes((r, b, g))
    return bytes(out)


def effect_colour_block(colours: list, n: int) -> bytes:
    """Effects with n colours want a 6 x 4 colour table (72 bytes), missing colours black."""
    four = (list(colours) + [(0, 0, 0)] * 4)[:4] if n else [(0, 0, 0)] * 4
    return rbg(four) * 6


def level(value: int) -> int:
    """0..100 -> 0..4"""
    return max(0, min(4, round(max(0, min(100, value)) / 25)))


# ------------------------------------------------------------------ Windows HID --
class _GUID(ctypes.Structure):
    _fields_ = [("d1", wt.DWORD), ("d2", wt.WORD), ("d3", wt.WORD), ("d4", ctypes.c_ubyte * 8)]


class _IFDATA(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("guid", _GUID), ("flags", wt.DWORD), ("reserved", ctypes.c_void_p)]


class _ATTR(ctypes.Structure):
    _fields_ = [("Size", wt.ULONG), ("VendorID", wt.USHORT), ("ProductID", wt.USHORT), ("Version", wt.USHORT)]


class _CAPS(ctypes.Structure):
    _fields_ = [("Usage", wt.USHORT), ("UsagePage", wt.USHORT), ("InLen", wt.USHORT), ("OutLen", wt.USHORT),
                ("FeatLen", wt.USHORT), ("Reserved", wt.USHORT * 17), ("Rest", wt.USHORT * 10)]


GENERIC_WRITE = 0x40000000
SHARE_RW = 0x3
OPEN_EXISTING = 3
INVALID = ctypes.c_void_p(-1).value


def _dlls():
    hid = ctypes.WinDLL("hid")
    sa = ctypes.WinDLL("setupapi")
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    sa.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    sa.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_void_p, wt.DWORD]
    sa.SetupDiEnumDeviceInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wt.DWORD,
                                               ctypes.c_void_p]
    sa.SetupDiGetDeviceInterfaceDetailW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wt.DWORD,
                                                    ctypes.c_void_p, ctypes.c_void_p]
    sa.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    k32.CreateFileW.restype = ctypes.c_void_p
    k32.CreateFileW.argtypes = [ctypes.c_wchar_p, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD,
                                ctypes.c_void_p]
    k32.WriteFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    hid.HidD_GetAttributes.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    hid.HidD_GetPreparsedData.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
    return hid, sa, k32


class HubError(OSError):
    pass


class SLInfinityHub:
    """One open handle to the hub's lighting interface. Write-only; shared with L-Connect."""

    name = "Lian Li Uni Hub - SL Infinity"

    def __init__(self) -> None:
        self._h = None
        self._out_len = 353
        self._hid, self._sa, self._k32 = _dlls()

    @property
    def alive(self) -> bool:
        return self._h is not None

    def open(self) -> bool:
        hid, sa, k32 = self._hid, self._sa, self._k32
        guid = _GUID()
        hid.HidD_GetHidGuid(ctypes.byref(guid))
        info = sa.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, 0x12)  # present | interface
        if not info or info == INVALID:
            return False
        try:
            i = 0
            while True:
                d = _IFDATA()
                d.cbSize = ctypes.sizeof(d)
                if not sa.SetupDiEnumDeviceInterfaces(info, None, ctypes.byref(guid), i, ctypes.byref(d)):
                    return False
                i += 1
                need = wt.DWORD()
                sa.SetupDiGetDeviceInterfaceDetailW(info, ctypes.byref(d), None, 0, ctypes.byref(need), None)
                buf = ctypes.create_string_buffer(max(need.value, 8))
                ctypes.cast(buf, ctypes.POINTER(wt.DWORD))[0] = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
                if not sa.SetupDiGetDeviceInterfaceDetailW(info, ctypes.byref(d), buf, need, None, None):
                    continue
                path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
                if f"vid_{VID:04x}&pid_{PID:04x}" not in path.lower():
                    continue
                h = k32.CreateFileW(path, GENERIC_WRITE, SHARE_RW, None, OPEN_EXISTING, 0, None)
                if not h or h == INVALID:
                    continue
                caps = _CAPS()
                pp = ctypes.c_void_p()
                if hid.HidD_GetPreparsedData(h, ctypes.byref(pp)):
                    hid.HidP_GetCaps(pp, ctypes.byref(caps))
                    hid.HidD_FreePreparsedData(pp)
                if caps.UsagePage != USAGE_PAGE or caps.OutLen < 65:
                    k32.CloseHandle(h)
                    continue
                self._h, self._out_len = h, caps.OutLen
                log.info("SL Infinity hub opened (report %d bytes)", caps.OutLen)
                return True
        finally:
            sa.SetupDiDestroyDeviceInfoList(info)

    def close(self) -> None:
        if self._h is not None:
            self._k32.CloseHandle(self._h)
            self._h = None

    def _write(self, data: bytes) -> None:
        if self._h is None:
            raise HubError("hub not open")
        buf = (bytes(data) + bytes(self._out_len))[: self._out_len]
        done = wt.DWORD()
        if not self._k32.WriteFile(self._h, buf, len(buf), ctypes.byref(done), None):
            err = ctypes.get_last_error()
            self.close()
            raise HubError(f"hub write failed ({err})")
        time.sleep(0.005)

    def set_channel(self, channel: int, fans: int, effect: int, data: bytes, speed: int = 2,
                    direction: int = 0, brightness: int = 4) -> None:
        """One channel (0..7; even = inner ring, odd = outer ring of port channel//2 + 1)."""
        self._write(bytes((REPORT_ID, 0x10, 0x60, 1 + channel // 2, max(1, min(4, fans)))))
        self._write(bytes((REPORT_ID, 0x30 + channel)) + data[: 6 * LEDS_PER_FAN * 3])
        self._write(bytes((REPORT_ID, 0x10 + channel, effect, SPEED_CODES[speed], direction & 1,
                           BRIGHTNESS_CODES[brightness])))
