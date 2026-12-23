"""Audio control through the Windows Core Audio API (pycaw).

Every setter reads the value back afterwards, so results are verified, not assumed.
Tools run on worker threads, so each call initialises COM for its own thread.
"""
from __future__ import annotations

import contextlib
import warnings
from dataclasses import dataclass

from rapidfuzz import fuzz

warnings.filterwarnings("ignore", module=r"pycaw\..*")  # noisy per-property COM warnings

E_RENDER, E_CAPTURE, STATE_ACTIVE = 0, 1, 1


@contextlib.contextmanager
def com():
    import pythoncom

    pythoncom.CoInitialize()
    try:
        yield
    finally:
        pythoncom.CoUninitialize()


def _utils():
    from pycaw.pycaw import AudioUtilities

    return AudioUtilities


def pct(scalar: float) -> int:
    return int(round(scalar * 100))


def clamp_level(current: int, level: int | None, change: int | None) -> int:
    target = level if level is not None else current + (change or 0)
    return max(0, min(100, int(target)))


# ------------------------------------------------------------------ master --
def master_status() -> dict:
    with com():
        spk = _utils().GetSpeakers()
        v = spk.EndpointVolume
        return {"device": spk.FriendlyName, "volume": pct(v.GetMasterVolumeLevelScalar()),
                "muted": bool(v.GetMute())}


def set_master(level: int | None = None, change: int | None = None,
               muted: bool | None = None) -> dict:
    with com():
        v = _utils().GetSpeakers().EndpointVolume
        if level is not None or change is not None:
            target = clamp_level(pct(v.GetMasterVolumeLevelScalar()), level, change)
            v.SetMasterVolumeLevelScalar(target / 100.0, None)
            if target > 0 and muted is None and v.GetMute():
                v.SetMute(0, None)  # "turn it up" should also unmute
        if muted is not None:
            v.SetMute(1 if muted else 0, None)
        return {"volume": pct(v.GetMasterVolumeLevelScalar()), "muted": bool(v.GetMute())}


# ------------------------------------------------------------- per app -----
@dataclass
class AppSession:
    process: str          # e.g. "Discord.exe"
    volume: int
    muted: bool


def _sessions():
    out = []
    for s in _utils().GetAllSessions():
        if s.Process is None:
            continue
        try:
            out.append((s.Process.name(), s.SimpleAudioVolume))
        except Exception:  # process exited meanwhile
            continue
    return out


def _app_key(name: str) -> str:
    return name.lower().removesuffix(".exe").replace(" ", "")


def match_app(query: str, names: list[str]) -> list[str]:
    """Process names that match a spoken app name ('discord' -> 'Discord.exe')."""
    q = _app_key(query)
    exact = [n for n in names if _app_key(n) == q]
    if exact:
        return exact
    scored = [(fuzz.WRatio(q, _app_key(n)), n) for n in names]
    best = max((s for s, _ in scored), default=0)
    return [n for s, n in scored if s >= 85 and s >= best - 3]


def app_sessions() -> list[AppSession]:
    with com():
        res: dict[str, AppSession] = {}
        for name, vol in _sessions():
            res.setdefault(name, AppSession(name, pct(vol.GetMasterVolume()), bool(vol.GetMute())))
        return list(res.values())


def set_app(query: str, level: int | None = None, change: int | None = None,
            muted: bool | None = None) -> tuple[list[str], list[AppSession]]:
    """Returns (matched process names, sessions after the change)."""
    with com():
        sessions = _sessions()
        names = match_app(query, sorted({n for n, _ in sessions}))
        for name, vol in sessions:
            if name not in names:
                continue
            if level is not None or change is not None:
                vol.SetMasterVolume(clamp_level(pct(vol.GetMasterVolume()), level, change) / 100.0, None)
            if muted is not None:
                vol.SetMute(1 if muted else 0, None)
        after = {}
        for name, vol in _sessions():
            if name in names:
                after.setdefault(name, AppSession(name, pct(vol.GetMasterVolume()), bool(vol.GetMute())))
        return names, list(after.values())


# --------------------------------------------------------------- devices ----
def output_devices() -> list[dict]:
    with com():
        u = _utils()
        default_id = u.GetSpeakers().id
        return [{"name": d.FriendlyName, "id": d.id, "default": d.id == default_id}
                for d in u.GetAllDevices(data_flow=E_RENDER, device_state=STATE_ACTIVE)
                if d.FriendlyName]


def match_device(query: str, devices: list[dict]) -> list[dict]:
    q = query.lower()
    scored = [(max(fuzz.partial_ratio(q, d["name"].lower()), fuzz.WRatio(q, d["name"].lower())), d)
              for d in devices]
    best = max((s for s, _ in scored), default=0)
    return [d for s, d in scored if s >= 80 and s >= best - 3]


def set_output(device_id: str) -> str:
    from pycaw.constants import ERole

    with com():
        u = _utils()
        u.SetDefaultDevice(device_id, roles=[ERole.eConsole, ERole.eMultimedia, ERole.eCommunications])
        return u.GetSpeakers().id


# ------------------------------------------------------------------- mic ----
def set_mic_mute(muted: bool) -> dict:
    with com():
        u = _utils()
        mic = u.CreateDevice(u.GetMicrophone())
        mic.EndpointVolume.SetMute(1 if muted else 0, None)
        return {"device": mic.FriendlyName, "muted": bool(mic.EndpointVolume.GetMute())}
