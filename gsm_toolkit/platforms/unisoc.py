"""Unisoc (Spreadtrum): rozpoznawanie chipsetów."""
from __future__ import annotations

import re

PLATFORM = "Unisoc"

CHIPSETS = {
    "sc9863a": "SC9863A", "ums9230": "T606", "ums512": "T618", "ums9620": "T760", "t610": "T610",
    "t606": "T606", "t612": "T612", "t616": "T616", "t618": "T618", "sc7731e": "SC7731E", "sc9832e": "SC9832E",
    "sc7731": "SC7731", "sc9820e": "SC9820E", "ums312": "T310", "ud710": "T740", "s9863a": "SC9863A",
    "sp9863a": "SC9863A", "sp7731e": "SC7731E", "sp9832e": "SC9832E", "ums9117": "T107", "ums9157": "T127",
}


def match_props(hw: str) -> str:
    for key, name in CHIPSETS.items():
        if re.search(rf"\b{key}", hw):
            return name
    if any(k in hw for k in ("unisoc", "spreadtrum", "sprd")):
        return "Unisoc (model nieustalony)"
    return ""


def chipset_from_string(s: str) -> str:
    return match_props(s.lower()) or "nieznany"
