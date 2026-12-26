"""Lokalne konta użytkowników z hashowaniem haseł (PBKDF2-HMAC-SHA256)."""
from __future__ import annotations

import hashlib
import hmac
import os
import time

from gsm_toolkit.core.database import Database, get_db

ROLES = ("admin", "technik", "podgląd")
ITERATIONS = 200_000


def hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]:
    salt = salt or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)
    return dk.hex(), salt.hex()


class UserManager:
    def __init__(self, db: Database | None = None):
        self.db = db or get_db()

    def create(self, username: str, password: str, role: str = "technik") -> None:
        if role not in ROLES:
            raise ValueError(f"Nieznana rola: {role}")
        if len(password) < 6:
            raise ValueError("Hasło musi mieć co najmniej 6 znaków")
        if self.db.query("SELECT 1 FROM users WHERE username=?", (username,)):
            raise ValueError(f"Użytkownik {username} już istnieje")
        h, s = hash_password(password)
        self.db.execute("INSERT INTO users(username,pw_hash,salt,role,created) VALUES(?,?,?,?,?)",
                        (username, h, s, role, time.time()))

    def verify(self, username: str, password: str) -> dict | None:
        rows = self.db.query("SELECT * FROM users WHERE username=? AND active=1", (username,))
        if not rows:
            return None
        u = rows[0]
        h, _ = hash_password(password, bytes.fromhex(u["salt"]))
        return {"username": u["username"], "role": u["role"]} if hmac.compare_digest(h, u["pw_hash"]) else None

    def change_password(self, username: str, new_password: str) -> None:
        h, s = hash_password(new_password)
        self.db.execute("UPDATE users SET pw_hash=?, salt=? WHERE username=?", (h, s, username))

    def set_active(self, username: str, active: bool) -> None:
        self.db.execute("UPDATE users SET active=? WHERE username=?", (int(active), username))

    def delete(self, username: str) -> None:
        self.db.execute("DELETE FROM users WHERE username=?", (username,))

    def list(self) -> list[dict]:
        return self.db.query("SELECT username, role, created, active FROM users ORDER BY username")

    def ensure_default_admin(self) -> bool:
        """Tworzy konto admin/admin123 przy pierwszym uruchomieniu (należy zmienić hasło)."""
        if not self.db.query("SELECT 1 FROM users LIMIT 1"):
            self.create("admin", "admin123", "admin")
            return True
        return False
