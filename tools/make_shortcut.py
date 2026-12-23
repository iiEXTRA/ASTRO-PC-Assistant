"""Create ASTRO AI shortcuts (program folder + Start menu) for a self-contained install.

Usage:  <root>\\python\\python.exe tools\\make_shortcut.py [root]
The shortcut carries ASTRO's AppUserModelID, so the running window and the pinned
taskbar icon are the same item (pinning the running app pins this shortcut).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_ID = "ASTRO.AI.Desktop"  # must match app.py SetCurrentProcessExplicitAppUserModelID


def make(lnk: Path, root: Path) -> None:
    import pythoncom
    import win32com.client
    from win32com.propsys import propsys, pscon

    shell = win32com.client.Dispatch("WScript.Shell")
    sc = shell.CreateShortcut(str(lnk))
    sc.TargetPath = str(root / "python" / "pythonw.exe")
    sc.Arguments = "-m astro_ai"
    sc.WorkingDirectory = str(root)
    sc.IconLocation = str(root / "astro_ai" / "ui" / "assets" / "app-icon.ico") + ",0"
    sc.Description = "ASTRO AI"
    sc.Save()
    store = propsys.SHGetPropertyStoreFromParsingName(str(lnk), None, 2, propsys.IID_IPropertyStore)  # GPS_READWRITE
    store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(APP_ID, pythoncom.VT_LPWSTR))
    store.Commit()


def main() -> None:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1])
    start_menu = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    for lnk in (root / "ASTRO AI.lnk", start_menu / "ASTRO AI.lnk"):
        make(lnk, root)
        print("created", lnk)


if __name__ == "__main__":
    main()
