"""Windows settings: brightness, colour theme, power plan, radios, session power."""
from __future__ import annotations

import asyncio
import ctypes
import os
import re
import subprocess
from dataclasses import dataclass

NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW

SETTINGS_PAGES = {
    "display": "ms-settings:display", "night_light": "ms-settings:nightlight",
    "sound": "ms-settings:sound", "bluetooth": "ms-settings:bluetooth",
    "wifi": "ms-settings:network-wifi", "network": "ms-settings:network",
    "power": "ms-settings:powersleep", "personalization": "ms-settings:personalization",
    "colors": "ms-settings:colors", "apps": "ms-settings:appsfeatures",
    "windows_update": "ms-settings:windowsupdate", "storage": "ms-settings:storagesense",
    "mouse": "ms-settings:mousetouchpad", "notifications": "ms-settings:notifications",
    "gaming": "ms-settings:gaming-gamemode",
}


def open_settings_page(page: str) -> None:
    os.startfile(SETTINGS_PAGES[page])


# ----------------------------------------------------------- brightness -----
def _per_monitor(fn) -> dict[str, object]:
    """Run fn(monitor_name) for every monitor in parallel (DDC/CI takes seconds per
    monitor). Monitors that fail (no DDC/CI, the sensor panel) are left out."""
    from concurrent.futures import ThreadPoolExecutor

    import screen_brightness_control as sbc

    names = sbc.list_monitors()

    def safe(name):
        try:
            return name, fn(name)
        except Exception:
            return name, None

    with ThreadPoolExecutor(max_workers=max(1, len(names))) as pool:
        return {n: v for n, v in pool.map(safe, names) if v is not None}


def get_brightness() -> dict[str, int]:
    import screen_brightness_control as sbc

    return _per_monitor(lambda n: int(sbc.get_brightness(display=n)[0]))


def set_brightness(level: int | None = None,
                   change: int | None = None) -> dict[str, tuple[int, int]]:
    """Applies to every monitor that supports it. Returns {monitor: (before, after)}."""
    import screen_brightness_control as sbc

    def one(name):
        cur = int(sbc.get_brightness(display=name)[0])
        target = max(0, min(100, int(level if level is not None else cur + (change or 0))))
        if target != cur:
            sbc.set_brightness(target, display=name)
        return cur, int(sbc.get_brightness(display=name)[0])
    return _per_monitor(one)


# --------------------------------------------------------------- theme ------
_PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


def get_dark_mode() -> bool:
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE) as k:
        return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0


def set_dark_mode(dark: bool) -> bool:
    import winreg

    val = 0 if dark else 1
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "AppsUseLightTheme", 0, winreg.REG_DWORD, val)
        winreg.SetValueEx(k, "SystemUsesLightTheme", 0, winreg.REG_DWORD, val)
    # Tell open windows (taskbar, Explorer, apps) the colour set changed.
    HWND_BROADCAST, WM_SETTINGCHANGE, SMTO_ABORTIFHUNG = 0xFFFF, 0x1A, 0x2
    res = ctypes.c_ulong()
    ctypes.windll.user32.SendMessageTimeoutW(HWND_BROADCAST, WM_SETTINGCHANGE, 0, "ImmersiveColorSet",
                                             SMTO_ABORTIFHUNG, 2000, ctypes.byref(res))
    return get_dark_mode() == dark


# ---------------------------------------------------------- power plans -----
@dataclass
class PowerPlan:
    guid: str
    name: str
    active: bool


_PLAN_RE = re.compile(r"([0-9a-fA-F-]{36})\s+\((.+?)\)\s*(\*)?")


def parse_power_plans(text: str) -> list[PowerPlan]:
    return [PowerPlan(m.group(1).lower(), m.group(2).strip(), bool(m.group(3)))
            for m in _PLAN_RE.finditer(text)]


def power_plans() -> list[PowerPlan]:
    out = subprocess.run(["powercfg", "/list"], capture_output=True, text=True,
                         creationflags=NO_WINDOW, timeout=10).stdout
    return parse_power_plans(out)


# Well-known scheme GUIDs (names are localised, GUIDs are not).
KNOWN_PLANS = {
    "balanced": "381b4222-f694-41f0-9685-ff5bb260df2e",
    "high_performance": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c",
    "power_saver": "a1841308-3bcb-4fda-a1a3-6d54ad6e9ddd",
    "ultimate_performance": "e9a42b02-d5df-448d-aa00-03f14749eb61",
}


def pick_plan(mode: str, plans: list[PowerPlan]) -> PowerPlan | None:
    guid = KNOWN_PLANS.get(mode)
    for p in plans:
        if p.guid == guid:
            return p
    words = {"high_performance": ("high", "performance"), "ultimate_performance": ("ultimate",),
             "power_saver": ("saver",), "balanced": ("balanced",)}[mode]
    for p in plans:  # OEM / duplicated plans have their own GUIDs
        if all(w in p.name.lower() for w in words):
            return p
    return None


def set_power_plan(plan: PowerPlan) -> bool:
    subprocess.run(["powercfg", "/setactive", plan.guid], capture_output=True,
                   creationflags=NO_WINDOW, timeout=10)
    return any(p.active and p.guid == plan.guid for p in power_plans())


# --------------------------------------------------------------- radios -----
def _radio_kind(kind: str):
    from winrt.windows.devices.radios import RadioKind

    return {"wifi": RadioKind.WI_FI, "bluetooth": RadioKind.BLUETOOTH}[kind]


def radio_states() -> dict[str, bool]:
    from winrt.windows.devices.radios import Radio, RadioKind, RadioState

    async def run():
        out = {}
        for r in await Radio.get_radios_async():
            key = {RadioKind.WI_FI: "wifi", RadioKind.BLUETOOTH: "bluetooth"}.get(r.kind)
            if key:
                out[key] = r.state == RadioState.ON
        return out
    return asyncio.run(run())


def set_radio(kind: str, on: bool) -> bool | None:
    """Returns the new state, or None if this PC has no such radio."""
    from winrt.windows.devices.radios import Radio, RadioState

    async def run():
        await Radio.request_access_async()
        radios = [r for r in await Radio.get_radios_async() if r.kind == _radio_kind(kind)]
        if not radios:
            return None
        for r in radios:
            await r.set_state_async(RadioState.ON if on else RadioState.OFF)
        await asyncio.sleep(0.5)
        radios = [r for r in await Radio.get_radios_async() if r.kind == _radio_kind(kind)]
        return all((r.state == RadioState.ON) == on for r in radios)
    return asyncio.run(run())


# ------------------------------------------------------- session power ------
def lock() -> bool:
    return bool(ctypes.windll.user32.LockWorkStation())


def sleep() -> None:
    # SetSuspendState(hibernate=False, force=False, wakeupEventsDisabled=False)
    ctypes.windll.powrprof.SetSuspendState(False, False, False)


def schedule_shutdown(restart: bool, delay_s: int) -> bool:
    flag = "/r" if restart else "/s"
    r = subprocess.run(["shutdown", flag, "/t", str(delay_s)], capture_output=True,
                       creationflags=NO_WINDOW, timeout=10)
    return r.returncode == 0


def cancel_shutdown() -> bool:
    r = subprocess.run(["shutdown", "/a"], capture_output=True, creationflags=NO_WINDOW, timeout=10)
    return r.returncode == 0  # non-zero also when nothing was scheduled
