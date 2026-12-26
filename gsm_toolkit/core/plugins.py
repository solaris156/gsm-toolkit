"""System wtyczek z automatycznym wykrywaniem modułów.

Wtyczka to moduł Pythona (plik .py lub pakiet) w katalogu gsm_toolkit/plugins lub
~/.local/share/gsm-toolkit/plugins, definiujący:

    PLUGIN = {"name": "...", "version": "...", "description": "..."}
    def register(registry): registry.add_action(ActionSpec(...))
"""
from __future__ import annotations

import importlib
import importlib.util
import pkgutil
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path

from gsm_toolkit.core import paths
from gsm_toolkit.core.logging_setup import get_logger

log = get_logger("plugins")


@dataclass
class PluginInfo:
    name: str
    module: str
    version: str = "?"
    description: str = ""
    loaded: bool = False
    error: str = ""
    actions: list = field(default_factory=list)


class PluginRegistry:
    def __init__(self):
        self.plugins: list[PluginInfo] = []
        self._current: PluginInfo | None = None

    def add_action(self, action) -> None:
        if self._current is None:
            raise RuntimeError("add_action poza register()")
        self._current.actions.append(action)

    @property
    def actions(self) -> list:
        return [a for p in self.plugins if p.loaded for a in p.actions]

    def discover(self, dirs: list[Path] | None = None) -> list[PluginInfo]:
        self.plugins.clear()
        for d in dirs or paths.plugin_dirs():
            if not d.exists():
                continue
            for mi in pkgutil.iter_modules([str(d)]):
                if mi.name.startswith("_"):
                    continue
                self._load(d, mi.name)
        return self.plugins

    def _load(self, directory: Path, name: str) -> None:
        mod_name = f"gsm_toolkit_plugin_{name}"
        info = PluginInfo(name=name, module=mod_name)
        try:
            target = directory / name
            spec = importlib.util.spec_from_file_location(
                mod_name, target / "__init__.py" if target.is_dir() else directory / f"{name}.py")
            if spec is None or spec.loader is None:
                raise ImportError("brak loadera")
            mod = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = mod
            spec.loader.exec_module(mod)
            meta = getattr(mod, "PLUGIN", {})
            info.name = meta.get("name", name)
            info.version = meta.get("version", "?")
            info.description = meta.get("description", "")
            self._current = info
            if hasattr(mod, "register"):
                mod.register(self)
            info.loaded = True
            log.info("Załadowano wtyczkę %s %s", info.name, info.version)
        except Exception as e:  # wtyczka nie może wywrócić aplikacji
            info.error = f"{e}\n{traceback.format_exc(limit=3)}"
            log.error("Błąd wtyczki %s: %s", name, e)
        finally:
            self._current = None
        self.plugins.append(info)


def discover_modules() -> list[dict]:
    """Automatyczne wykrywanie dostępnych modułów wewnętrznych pakietu."""
    import gsm_toolkit

    root = Path(gsm_toolkit.__file__).parent
    out = []
    for pkg in ("core", "protocols", "android", "firmware", "storage", "platforms", "service", "drivers"):
        for mi in pkgutil.iter_modules([str(root / pkg)]):
            name = f"gsm_toolkit.{pkg}.{mi.name}"
            try:
                importlib.import_module(name)
                out.append({"moduł": name, "status": "OK"})
            except Exception as e:  # pragma: no cover
                out.append({"moduł": name, "status": f"błąd: {e}"})
    return out
