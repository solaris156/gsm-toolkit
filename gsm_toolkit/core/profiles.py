"""Profile serwisowe — zapisane zestawy ustawień (dry-run, auto-kopia, ścieżki, narzędzia)."""
from __future__ import annotations

import json
import time

from gsm_toolkit.core.database import Database, get_db

DEFAULT_PROFILES = {
    "Bezpieczny (diagnostyka)": {"dry_run": True, "auto_backup": True, "confirm_dangerous": True},
    "Serwis — flashowanie": {"dry_run": False, "auto_backup": True, "confirm_dangerous": True},
}


class ProfileManager:
    def __init__(self, db: Database | None = None):
        self.db = db or get_db()
        for name, data in DEFAULT_PROFILES.items():
            if not self.get(name):
                self.save(name, data)

    def save(self, name: str, data: dict) -> None:
        self.db.execute(
            "INSERT INTO profiles(name,data_json,updated) VALUES(?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET data_json=excluded.data_json, updated=excluded.updated",
            (name, json.dumps(data, ensure_ascii=False), time.time()))

    def get(self, name: str) -> dict | None:
        rows = self.db.query("SELECT data_json FROM profiles WHERE name=?", (name,))
        return json.loads(rows[0]["data_json"]) if rows else None

    def delete(self, name: str) -> None:
        self.db.execute("DELETE FROM profiles WHERE name=?", (name,))

    def list(self) -> list[dict]:
        return [{"name": r["name"], **json.loads(r["data_json"])}
                for r in self.db.query("SELECT * FROM profiles ORDER BY name")]

    def apply(self, name: str, config) -> dict:
        data = self.get(name)
        if data is None:
            raise KeyError(name)
        for k, v in data.items():
            config.set(k, v, save=False)
        config.set("active_profile", name)
        return data
