"""Launch an AppEntry and verify that it is actually running."""
from __future__ import annotations

import logging
import os
import re
import subprocess
import time
from pathlib import Path

import psutil

from ..core.tools import ToolContext, ToolResult
from .index import AppEntry, epic_starts_after_update, normalize, update_state

log = logging.getLogger(__name__)

# Steam and Epic may need a minute to open themselves first: say so instead of keeping the user waiting
LAUNCH_TIMEOUT_S = {"lnk": 12.0, "uwp": 12.0, "steam": 10.0, "epic": 10.0}
STORES = {"steam": ("ستيم", "Steam"), "epic": ("ايبك", "Epic")}


def _norm_path(p: str | None) -> str | None:
    return os.path.normcase(os.path.abspath(p)) if p else None


def _process_paths() -> dict[int, str]:
    out = {}
    for proc in psutil.process_iter(["pid", "exe"]):
        exe = proc.info.get("exe")
        if exe:
            out[proc.info["pid"]] = os.path.normcase(exe)
    return out


def _visible_window_titles() -> list[str]:
    import win32gui

    titles: list[str] = []

    def cb(hwnd, _):
        if win32gui.IsWindowVisible(hwnd):
            t = win32gui.GetWindowText(hwnd)
            if t:
                titles.append(t)
        return True

    win32gui.EnumWindows(cb, None)
    return titles


def is_running(entry: AppEntry, procs: dict[int, str] | None = None) -> bool:
    procs = procs if procs is not None else _process_paths()
    return any(entry_owns_path(entry, path) for path in procs.values())


def entry_owns_path(entry: AppEntry, path: str) -> bool:
    """Whether a running process (normcased exe path) belongs to this app."""
    exe = _norm_path(entry.exe)
    inst = _norm_path(entry.install_dir)
    if exe and path == exe:
        return True
    if inst and path.startswith(inst + os.sep):
        return True
    # Squirrel-style apps (Discord, Slack, GitHub Desktop…): the shortcut points at a
    # stub next to the real program, which runs from a versioned subfolder such as
    # ...\Discord\app-1.0.9271\Discord.exe. Same file name under the stub's folder counts.
    if exe and path.startswith(os.path.dirname(exe) + os.sep) and os.path.basename(path) == os.path.basename(exe):
        return True
    # the same apps when the shortcut points at their updater: ...\Discord\Update.exe --processStart Discord.exe
    if exe and os.path.basename(exe) == "update.exe" and path.startswith(os.path.dirname(exe) + os.sep + "app-"):
        return True
    return False


def _start(entry: AppEntry) -> None:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if entry.kind == "lnk":
        os.startfile(entry.target)  # noqa: S606 - path comes from our own index, not the LLM
    elif entry.kind == "uwp":
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{entry.target}"], creationflags=flags)
    elif entry.kind == "steam":
        os.startfile(f"steam://rungameid/{int(entry.target)}")
    elif entry.kind in ("epic", "exe"):     # exe: a program the user picked while it was open
        os.startfile(entry.target)
    else:
        raise ValueError(f"unknown app kind {entry.kind}")


def _updating(entry: AppEntry, percent: int) -> ToolResult:
    ar, en = STORES[entry.kind]
    name = re.sub("[®™©]", "", entry.name).strip()
    alone = entry.kind == "epic" and epic_starts_after_update()
    log.info("launch: %s needs an update first (%s%%)", name, percent)
    return ToolResult(True, f"'{name}' is not running yet: it needs an update first, {en} was asked to install it",
                      verified=None, data={"app": entry.name, "update_needed": True},
                      said={"ar": f"{name} عليها تحديث، و{ar} ما يشغلها قبل ما يخلص."
                                  + (f" نزل منه {percent}%." if percent > 0 else "") + (" إذا خلص بتفتح لحالها." if alone else " إذا خلص قول لي أشغلها."),
                            "en": f"{name} needs an update, and {en} will not start it before that."
                                  + (f" {percent}% is downloaded." if percent > 0 else "") + (" It opens by itself when that is done." if alone else " Ask me again when it is done.")})


def launch(entry: AppEntry, ctx: ToolContext) -> ToolResult:
    can_check_process = bool(entry.exe or entry.install_dir)
    before = _process_paths()
    already = can_check_process and is_running(entry, before)
    titles_before = set(_visible_window_titles()) if not can_check_process else set()

    try:
        _start(entry)
    except OSError as exc:
        return ToolResult(False, f"Windows could not start '{entry.name}': {exc.strerror or exc}", verified=False)

    if already:
        return ToolResult(True, f"'{entry.name}' was already running; asked Windows to bring it up.",
                          verified=True, data={"app": entry.name, "already_running": True})

    if (left := update_state(entry)) is not None:
        return _updating(entry, left)
    look = time.monotonic() + 1
    deadline = time.monotonic() + LAUNCH_TIMEOUT_S.get(entry.kind, 12.0)
    want = normalize(entry.name).split(" ")[0]
    while time.monotonic() < deadline:
        if ctx.cancelled():
            return ToolResult(False, "cancelled while waiting for the app to start", verified=False)
        time.sleep(0.2)
        if entry.kind in STORES and time.monotonic() >= look:      # the store found an update just now
            look = time.monotonic() + 1
            if (left := update_state(entry)) is not None and not is_running(entry):
                return _updating(entry, left)
        if can_check_process:
            if is_running(entry):
                return ToolResult(True, f"'{entry.name}' is running.", verified=True, data={"app": entry.name})
        else:
            new_titles = set(_visible_window_titles()) - titles_before
            if any(want in normalize(t) for t in new_titles):
                return ToolResult(True, f"'{entry.name}' window is open.", verified=True, data={"app": entry.name})

    if can_check_process:
        if entry.kind in STORES:
            ar, en = STORES[entry.kind]
            name = re.sub("[®™©]", "", entry.name).strip()
            return ToolResult(True, f"{en} was asked to start '{name}', it has not opened yet", verified=None,
                              data={"app": entry.name},
                              said={"ar": f"طلبت {name} من {ar}، وباقي ما فتحت. لو طولت شوف {ar}، يمكن يحتاج منك شي.",
                                    "en": f"I asked {en} for {name}; it has not opened yet. If it takes long, look at {en}, "
                                          "it may need something from you."})
        return ToolResult(True, f"Launch of '{entry.name}' was requested but its process did not appear in time.",
                          verified=None, data={"app": entry.name})
    return ToolResult(True, f"Launch of '{entry.name}' was requested; could not confirm a new window.",
                      verified=None, data={"app": entry.name})
