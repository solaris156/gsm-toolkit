"""Konfiguracja aplikacji zapisywana w JSON."""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from gsm_toolkit.core import paths

DEFAULTS: dict[str, Any] = {
    "language": "pl",
    "theme": "dark",
    "dry_run": True,              # domyślnie bezpiecznie: operacje zapisu tylko symulowane
    "auto_backup": True,          # kopia przed zapisem partycji tam, gdzie to możliwe
    "confirm_dangerous": True,
    "device_poll_interval_ms": 3000,
    "adb_path": "adb",
    "fastboot_path": "fastboot",
    "check_updates_on_start": False,
    "log_level": "INFO",
    "font_size": 10,
    "sidebar_compact": False,
    "connections": {"adb_tcp": [], "serial_baudrate": 115200},
    "active_profile": "",
}


class Config:
    def __init__(self, path: Path | None = None):
        self.path = path or (paths.config_dir() / "config.json")
        self._lock = threading.Lock()
        self._data: dict[str, Any] = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        if self.path.exists():
            try:
                self._data.update(json.loads(self.path.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                pass

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, DEFAULTS.get(key, default))

    def set(self, key: str, value: Any, save: bool = True) -> None:
        self._data[key] = value
        if save:
            self.save()

    def as_dict(self) -> dict[str, Any]:
        return dict(self._data)


_config: Config | None = None


def get_config() -> Config:
    global _config
    if _config is None:
        _config = Config()
    return _config
