"""Ścieżki danych aplikacji (XDG na Linuksie, %APPDATA% na Windows)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from gsm_toolkit import APP_ID


def _base_dir(env: str, fallback: str) -> Path:
    override = os.environ.get("GSM_TOOLKIT_HOME")
    if override:
        return Path(override)
    if sys.platform.startswith("win"):
        return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / APP_ID
    return Path(os.environ.get(env, Path.home() / fallback)) / APP_ID


def config_dir() -> Path:
    return _ensure(_base_dir("XDG_CONFIG_HOME", ".config"))


def data_dir() -> Path:
    return _ensure(_base_dir("XDG_DATA_HOME", ".local/share"))


def log_dir() -> Path:
    return _ensure(data_dir() / "logs")


def backup_dir() -> Path:
    return _ensure(data_dir() / "backups")


def report_dir() -> Path:
    return _ensure(data_dir() / "reports")


def tools_dir() -> Path:
    """Katalog na narzędzia zewnętrzne instalowane przez aplikację (venv, klony git)."""
    return _ensure(data_dir() / "tools")


def plugin_dirs() -> list[Path]:
    return [Path(__file__).resolve().parent.parent / "plugins", _ensure(data_dir() / "plugins")]


def _ensure(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    return p
