"""Build the folder that gets installed, and the installer.

    python tools/build_release.py [--repo owner/name] [--version 1.2.3] [--no-installer]

Needs Python 3.12 (64-bit) and Inno Setup 6. Output: dist/ASTRO-AI-Setup-<version>.exe
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD, DIST = ROOT / "build", ROOT / "dist"
APP = BUILD / "app"
PY_URL = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip"
PY_SHA = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"

# Qt pieces ASTRO never loads (a web browser engine, 3D, PDF, designer tools...)
QT_KEEP_MODULES = {"QtCore", "QtGui", "QtWidgets", "QtNetwork", "QtQml", "QtQuick", "QtMultimedia", "QtSvg",
                   "QtOpenGL"}
QT_KEEP_DLLS = re.compile(
    r"Qt6(Core|Gui|Widgets|Network|Qml\w*|Quick|QuickControls2\w*|QuickTemplates2|QuickLayouts|QuickShapes\w*|"
    r"QuickEffects|QuickVectorImage\w*|Multimedia|Svg|OpenGL|ShaderTools|Labs\w*)\.dll", re.I)
QT_KEEP_QML = {"QtQml", "QtQuick", "Qt"}
QT_DROP_QML = {"Quick/Dialogs"}
QT_KEEP_PLUGINS = {"platforms", "imageformats", "iconengines", "multimedia", "styles", "tls", "networkinformation"}
KEEP_ROOT_DLLS = re.compile(r"(av(codec|format|util)-|sw(resample|scale)-|msvcp|vcruntime|concrt|pyside6)", re.I)


def run(*cmd: str, **kw) -> None:
    print(">", " ".join(map(str, cmd))[:160], flush=True)
    subprocess.run(list(map(str, cmd)), check=True, **kw)


def rm(p: Path) -> None:
    shutil.rmtree(p) if p.is_dir() else p.unlink(missing_ok=True)


def python_runtime() -> None:
    cache = BUILD / "cache" / "python-embed.zip"
    cache.parent.mkdir(parents=True, exist_ok=True)
    if not cache.is_file():
        urllib.request.urlretrieve(PY_URL, cache)
    got = hashlib.sha256(cache.read_bytes()).hexdigest()
    if got != PY_SHA:
        cache.unlink()
        raise SystemExit(f"python embed: unexpected hash {got}")
    with zipfile.ZipFile(cache) as z:
        z.extractall(APP / "python")
    # isolated on purpose: PYTHONPATH and other Pythons on the PC cannot leak in
    (APP / "python" / "python312._pth").write_text("python312.zip\n.\nLib\\site-packages\n..\nimport site\n", encoding="ascii")


def packages() -> None:
    site = APP / "python" / "Lib" / "site-packages"
    run(sys.executable, "-m", "pip", "install", "--no-compile", "--only-binary=:all:", "--upgrade",
        "--disable-pip-version-check", "-q", "--target", site, "-r", ROOT / "requirements.txt")
    # win32com / pythoncom look for these next to the interpreter
    for dll in (site / "pywin32_system32").glob("*.dll"):
        shutil.copy2(dll, APP / "python")
    qt = site / "PySide6"
    for p in list(qt.iterdir()):
        n = p.name
        if p.is_dir():
            if n not in ("plugins", "qml") and not n.startswith("__"):
                rm(p)
        elif n.endswith(".pyd"):
            if n.split(".")[0] not in QT_KEEP_MODULES:
                rm(p)
        elif n.endswith(".dll"):
            if not (QT_KEEP_DLLS.fullmatch(n) or KEEP_ROOT_DLLS.match(n)):
                rm(p)
        elif p.suffix in (".exe", ".pyi", ".lib", ".json"):
            rm(p)
    for p in (qt / "plugins").iterdir():
        if p.name not in QT_KEEP_PLUGINS:
            rm(p)
    for p in (qt / "qml").iterdir():
        if p.name not in QT_KEEP_QML:
            rm(p)
    for rel in QT_DROP_QML:
        rm(qt / "qml" / "Qt" / rel) if (qt / "qml" / "Qt" / rel).exists() else None
    for junk in ("bin", "pythonwin", "share", "adodbapi"):
        rm(site / junk) if (site / junk).exists() else None
    for p in [*site.rglob("tests"), *site.rglob("test")]:
        if p.is_dir():
            rm(p)


def app_files(repo: str, version: str) -> None:
    shutil.copytree(ROOT / "astro_ai", APP / "astro_ai", ignore=shutil.ignore_patterns("__pycache__", "_build.json"))
    (APP / "astro_ai" / "_build.json").write_text(json.dumps({"repo": repo, "version": version}), encoding="utf-8")
    (APP / "engine").mkdir()
    shutil.copy2(ROOT / "engine" / "setup_lighting.ps1", APP / "engine")
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md", "PRIVACY.md", "README.md"):
        if (ROOT / name).is_file():
            shutil.copy2(ROOT / name, APP)
    # compiled once here, so the first start does not have to
    run(APP / "python" / "python.exe", "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash",
        APP / "astro_ai", APP / "python" / "Lib")


def find_iscc() -> Path:
    for base in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", ""),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
        p = Path(base) / "Inno Setup 6" / "ISCC.exe"
        if p.is_file():
            return p
    raise SystemExit("Inno Setup 6 not found (winget install JRSoftware.InnoSetup)")


def main() -> None:
    sys.path.insert(0, str(ROOT))
    from astro_ai.config import APP_VERSION

    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    ap.add_argument("--version", default=APP_VERSION)
    ap.add_argument("--no-installer", action="store_true")
    a = ap.parse_args()
    version = a.version.lstrip("v")
    if version != APP_VERSION:
        raise SystemExit(f"tag {version} does not match APP_VERSION {APP_VERSION} in astro_ai/config.py")
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("run this with Python 3.12: the packages must match the bundled Python")
    if APP.exists():
        shutil.rmtree(APP)
    APP.mkdir(parents=True)
    DIST.mkdir(exist_ok=True)
    python_runtime()
    packages()
    app_files(a.repo, version)
    run(APP / "python" / "python.exe", "-c", "import astro_ai.app, astro_ai.ui.bridge, astro_ai.system.tools, "
        "faster_whisper, PySide6.QtMultimedia, PySide6.QtQuick, edge_tts, yt_dlp; print('imports ok')", cwd=APP)
    mb = sum(f.stat().st_size for f in APP.rglob("*") if f.is_file()) / 1e6
    print(f"app folder: {mb:.0f} MB")
    if not a.no_installer:
        run(find_iscc(), "/Q", f"/DAppVersion={version}", f"/DRepo={a.repo}", ROOT / "installer" / "astro.iss")
        out = DIST / f"ASTRO-AI-Setup-{version}.exe"
        digest = hashlib.sha256(out.read_bytes()).hexdigest()
        (DIST / "SHA256SUMS.txt").write_text(f"{digest}  {out.name}\n", encoding="ascii", newline="\n")
        print(f"{out} ({out.stat().st_size / 1e6:.0f} MB) sha256 {digest}")


if __name__ == "__main__":
    main()
