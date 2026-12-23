"""Checked downloads: progress, resume, and a pinned hash. A file only gets its real name after
its hash matched, so a broken or replaced download is never used."""
from __future__ import annotations

import hashlib
import os
import threading
from pathlib import Path
from typing import Callable


class DownloadError(Exception):
    pass


def git_blob_sha1(path: Path) -> str:
    h = hashlib.sha1(b"blob %d\0" % path.stat().st_size)
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def sha256_of(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def matches(path: Path, digest: str) -> bool:
    """digest: 64 hex chars = SHA-256; 40 = the git blob id Hugging Face shows for small files."""
    return (sha256_of(path) if len(digest) == 64 else git_blob_sha1(path)) == digest.lower()


def fetch(url: str, dest: Path, digest: str, progress: Callable[[int], None] | None = None,
          cancel: threading.Event | None = None, tries: int = 4) -> Path:
    """Download url to dest. progress(bytes so far)."""
    import httpx

    if not url.startswith("https://"):
        raise DownloadError("only https downloads are allowed")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and matches(dest, digest):
        return dest
    part = dest.with_name(dest.name + ".part")
    last: Exception | None = None
    failed = 0          # in a row: a try that got further starts the count again
    while failed < tries:
        have = begin = part.stat().st_size if part.exists() else 0
        try:
            with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(20, read=30),
                              headers={"Range": f"bytes={have}-"} if have else {}) as r:
                if r.status_code == 416:      # the part file is already complete (or bad: checked below)
                    pass
                else:
                    r.raise_for_status()
                    if have and r.status_code != 206:
                        have = 0
                    with part.open("ab" if have else "wb") as f:
                        for chunk in r.iter_bytes(1 << 18):
                            if cancel is not None and cancel.is_set():
                                raise DownloadError("cancelled")
                            f.write(chunk)
                            have += len(chunk)
                            if progress:
                                progress(have)
        except (httpx.HTTPError, OSError) as exc:
            last = exc
            failed = 1 if have > begin else failed + 1
            if cancel is not None and cancel.wait(2):
                raise DownloadError("cancelled") from exc
            continue
        if matches(part, digest):
            os.replace(part, dest)
            return dest
        part.unlink(missing_ok=True)
        failed += 1
        last = DownloadError(f"{dest.name}: the file does not match its expected hash")
    raise DownloadError(str(last))
