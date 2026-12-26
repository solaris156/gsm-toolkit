"""Rejestr akcji wszystkich sekcji + akcje z wtyczek."""
from __future__ import annotations

import importlib

from gsm_toolkit.actions.base import Action

# (id, nazwa w GUI, nazwa sekcji w katalogu funkcji, ikona)
SECTIONS = [
    ("ident", "Identyfikacja i diagnostyka", "Identyfikacja i diagnostyka", "🔍"),
    ("modes", "Tryby i protokoły", "Obsługa trybów i protokołów", "🔌"),
    ("adb", "ADB i aplikacje", "ADB i zarządzanie Androidem", "📱"),
    ("firmware", "Firmware i flashowanie", "Firmware i flashowanie", "💾"),
    ("storage", "Pamięć i partycje", "Pamięć i partycje", "🗂"),
    ("backup", "Kopie zapasowe", "Kopie zapasowe i przywracanie", "🛟"),
    ("qualcomm", "Qualcomm", "Qualcomm", "🐉"),
    ("mediatek", "MediaTek", "MediaTek", "⚙"),
    ("unisoc", "Unisoc", "Unisoc", "🔧"),
    ("samsung", "Samsung i inne platformy", "Samsung i pozostałe platformy", "📦"),
    ("service", "Narzędzia serwisowe", "Narzędzia serwisowe i naprawcze", "🩺"),
    ("drivers", "Sterowniki i środowisko", "Sterowniki i środowisko", "🧩"),
    ("admin", "System i administracja", "System programu i administracja", "🛠"),
]
SECTION_MODULES = ["ident", "modes", "adb_apps", "firmware", "storage", "backup", "qualcomm", "mediatek", "unisoc",
                   "samsung", "service", "drivers", "admin"]
# Punkty katalogu świadomie pominięte
SKIPPED_ITEMS = {("System programu i administracja", "Zarządzanie licencjami."):
                 "Pominięte na życzenie użytkownika („Bez zarządzania licencjami”)."}

_cache: list[Action] | None = None
_plugin_actions: list[Action] = []


def builtin_actions() -> list[Action]:
    global _cache
    if _cache is None:
        acts: list[Action] = []
        for m in SECTION_MODULES:
            acts.extend(importlib.import_module(f"gsm_toolkit.actions.{m}").ACTIONS)
        _cache = acts
    return list(_cache)


def set_plugin_actions(actions: list[Action]) -> None:
    _plugin_actions[:] = actions


def all_actions() -> list[Action]:
    return builtin_actions() + list(_plugin_actions)


def by_section(section: str) -> list[Action]:
    return [a for a in all_actions() if a.section == section]


def get(action_id: str) -> Action:
    for a in all_actions():
        if a.id == action_id:
            return a
    raise KeyError(action_id)


def catalog_section_name(section_id: str) -> str:
    return next(s[2] for s in SECTIONS if s[0] == section_id)
