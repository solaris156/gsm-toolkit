"""Przykładowa wtyczka GSM Toolkit — wzór dla własnych rozszerzeń.

Wtyczkę (plik .py lub pakiet) umieść w gsm_toolkit/plugins albo ~/.local/share/gsm-toolkit/plugins.
Jest wykrywana automatycznie przy starcie programu.
"""
from gsm_toolkit.actions.base import FULL, Action, Param

PLUGIN = {"name": "Przykładowa wtyczka", "version": "1.0", "description": "Kalkulator sum kontrolnych tekstu"}


def _hash_text(c):
    import hashlib
    text = str(c.p("text", "")).encode("utf-8")
    return {"md5": hashlib.md5(text).hexdigest(), "sha256": hashlib.sha256(text).hexdigest(), "długość": len(text)}


def register(registry):
    registry.add_action(Action(
        id="plugin.example.hash_text", section="admin", title="[Wtyczka] Suma kontrolna tekstu",
        func=_hash_text, params=[Param("text", "Tekst", required=True)],
        description="Akcja dostarczona przez przykładową wtyczkę.", status=FULL, module="plugins.example_plugin"))
