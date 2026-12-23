"""Updates from the project's GitHub Releases. Nothing is installed without the user's click, and
only an installer whose SHA-256 matches the one GitHub publishes for it is ever started."""
from __future__ import annotations

import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..config import APP_VERSION, data_dir, github_repo, is_dev_copy
from .download import fetch, matches

log = logging.getLogger(__name__)
_ASSET = re.compile(r"ASTRO-AI-Setup-[\d.]+\.exe")


@dataclass
class Update:
    version: str
    url: str
    sha256: str
    size: int


def version_tuple(v: str) -> tuple[int, ...]:
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", v.strip())
    return tuple(int(x) for x in m.groups()) if m else ()


def pick_update(release: dict, repo: str, current: str = APP_VERSION) -> Update | None:
    new = version_tuple(release.get("tag_name", ""))
    if not new or new <= version_tuple(current) or release.get("draft") or release.get("prerelease"):
        return None
    for a in release.get("assets", []):
        digest = a.get("digest") or ""
        url = a.get("browser_download_url") or ""
        if _ASSET.fullmatch(a.get("name", "")) and re.fullmatch(r"sha256:[0-9a-f]{64}", digest) \
                and url.startswith(f"https://github.com/{repo}/releases/download/"):
            return Update(".".join(map(str, new)), url, digest[7:], int(a.get("size", 0)))
    return None


def available() -> bool:
    return bool(github_repo()) and not is_dev_copy()


def check() -> Update | None:
    """Raises on network failure."""
    if not available():
        return None
    import httpx

    r = httpx.get(f"https://api.github.com/repos/{github_repo()}/releases/latest", timeout=10,
                  headers={"Accept": "application/vnd.github+json", "User-Agent": "ASTRO-AI"})
    if r.status_code == 404:    # no release yet
        return None
    r.raise_for_status()
    return pick_update(r.json(), github_repo())


def download(up: Update, progress: Callable[[int], None] | None = None) -> Path:
    folder = data_dir() / "updates"
    for old in folder.glob("ASTRO-AI-Setup-*"):
        if up.version not in old.name:
            old.unlink(missing_ok=True)
    return fetch(up.url, folder / f"ASTRO-AI-Setup-{up.version}.exe", up.sha256,
                 (lambda n: progress(int(n * 100 / max(1, up.size)))) if progress else None)


def run_installer(path: Path, sha256: str) -> None:
    """Called as the very last thing ASTRO does; the installer starts the new version again."""
    if not matches(path, sha256):
        log.error("the update changed on disk; not running it")
        return
    subprocess.Popen([str(path), "/SILENT", "/NORESTART", "/ASTROUPDATE=1"], close_fds=True)
