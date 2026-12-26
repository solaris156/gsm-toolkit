"""Prosty system tłumaczeń PL/EN oparty o pliki JSON (gsm_toolkit/i18n/*.json).

Klucze są tekstem polskim (język bazowy). Brak tłumaczenia => zwracany jest klucz.
"""
from __future__ import annotations

import json
from pathlib import Path

_DIR = Path(__file__).resolve().parent.parent / "i18n"
_lang = "pl"
_table: dict[str, str] = {}
SUPPORTED = {"pl": "Polski", "en": "English"}


def set_language(lang: str) -> None:
    global _lang, _table
    _lang = lang if lang in SUPPORTED else "pl"
    _table = {}
    if _lang != "pl":
        f = _DIR / f"{_lang}.json"
        if f.exists():
            _table = json.loads(f.read_text(encoding="utf-8"))


def language() -> str:
    return _lang


def tr(text: str, **kwargs) -> str:
    out = _table.get(text, text)
    return out.format(**kwargs) if kwargs else out
