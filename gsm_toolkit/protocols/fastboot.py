"""Klient Fastboot / fastbootd (opakowanie binarki `fastboot`)."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from gsm_toolkit.core.config import get_config
from gsm_toolkit.core.safety import OpContext, check_partition_write
from gsm_toolkit.core.tools import TOOLS, CancelToken, CommandError, run


def parse_getvar(text: str) -> dict[str, str]:
    """Parsuje wyjście `fastboot getvar all` (linie '(bootloader) key: value')."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        m = re.match(r"^(?:\(bootloader\)\s*)?([\w\-.:]+?):\s*(.*)$", line)
        if not m or line.startswith(("Finished", "all:", "getvar:", "OKAY")):
            continue
        k, v = m.group(1), m.group(2).strip()
        if k in ("partition-size", "partition-type", "is-logical", "has-slot") and ":" in v:
            sub, v = v.split(":", 1)
            k = f"{k}:{sub.strip()}"
            v = v.strip()
        out[k] = v
    return out


def parse_devices(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] in ("fastboot", "fastbootd", "bootloader"):
            out.append({"serial": parts[0], "state": parts[1]})
    return out


def partitions_from_vars(v: dict[str, str]) -> list[dict]:
    parts = []
    for k, size in v.items():
        if k.startswith("partition-size:"):
            name = k.split(":", 1)[1]
            try:
                sz = int(size, 16)
            except ValueError:
                sz = 0
            parts.append({"nazwa": name, "rozmiar": sz, "typ": v.get(f"partition-type:{name}", ""),
                          "logiczna": v.get(f"is-logical:{name}", "")})
    return sorted(parts, key=lambda p: p["nazwa"])


class Fastboot:
    def __init__(self, serial: str | None = None):
        self.serial = serial

    @property
    def binary(self) -> list[str]:
        cfg = get_config().get("fastboot_path", "fastboot")
        if cfg and cfg != "fastboot" and Path(cfg).exists():
            return [cfg]
        return TOOLS["fastboot"].require()

    def _cmd(self, *args: str) -> list[str]:
        return self.binary + (["-s", self.serial] if self.serial else []) + list(args)

    def raw(self, *args: str, timeout: float | None = 60, on_line: Callable[[str], None] | None = None,
            check: bool = True, cancel: CancelToken | None = None) -> str:
        return run(self._cmd(*args), timeout=timeout, on_line=on_line, check=check, cancel=cancel)

    def devices(self) -> list[dict]:
        return parse_devices(run(self.binary + ["devices"], timeout=15))

    def getvar(self, name: str) -> str:
        out = self.raw("getvar", name, timeout=20, check=False)
        return parse_getvar(out).get(name, "")

    def getvar_all(self) -> dict[str, str]:
        return parse_getvar(self.raw("getvar", "all", timeout=60, check=False))

    def is_fastbootd(self) -> bool:
        return self.getvar("is-userspace").lower() == "yes"

    def info(self) -> dict:
        v = self.getvar_all()
        return {
            "tryb": "fastbootd" if v.get("is-userspace") == "yes" else "fastboot (bootloader)",
            "produkt": v.get("product", ""), "wersja bootloadera": v.get("version-bootloader", ""),
            "wersja basebandu": v.get("version-baseband", ""), "odblokowany": v.get("unlocked", ""),
            "secure": v.get("secure", ""), "aktualny slot": v.get("current-slot", ""),
            "slot-count": v.get("slot-count", ""), "serialno": v.get("serialno", ""),
            "partycje": partitions_from_vars(v), "wszystkie": v,
        }

    def reboot(self, target: str = "system") -> str:
        args = {"system": ["reboot"], "bootloader": ["reboot", "bootloader"], "fastboot": ["reboot", "fastboot"],
                "recovery": ["reboot", "recovery"], "edl": ["oem", "edl"]}.get(target)
        if not args:
            raise ValueError(f"Nieznany tryb: {target}")
        return self.raw(*args, timeout=30, check=False)

    def flash(self, partition: str, image: str | Path, ctx: OpContext, slot: str = "") -> str:
        check_partition_write(partition)
        args = ["flash"] + ([f"--slot={slot}"] if slot else []) + [partition, str(image)]
        if not ctx.guard(f"fastboot flash {partition} {Path(image).name}"):
            return "dry-run"
        return self.raw(*args, timeout=None, on_line=ctx.log, cancel=ctx.cancel)

    def erase(self, partition: str, ctx: OpContext) -> str:
        check_partition_write(partition)
        if not ctx.guard(f"fastboot erase {partition}"):
            return "dry-run"
        return self.raw("erase", partition, timeout=300, on_line=ctx.log)

    def set_active(self, slot: str, ctx: OpContext) -> str:
        if slot not in ("a", "b"):
            raise ValueError("Slot musi być 'a' lub 'b'")
        if not ctx.guard(f"fastboot --set-active={slot}"):
            return "dry-run"
        return self.raw(f"--set-active={slot}", timeout=30)

    def boot(self, image: str | Path, ctx: OpContext) -> str:
        if not ctx.guard(f"fastboot boot {Path(image).name} (tymczasowy rozruch, bez zapisu)"):
            return "dry-run"
        return self.raw("boot", str(image), timeout=120)

    def diagnose(self) -> dict:
        try:
            devs = self.devices()
        except CommandError as e:
            return {"ok": False, "błąd": str(e)}
        if not devs:
            return {"ok": False, "komunikat": "Brak urządzeń w trybie fastboot (sprawdź kabel, reguły udev, tryb)."}
        res = {"ok": True, "urządzenia": devs}
        try:
            res["produkt"] = self.getvar("product")
            res["fastbootd"] = self.is_fastbootd()
        except CommandError as e:
            res["ok"] = False
            res["błąd komunikacji"] = str(e)
        return res
