"""Deklaratywny opis akcji programu (wspólny dla GUI, wtyczek, testów i mapy funkcji w README)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from gsm_toolkit.core.safety import OpContext

# Statusy realizacji (uczciwe — nic nie testowano na fizycznym telefonie)
FULL = "pełna"                       # czysty Python, testy na danych syntetycznych
DEVICE = "wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie"
EXTERNAL = "przez narzędzie zewnętrzne – nietestowana na telefonie"
HARDWARE = "wymaga sprzętu – nietestowana"
SKIPPED = "pominięta na życzenie użytkownika"
NATIVE = "natywna, testy na symulatorze, nietestowana na sprzęcie"


@dataclass
class Param:
    name: str
    label: str
    kind: str = "text"        # text | int | bool | choice | file | files | dir | save | password | multiline
    default: Any = ""
    choices: list = field(default_factory=list)
    filter: str = ""
    required: bool = False
    placeholder: str = ""


@dataclass
class Action:
    id: str
    section: str
    title: str
    func: Callable[["RunCtx"], Any]
    params: list[Param] = field(default_factory=list)
    description: str = ""
    dangerous: bool = False          # zapis/flashowanie/przywracanie → potwierdzenie + dry-run
    needs: str = ""                  # "" | adb | fastboot | device
    covers: list[str] = field(default_factory=list)   # punkty katalogu (z tej samej sekcji)
    status: str = DEVICE
    module: str = ""


class RunCtx:
    """Kontekst wykonania akcji: parametry, wybrane urządzenie, OpContext (dry-run/potwierdzenie/log/postęp)."""

    def __init__(self, op: OpContext, params: dict | None = None, device: dict | None = None):
        self.op = op
        self.params = params or {}
        self.device = device or {}
        self.serial = self.device.get("serial") or None

    def p(self, name: str, default: Any = None) -> Any:
        v = self.params.get(name, default)
        return default if v in ("", None) else v

    def path(self, name: str) -> Path:
        v = self.p(name)
        if not v:
            raise ValueError(f"Wymagany parametr: {name}")
        return Path(v)

    def log(self, s: str) -> None:
        self.op.log(s)

    @property
    def adb(self):
        from gsm_toolkit.protocols.adb import Adb
        return Adb(self.serial if self.device.get("transport") == "adb" else None)

    @property
    def fastboot(self):
        from gsm_toolkit.protocols.fastboot import Fastboot
        return Fastboot(self.serial if self.device.get("transport") == "fastboot" else None)


METHODS = ["adb", "edl", "mtk", "unisoc"]
LOADER_PARAMS = [Param("loader", "Loader / programmer / DA (opcjonalnie)", "file"),
                 Param("memory", "Pamięć (EDL)", "choice", "", ["", "emmc", "ufs", "nand", "spinor"]),
                 Param("fdl1", "FDL1 (Unisoc)", "file"), Param("fdl2", "FDL2 (Unisoc)", "file")]


def make_tool(c: RunCtx, method: str):
    """Zwraca obiekt narzędzia dla danej metody dostępu do pamięci."""
    if method == "adb":
        return c.adb
    if method == "fastboot":
        return c.fastboot
    if method == "edl":
        from gsm_toolkit.actions.qualcomm import edl_tool
        return edl_tool(c)
    if method == "mtk":
        from gsm_toolkit.protocols.mtk import MtkClient
        return MtkClient(c.p("loader"))
    if method == "unisoc":
        from gsm_toolkit.protocols.unisoc import SpdDump
        f1, f2 = c.p("fdl1"), c.p("fdl2")
        return SpdDump(Path(f1) if f1 else None, fdl2=Path(f2) if f2 else None)
    raise ValueError(f"Nieznana metoda: {method}")


def names_param(c: RunCtx, name: str = "partitions") -> list[str]:
    return [x.strip() for x in str(c.p(name, "")).replace(";", ",").split(",") if x.strip()]


def out_dir(ctx: RunCtx, name: str, default_sub: str) -> Path:
    from gsm_toolkit.core.paths import data_dir
    d = Path(ctx.p(name) or (data_dir() / default_sub))
    d.mkdir(parents=True, exist_ok=True)
    return d
