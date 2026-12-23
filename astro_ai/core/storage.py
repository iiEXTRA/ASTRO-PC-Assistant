"""Local SQLite storage: settings, encrypted secrets, command history, execution log.

One connection guarded by a lock, so it is safe to call from worker threads.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import DEFAULTS, data_dir

_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS secrets  (name TEXT PRIMARY KEY, blob BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    source TEXT NOT NULL,          -- 'voice' | 'text'
    text TEXT NOT NULL,
    reply TEXT,
    status TEXT NOT NULL           -- 'ok' | 'partial' | 'failed' | 'cancelled' | 'running'
);
CREATE TABLE IF NOT EXISTS exec_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    command_id INTEGER,
    tool TEXT NOT NULL,
    args TEXT NOT NULL,
    status TEXT NOT NULL,          -- 'ok' | 'failed' | 'denied' | 'cancelled' | 'unverified'
    message TEXT
);
CREATE TABLE IF NOT EXISTS app_aliases (alias TEXT PRIMARY KEY, target TEXT NOT NULL);
"""


@dataclass
class HistoryItem:
    id: int
    ts: float
    source: str
    text: str
    reply: str | None
    status: str


class Storage:
    def __init__(self, path: Path | None = None):
        self.path = path or (data_dir() / "astro.db")
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")     # small writes no longer wait for the disk
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.executescript(_SCHEMA)
        self._db.commit()
        self._settings = dict(self._db.execute("SELECT key, value FROM settings"))   # read often: kept in memory

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ---------- settings ----------
    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            raw = self._settings.get(key)
        if raw is not None:
            return json.loads(raw)
        if default is not None:
            return default
        return DEFAULTS.get(key)

    def has(self, key: str) -> bool:
        return key in self._settings

    def set(self, key: str, value: Any) -> None:
        raw = json.dumps(value)
        with self._lock:
            if self._settings.get(key) == raw:
                return
            self._settings[key] = raw
            self._db.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, raw),
            )
            self._db.commit()

    # ---------- secrets (already-encrypted blobs; see core.secrets) ----------
    def put_secret_blob(self, name: str, blob: bytes) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO secrets(name, blob) VALUES(?, ?) "
                "ON CONFLICT(name) DO UPDATE SET blob=excluded.blob",
                (name, blob),
            )
            self._db.commit()

    def get_secret_blob(self, name: str) -> bytes | None:
        with self._lock:
            row = self._db.execute("SELECT blob FROM secrets WHERE name=?", (name,)).fetchone()
        return bytes(row[0]) if row else None

    def delete_secret(self, name: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM secrets WHERE name=?", (name,))
            self._db.commit()

    # ---------- history ----------
    def add_command(self, source: str, text: str) -> int:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO history(ts, source, text, status) VALUES(?, ?, ?, 'running')",
                (time.time(), source, text),
            )
            self._db.commit()
            return int(cur.lastrowid)

    def finish_command(self, command_id: int, reply: str, status: str) -> None:
        with self._lock:
            self._db.execute(
                "UPDATE history SET reply=?, status=? WHERE id=?", (reply, status, command_id)
            )
            self._db.commit()

    def recent_commands(self, limit: int = 20) -> list[HistoryItem]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id, ts, source, text, reply, status FROM history ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [HistoryItem(*r) for r in rows]

    # ---------- execution log ----------
    def log_action(self, command_id: int | None, tool: str, args: dict, status: str, message: str) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO exec_log(ts, command_id, tool, args, status, message) VALUES(?, ?, ?, ?, ?, ?)",
                (time.time(), command_id, tool, json.dumps(args, ensure_ascii=False), status, message),
            )
            self._db.commit()

    def actions_for(self, command_id: int) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT tool, args, status, message FROM exec_log WHERE command_id=? ORDER BY id",
                (command_id,),
            ).fetchall()
        return [{"tool": t, "args": json.loads(a), "status": s, "message": m} for t, a, s, m in rows]

    # ---------- app aliases (e.g. "الديسكورد" -> "Discord") ----------
    def set_alias(self, alias: str, target: str) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO app_aliases(alias, target) VALUES(?, ?) "
                "ON CONFLICT(alias) DO UPDATE SET target=excluded.target",
                (alias.strip().lower(), target),
            )
            self._db.commit()

    def aliases(self) -> dict[str, str]:
        with self._lock:
            rows = self._db.execute("SELECT alias, target FROM app_aliases").fetchall()
        return dict(rows)
