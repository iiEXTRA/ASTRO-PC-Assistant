"""Application Manager: discovers installed apps and games and matches names.

Sources:
  - Start Menu + Desktop shortcuts (.lnk) for desktop programs
  - Get-StartApps (Microsoft Store / UWP apps, launched by AppUserModelID)
  - Steam libraries (appmanifest_*.acf)
  - Epic Games Launcher manifests (*.item)
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from rapidfuzz import fuzz, process

log = logging.getLogger(__name__)

_SKIP_WORDS = re.compile(
    r"\b(uninstall|uninstaller|remove|readme|read me|help|documentation|manual|release notes|"
    r"website|web site|license|changelog|support|faq|repair|setup|updater)\b|إلغاء التثبيت",
    re.IGNORECASE,
)
_STEAM_SKIP_IDS = {"228980"}  # Steamworks Common Redistributables
_STEAM_SKIP_NAMES = re.compile(r"^(proton|steam linux runtime|steamvr)", re.IGNORECASE)


@dataclass
class AppEntry:
    name: str
    kind: str                         # 'lnk' | 'uwp' | 'steam' | 'epic'
    target: str                       # .lnk path | AppUserModelID | steam appid | epic launch uri
    exe: str | None = None            # resolved executable (for verification)
    install_dir: str | None = None    # games: any process under here counts as running
    extra: dict = field(default_factory=dict)

    @property
    def key(self) -> str:
        return normalize(self.name)

    def to_dict(self) -> dict:
        return {"name": self.name, "kind": self.kind}


def normalize(name: str) -> str:
    name = name.replace("™", "").replace("®", "").replace("©", "")
    name = re.sub(r"\s+", " ", name)
    return name.strip().lower()


# ------------------------------------------------------------ discovery ----
def _start_menu_dirs() -> list[Path]:
    dirs = []
    for env, sub in (
        ("PROGRAMDATA", r"Microsoft\Windows\Start Menu\Programs"),
        ("APPDATA", r"Microsoft\Windows\Start Menu\Programs"),
        ("PUBLIC", "Desktop"),
        ("USERPROFILE", "Desktop"),
        ("USERPROFILE", "OneDrive/Desktop"),
    ):
        base = os.environ.get(env)
        if base:
            p = Path(base) / sub
            if p.is_dir():
                dirs.append(p)
    return dirs


def _resolve_lnk_targets(paths: list[Path]) -> dict[Path, str]:
    """Resolve .lnk -> target exe using the Windows Shell (COM)."""
    out: dict[Path, str] = {}
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        try:
            shell = win32com.client.Dispatch("WScript.Shell")
            for p in paths:
                try:
                    link = shell.CreateShortCut(str(p))
                    out[p] = link.TargetPath or ""
                    del link
                except Exception:
                    out[p] = ""
            del shell  # release COM objects before CoUninitialize
        finally:
            pythoncom.CoUninitialize()
    except Exception:
        log.exception("could not resolve shortcuts")
    return out


def scan_shortcuts() -> list[AppEntry]:
    lnks: list[Path] = []
    for d in _start_menu_dirs():
        try:
            lnks.extend(d.rglob("*.lnk"))
        except OSError:
            continue
    lnks = [p for p in lnks if not _SKIP_WORDS.search(p.stem)]
    targets = _resolve_lnk_targets(lnks)
    entries = []
    for p in lnks:
        target = targets.get(p, "")
        exe = target if target.lower().endswith(".exe") else None
        entries.append(AppEntry(name=p.stem, kind="lnk", target=str(p), exe=exe))
    return entries


def scan_start_apps() -> list[AppEntry]:
    """Microsoft Store / UWP apps via Get-StartApps."""
    try:
        cp = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
            capture_output=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        data = json.loads(cp.stdout.decode("utf-8", "replace") or "[]")
    except Exception:
        log.exception("Get-StartApps failed")
        return []
    if isinstance(data, dict):
        data = [data]
    entries = []
    for item in data:
        name, app_id = item.get("Name") or "", item.get("AppID") or ""
        if not name or not app_id or _SKIP_WORDS.search(name):
            continue
        if "!" not in app_id:  # desktop programs are covered by shortcuts
            continue
        entries.append(AppEntry(name=name, kind="uwp", target=app_id))
    return entries


def _vdf_values(text: str, key: str) -> list[str]:
    return [m.group(1).replace("\\\\", "\\") for m in re.finditer(rf'"{key}"\s+"([^"]*)"', text, re.IGNORECASE)]


def _steam_root() -> Path | None:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            path = winreg.QueryValueEx(k, "SteamPath")[0]
            return Path(path)
    except OSError:
        default = Path(r"C:\Program Files (x86)\Steam")
        return default if default.is_dir() else None


def scan_steam() -> list[AppEntry]:
    root = _steam_root()
    if not root or not root.is_dir():
        return []
    libraries = {root}
    vdf = root / "steamapps" / "libraryfolders.vdf"
    if vdf.is_file():
        for p in _vdf_values(vdf.read_text("utf-8", "replace"), "path"):
            libraries.add(Path(p))
    entries = []
    for lib in libraries:
        apps = lib / "steamapps"
        if not apps.is_dir():
            continue
        for acf in apps.glob("appmanifest_*.acf"):
            text = acf.read_text("utf-8", "replace")
            appid = (_vdf_values(text, "appid") or [""])[0]
            name = (_vdf_values(text, "name") or [""])[0]
            installdir = (_vdf_values(text, "installdir") or [""])[0]
            if not appid or not name or appid in _STEAM_SKIP_IDS or _STEAM_SKIP_NAMES.match(name):
                continue
            entries.append(AppEntry(
                name=name, kind="steam", target=appid,
                install_dir=str(apps / "common" / installdir) if installdir else None,
                extra={"manifest": str(acf)},
            ))
    return entries


def _epic_dir() -> Path:
    return Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests"


def _epic2_dir() -> Path:
    """The rewritten Epic launcher (December 2026) keeps its own list, in the user's folder."""
    return Path(os.environ.get("LOCALAPPDATA", "")) / "com.epicgames.eglv2"


def epic_installs() -> list[dict]:
    """Every Epic game on this PC, from the new launcher and the old one: ns, item, app, dir, exe, name, and
    updating = its files are being changed, so Epic will not start it yet."""
    out: list[dict] = []
    new = _epic2_dir()
    try:
        lines = (new / "installations.jsonl").read_text("utf-8", "replace").splitlines()
    except OSError:
        lines = []
    titles: dict = {}
    if lines:
        try:
            cache = json.loads((new / "cache" / "prod" / "catalog-cache.json").read_text("utf-8", "replace"))
            titles = {k: (v.get("item") or {}).get("title") for k, v in cache["items"].items()}
        except (OSError, ValueError, KeyError, AttributeError):
            pass
    for line in lines:
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("artifactId") and d.get("dir"):
            out.append({"ns": d.get("namespace"), "item": d.get("itemId"), "app": d["artifactId"], "dir": d["dir"],
                        "exe": d.get("launchExecutable"), "name": titles.get(d.get("itemId")) or Path(d["dir"]).name,
                        "updating": bool(d.get("pendingVersion")) or d.get("complete") is False})
    old = _epic_dir()
    for item in [*old.glob("Pending/*.item"), *old.glob("*.item")]:    # Pending: a game being updated is only there
        try:
            d = json.loads(item.read_text("utf-8", "replace"))
        except (OSError, ValueError):
            continue
        if d.get("DisplayName") and d.get("AppName"):
            out.append({"ns": d.get("CatalogNamespace"), "item": d.get("CatalogItemId"), "app": d["AppName"],
                        "dir": d.get("InstallLocation"), "exe": d.get("LaunchExecutable"), "name": d["DisplayName"],
                        "updating": item.parent.name == "Pending"})
    seen: set[str] = set()
    return [g for g in out if not (g["app"] in seen or seen.add(g["app"]))]


def epic_starts_after_update() -> bool:
    """The new launcher opens the game by itself once the update it was waiting for is in."""
    return (_epic2_dir() / "installations.jsonl").is_file()


def scan_epic() -> list[AppEntry]:
    entries = []
    for g in epic_installs():
        exe = str(Path(g["dir"]) / g["exe"]) if g["dir"] and g["exe"] else None
        if exe and not Path(exe).is_file():
            continue                       # removed, or never finished installing
        ident = f"{g['ns']}%3A{g['item']}%3A{g['app']}" if g["ns"] and g["item"] else g["app"]
        entries.append(AppEntry(name=g["name"], kind="epic", exe=exe, install_dir=g["dir"], extra={"app": g["app"]},
                                target=f"com.epicgames.launcher://apps/{ident}?action=launch&silent=true"))
    return entries


# Steam's StateFlags: 2 = an update is required, 256.. = it is being downloaded or put in place
_STEAM_BUSY = 2 | 256 | 512 | 1024 | 2048 | 1048576


def update_state(entry: AppEntry) -> int | None:
    """A game its launcher must update before it can start: how far the download is in %, or -1 when that
    is not known. None = nothing in the way (or not a game of Steam or Epic)."""
    if entry.kind == "epic":
        g = next((g for g in epic_installs() if g["app"] == entry.extra.get("app")), None)
        return -1 if g and g["updating"] else None
    if entry.kind == "steam" and entry.extra.get("manifest"):
        try:
            text = Path(entry.extra["manifest"]).read_text("utf-8", "replace")
        except OSError:
            return None

        def num(key: str) -> int:
            v = (_vdf_values(text, key) or ["0"])[0]
            return int(v) if v.isdigit() else 0
        if not num("StateFlags") & _STEAM_BUSY:
            return None
        total = num("BytesToDownload")
        return min(99, num("BytesDownloaded") * 100 // total) if total else -1
    return None


_PRIORITY = {"steam": 0, "epic": 0, "lnk": 1, "uwp": 2}


def merge(groups: Iterable[list[AppEntry]]) -> list[AppEntry]:
    best: dict[str, AppEntry] = {}
    for group in groups:
        for e in group:
            cur = best.get(e.key)
            if cur is None or _PRIORITY[e.kind] < _PRIORITY[cur.kind]:
                best[e.key] = e
    return sorted(best.values(), key=lambda e: e.key)


# ---------------------------------------------------------------- index ----
@dataclass
class Match:
    entry: AppEntry
    score: float


class AppIndex:
    MATCH_SCORE = 86     # accept a single best match at/above this
    MARGIN = 6           # ...if it beats the runner-up by this much

    def __init__(self, aliases: dict[str, str] | None = None):
        self._entries: list[AppEntry] = []
        self._aliases = {normalize(k): v for k, v in (aliases or {}).items()}
        self._lock = threading.Lock()
        self.ready = threading.Event()

    def set_entries(self, entries: list[AppEntry]) -> None:
        with self._lock:
            self._entries = list(entries)
        self.ready.set()

    def set_aliases(self, aliases: dict[str, str]) -> None:
        with self._lock:
            self._aliases = {normalize(k): v for k, v in aliases.items()}

    def scan(self) -> int:
        groups = []
        for fn in (scan_steam, scan_epic, scan_shortcuts, scan_start_apps):
            try:
                groups.append(fn())
            except Exception:
                log.exception("%s failed", fn.__name__)
        self.set_entries(merge(groups))
        log.info("app index: %d entries", len(self._entries))
        return len(self._entries)

    def refresh_games(self) -> None:
        """Read the Steam and Epic lists again (a few files): games come and go while ASTRO runs."""
        games: list[AppEntry] = []
        for fn in (scan_steam, scan_epic):
            try:
                games += fn()
            except Exception:
                log.exception("%s failed", fn.__name__)
        self.set_entries(merge([games, [e for e in self.entries if e.kind not in ("steam", "epic")]]))

    @property
    def entries(self) -> list[AppEntry]:
        with self._lock:
            return list(self._entries)

    def search(self, query: str, limit: int = 5) -> list[Match]:
        q = normalize(query)
        with self._lock:
            entries = list(self._entries)
            alias_target = self._aliases.get(q)
        if not q or not entries:
            return []
        if alias_target:
            q = normalize(alias_target)
        choices = {i: e.key for i, e in enumerate(entries)}
        scored: dict[int, float] = {}
        for _key, score, idx in process.extract(q, choices, scorer=fuzz.WRatio, limit=limit * 3):
            scored[idx] = score
        # Prefer exact and prefix matches ("discord" over "discord ptb").
        for idx, key in choices.items():
            if key == q:
                scored[idx] = 101.0
            elif key.startswith(q + " ") and idx in scored:
                scored[idx] = max(scored[idx], 92.0 - min(len(key) - len(q), 10) * 0.3)
        ranked = sorted(scored.items(), key=lambda kv: (-kv[1], len(entries[kv[0]].key)))
        return [Match(entries[i], s) for i, s in ranked[:limit]]

    def resolve(self, query: str) -> tuple[AppEntry | None, list[Match]]:
        """Return (entry, candidates). entry is None when nothing or several fit."""
        matches = self.search(query)
        if not matches:
            return None, []
        top = matches[0]
        runner = matches[1].score if len(matches) > 1 else 0.0
        if top.score >= 101 or (top.score >= self.MATCH_SCORE and top.score - runner >= self.MARGIN):
            return top.entry, matches
        return None, matches
