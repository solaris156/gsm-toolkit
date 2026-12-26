"""Sprawdzanie aktualizacji (GitHub Releases) oraz aktualizacja baz modeli i firmware."""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from gsm_toolkit import GITHUB_REPO, __version__
from gsm_toolkit.core.database import Database, get_db

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def parse_version(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", v or "")
    return tuple(int(n) for n in nums[:4]) or (0,)


def http_get_json(url: str, timeout: float = 10, token: str | None = None) -> dict | list:
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "gsm-toolkit"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - URL kontrolowany
        return json.loads(r.read().decode("utf-8"))


def check_for_update(repo: str = GITHUB_REPO, current: str = __version__) -> dict:
    """Zwraca informację o najnowszym wydaniu. Dla repo prywatnego potrzebny GSM_TOOLKIT_GITHUB_TOKEN."""
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    try:
        data = http_get_json(url, token=os.environ.get("GSM_TOOLKIT_GITHUB_TOKEN"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {"ok": False, "current": current,
                    "message": "Brak opublikowanych wydań lub repozytorium prywatne (ustaw GSM_TOOLKIT_GITHUB_TOKEN)."}
        return {"ok": False, "current": current, "message": f"Błąd HTTP {e.code}"}
    except (urllib.error.URLError, OSError, ValueError) as e:
        return {"ok": False, "current": current, "message": f"Brak połączenia: {e}"}
    latest = str(data.get("tag_name", "")).lstrip("v")
    return {"ok": True, "current": current, "latest": latest,
            "update_available": parse_version(latest) > parse_version(current),
            "url": data.get("html_url", ""), "notes": data.get("body", "")[:2000],
            "assets": [a.get("browser_download_url") for a in data.get("assets", [])]}


def _load_source(source: str) -> list[dict]:
    if source.startswith(("http://", "https://")):
        data = http_get_json(source)
    else:
        data = json.loads(Path(source).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("items", [])
    return list(data)


def update_model_db(source: str | None = None, db: Database | None = None) -> int:
    db = db or get_db()
    items = _load_source(source or str(DATA_DIR / "models.json"))
    for it in items:
        db.execute(
            "INSERT INTO model_db(model,brand,name,chipset,platform,extra_json) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(model) DO UPDATE SET brand=excluded.brand,name=excluded.name,chipset=excluded.chipset,"
            "platform=excluded.platform,extra_json=excluded.extra_json",
            (it["model"], it.get("brand", ""), it.get("name", ""), it.get("chipset", ""), it.get("platform", ""),
             json.dumps({k: v for k, v in it.items() if k not in {"model", "brand", "name", "chipset", "platform"}})))
    db.set_meta("model_db_count", str(len(items)))
    return len(items)


def update_firmware_db(source: str | None = None, db: Database | None = None) -> int:
    db = db or get_db()
    items = _load_source(source or str(DATA_DIR / "firmware.json"))
    for it in items:
        db.execute(
            "INSERT OR REPLACE INTO firmware_db(model,region,version,android,url,sha256,source) VALUES(?,?,?,?,?,?,?)",
            (it["model"], it.get("region", ""), it["version"], it.get("android", ""), it.get("url", ""),
             it.get("sha256", ""), it.get("source", "local")))
    return len(items)


def lookup_model(model: str, db: Database | None = None) -> dict | None:
    rows = (db or get_db()).query("SELECT * FROM model_db WHERE model=? COLLATE NOCASE", (model,))
    return rows[0] if rows else None
