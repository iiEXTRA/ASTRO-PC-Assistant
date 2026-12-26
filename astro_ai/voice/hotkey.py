"""Global activation shortcut using the Win32 RegisterHotKey API.

RegisterHotKey works system-wide without admin rights and without a keyboard
hook. Push-to-talk: after the hotkey fires we poll the main key until it is
released and then call on_release.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import logging
import re
import threading
import time
from typing import Callable

log = logging.getLogger(__name__)

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012

_MODS = {"ctrl": MOD_CONTROL, "control": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT,
         "win": MOD_WIN, "windows": MOD_WIN}
_KEYS = {"space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
         "backquote": 0xC0, "`": 0xC0, "insert": 0x2D, "home": 0x24, "end": 0x23,
         "pause": 0x13, "capslock": 0x14, "backspace": 0x08, "back": 0x08,
         "delete": 0x2E, "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
         "scrolllock": 0x91, "nummultiply": 0x6A, "numplus": 0x6B, "numminus": 0x6D, "numdot": 0x6E, "numdivide": 0x6F,
         ";": 0xBA, "=": 0xBB, ",": 0xBC, "-": 0xBD, ".": 0xBE, "/": 0xBF, "[": 0xDB, "\\": 0xDC, "]": 0xDD, "'": 0xDE}
_KEYS.update({f"num{d}": 0x60 + d for d in range(10)})
_KEYS.update({f"f{i}": 0x6F + i for i in range(1, 25)})
_KEYS.update({chr(c).lower(): c for c in range(ord("A"), ord("Z") + 1)})
_KEYS.update({str(d): 0x30 + d for d in range(10)})


_NAMES = {vk: name for name, vk in reversed(_KEYS.items())}   # the first name given to a key wins
_NAMES.update({0xC0: "`", 0x1B: "Esc", 0x21: "PageUp", 0x22: "PageDown", 0x91: "ScrollLock", 0x14: "CapsLock",
               0x6A: "NumMultiply", 0x6B: "NumPlus", 0x6D: "NumMinus", 0x6E: "NumDot", 0x6F: "NumDivide"})
_ALONE = re.compile(r"f\d+|pause|scrolllock|insert")      # keys nobody types with
# Taking these system-wide would break copy, paste, closing windows...
_RESERVED = {(MOD_CONTROL, ord(c)) for c in "ACVXZYSF"} | {(MOD_ALT, 0x73), (MOD_ALT, 0x09)}


class HotkeyError(ValueError):
    def __init__(self, text: str, code: str = "key"):
        super().__init__(text)
        self.code = code            # "key" | "modifier" | "taken" | "reserved": the UI has a sentence for each


def combo_name(mods: int, vk: int) -> str:
    """(MOD_CONTROL, VK_SPACE) -> 'Ctrl+Space'. Raises HotkeyError when it is no good as a shortcut."""
    if vk not in _NAMES:
        raise HotkeyError("unsupported key")
    if (mods, vk) in _RESERVED:
        raise HotkeyError("Windows needs this one", "reserved")
    name = _NAMES[vk]
    if mods == MOD_SHIFT and not _ALONE.fullmatch(name.lower()):
        raise HotkeyError("Shift alone is used for typing", "modifier")
    name = name if name != name.lower() else name.capitalize()
    combo = "+".join([m for m, bit in (("Ctrl", MOD_CONTROL), ("Alt", MOD_ALT), ("Shift", MOD_SHIFT), ("Win", MOD_WIN))
                      if mods & bit] + [name])
    parse_combo(combo)
    return combo


def parse_combo(combo: str) -> tuple[int, int]:
    """'Ctrl+Space' -> (MOD_CONTROL, VK_SPACE). Requires at least one modifier."""
    parts = [p.strip().lower() for p in combo.replace(" ", "").split("+") if p.strip()]
    if not parts:
        raise HotkeyError("empty shortcut")
    *mods, key = parts
    modmask = 0
    for m in mods:
        if m not in _MODS:
            raise HotkeyError(f"unknown modifier '{m}'")
        modmask |= _MODS[m]
    if key not in _KEYS:
        raise HotkeyError(f"unsupported key '{key}'")
    if modmask == 0 and not _ALONE.fullmatch(key):   # not the plain letter F
        raise HotkeyError("add Ctrl, Alt, Shift or Win (or use an F-key)", "modifier")
    return modmask, _KEYS[key]


class GlobalHotkey:
    HOTKEY_ID = 0xA57

    def __init__(self, on_press: Callable[[], None], on_release: Callable[[], None] | None = None):
        self.on_press = on_press
        self.on_release = on_release
        self.push_to_talk = False
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._ready = threading.Event()
        self._error: str | None = None
        self.combo = ""

    def start(self, combo: str) -> None:
        """(Re)register. Raises HotkeyError if Windows refuses (e.g. taken by another app)."""
        mods, vk = parse_combo(combo)
        self.stop()
        self._ready.clear()
        self._error = None
        self._thread = threading.Thread(target=self._run, args=(mods, vk), name="hotkey", daemon=True)
        self._thread.start()
        self._ready.wait(3)
        if self._error:
            raise HotkeyError(self._error, "taken")
        self.combo = combo

    def stop(self) -> None:
        if self._thread and self._thread_id:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread.join(2)
        self._thread = None
        self._thread_id = None

    def _run(self, mods: int, vk: int) -> None:
        user32 = ctypes.windll.user32
        self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        if not user32.RegisterHotKey(None, self.HOTKEY_ID, mods | MOD_NOREPEAT, vk):
            self._error = "shortcut is already used by another program"
            self._ready.set()
            return
        self._ready.set()
        msg = wt.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam == self.HOTKEY_ID:
                    self._safe(self.on_press)
                    if self.push_to_talk and self.on_release:
                        while user32.GetAsyncKeyState(vk) & 0x8000:
                            time.sleep(0.02)
                        self._safe(self.on_release)
        finally:
            user32.UnregisterHotKey(None, self.HOTKEY_ID)

    @staticmethod
    def _safe(fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception:
            log.exception("hotkey callback failed")
