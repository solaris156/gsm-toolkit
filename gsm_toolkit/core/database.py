"""SQLite: historia urządzeń, operacji, użytkownicy, profile, licencje, bazy modeli/firmware."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from gsm_toolkit.core import paths

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    serial TEXT NOT NULL,
    manufacturer TEXT, model TEXT, mode TEXT, chipset TEXT,
    first_seen REAL NOT NULL, last_seen REAL NOT NULL,
    info_json TEXT,
    UNIQUE(serial)
);
CREATE TABLE IF NOT EXISTS operations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    user TEXT, device_serial TEXT,
    action TEXT NOT NULL, status TEXT NOT NULL,
    dry_run INTEGER NOT NULL DEFAULT 0,
    details TEXT
);
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    pw_hash TEXT NOT NULL, salt TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'technik',
    created REAL NOT NULL, active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS profiles (
    name TEXT PRIMARY KEY,
    data_json TEXT NOT NULL,
    updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS model_db (
    model TEXT PRIMARY KEY,
    brand TEXT, name TEXT, chipset TEXT, platform TEXT, extra_json TEXT
);
CREATE TABLE IF NOT EXISTS firmware_db (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    model TEXT, region TEXT, version TEXT, android TEXT, url TEXT, sha256 TEXT, source TEXT,
    UNIQUE(model, region, version)
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


class Database:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else paths.data_dir() / "gsm_toolkit.sqlite3"
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def execute(self, sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    def query(self, sql: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    # --- historia urządzeń -------------------------------------------------
    def record_device(self, serial: str, manufacturer: str = "", model: str = "", mode: str = "",
                      chipset: str = "", info: dict | None = None) -> None:
        now = time.time()
        self.execute(
            """INSERT INTO devices(serial, manufacturer, model, mode, chipset, first_seen, last_seen, info_json)
               VALUES(?,?,?,?,?,?,?,?)
               ON CONFLICT(serial) DO UPDATE SET
                 manufacturer=COALESCE(NULLIF(excluded.manufacturer,''), devices.manufacturer),
                 model=COALESCE(NULLIF(excluded.model,''), devices.model),
                 mode=excluded.mode,
                 chipset=COALESCE(NULLIF(excluded.chipset,''), devices.chipset),
                 last_seen=excluded.last_seen,
                 info_json=COALESCE(excluded.info_json, devices.info_json)""",
            (serial, manufacturer, model, mode, chipset, now, now, json.dumps(info) if info else None),
        )

    def devices(self) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM devices ORDER BY last_seen DESC")

    # --- historia operacji -------------------------------------------------
    def log_operation(self, action: str, status: str, device_serial: str = "", user: str = "",
                      dry_run: bool = False, details: Any = None) -> int:
        cur = self.execute(
            "INSERT INTO operations(ts, user, device_serial, action, status, dry_run, details) VALUES(?,?,?,?,?,?,?)",
            (time.time(), user, device_serial, action, status, int(dry_run),
             json.dumps(details, ensure_ascii=False, default=str) if details is not None else None),
        )
        return int(cur.lastrowid)

    def operations(self, limit: int = 500, device_serial: str | None = None) -> list[dict[str, Any]]:
        if device_serial:
            return self.query("SELECT * FROM operations WHERE device_serial=? ORDER BY ts DESC LIMIT ?",
                              (device_serial, limit))
        return self.query("SELECT * FROM operations ORDER BY ts DESC LIMIT ?", (limit,))

    # --- meta --------------------------------------------------------------
    def get_meta(self, key: str, default: str | None = None) -> str | None:
        rows = self.query("SELECT value FROM meta WHERE key=?", (key,))
        return rows[0]["value"] if rows else default

    def set_meta(self, key: str, value: str) -> None:
        self.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     (key, value))

    def close(self) -> None:
        with self._lock:
            self._conn.close()


_db: Database | None = None


def get_db() -> Database:
    global _db
    if _db is None:
        _db = Database()
    return _db


def set_db(db: Database) -> None:
    global _db
    _db = db
