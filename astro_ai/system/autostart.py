"""Start with Windows: a per-user Run entry (no admin). An install that already uses a logon
task is reported as managed, so ASTRO is never started twice."""
from __future__ import annotations

import subprocess
import sys
import winreg
from pathlib import Path

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "ASTRO AI"
TASK = r"\ASTRO AI\ASTRO AI"


def has_task() -> bool:
    try:
        return subprocess.run(["schtasks", "/query", "/tn", TASK], capture_output=True, timeout=10,
                              creationflags=0x08000000).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def is_on() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as k:
            winreg.QueryValueEx(k, NAME)
        return True
    except OSError:
        return False


def set_on(on: bool) -> None:
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            exe = Path(sys.executable).with_name("pythonw.exe")
            winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, f'"{exe}" -m astro_ai --background')
        else:
            try:
                winreg.DeleteValue(k, NAME)
            except FileNotFoundError:
                pass
