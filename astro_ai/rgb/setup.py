"""Runs engine/setup_lighting.ps1 with one Windows admin prompt and waits for it."""
from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from ..config import ROOT_DIR

log = logging.getLogger(__name__)
SCRIPT = ROOT_DIR / "engine" / "setup_lighting.ps1"
ERROR_CANCELLED = 1223


def _my_sid() -> str:
    import win32api
    import win32security

    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32security.TOKEN_QUERY)
    return win32security.ConvertSidToStringSid(win32security.GetTokenInformation(token, win32security.TokenUser)[0])


def run_setup() -> str:
    """"ok" | "denied" (the user said no to Windows) | "failed"."""
    import pywintypes
    import win32con
    import win32event
    import win32process
    from win32com.shell import shell, shellcon

    ps = Path(r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")
    args = subprocess.list2cmdline(["-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
                                    "-File", str(SCRIPT), "-UserSid", _my_sid()])
    try:
        info = shell.ShellExecuteEx(fMask=shellcon.SEE_MASK_NOCLOSEPROCESS, lpVerb="runas", lpFile=str(ps),
                                    lpParameters=args, nShow=win32con.SW_HIDE)
    except pywintypes.error as exc:
        return "denied" if exc.winerror == ERROR_CANCELLED else "failed"
    handle = info["hProcess"]
    if win32event.WaitForSingleObject(handle, 600_000) != win32event.WAIT_OBJECT_0:
        return "failed"
    code = win32process.GetExitCodeProcess(handle)
    log.info("lighting setup finished with %s", code)
    return "ok" if code == 0 else "failed"
