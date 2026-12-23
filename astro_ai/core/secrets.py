"""API keys encrypted with Windows DPAPI.

DPAPI ties the ciphertext to the current Windows user account on this
machine: the database file alone is useless anywhere else. Keys are never
logged and never shown back in full in the UI (only a masked hint).
"""
from __future__ import annotations

from .storage import Storage

_ENTROPY = b"ASTRO-AI/secrets/v1"


def _protect(data: bytes) -> bytes:
    import win32crypt  # pywin32

    return win32crypt.CryptProtectData(data, "ASTRO AI secret", _ENTROPY, None, None, 0)


def _unprotect(blob: bytes) -> bytes:
    import win32crypt

    _desc, data = win32crypt.CryptUnprotectData(blob, _ENTROPY, None, None, 0)
    return data


class SecretStore:
    def __init__(self, storage: Storage):
        self._storage = storage

    def set(self, name: str, value: str) -> None:
        value = value.strip()
        if not value:
            self._storage.delete_secret(name)
            return
        self._storage.put_secret_blob(name, _protect(value.encode("utf-8")))

    def get(self, name: str) -> str | None:
        blob = self._storage.get_secret_blob(name)
        if blob is None:
            return None
        try:
            return _unprotect(blob).decode("utf-8")
        except Exception:
            # Encrypted under another Windows user / machine: unusable.
            return None

    def has(self, name: str) -> bool:
        return self.get(name) is not None

    def hint(self, name: str) -> str:
        """Masked display such as '••••••••3fQ9'."""
        value = self.get(name)
        if not value:
            return ""
        return "•" * 8 + value[-4:]
