"""Unisoc/Spreadtrum Download — integracja ze spd_dump (ilyakurdyukov/spreadtrum_flash).

FDL1/FDL2 pobierane są z pliku PAC. Wymaga sprzętu — NIETESTOWANE na telefonie.
"""
from __future__ import annotations

import re
from pathlib import Path

from gsm_toolkit.core.safety import OpContext, backup_path, check_partition_write, write_backup_meta
from gsm_toolkit.core.tools import TOOLS, run

SPD_ERRORS = {
    "wait": "Oczekiwanie na urządzenie — podłącz telefon w trybie Download (wyłączony, Vol- + USB).",
    "FDL1": "FDL1 nie odpowiada — niezgodny FDL1 lub adres ładowania (sprawdź PAC dla tego modelu).",
    "FDL2": "FDL2 nie odpowiada — niezgodny FDL2/adres lub brak zasilania baterii.",
    "LIBUSB_ERROR_ACCESS": "Brak uprawnień USB — zainstaluj reguły udev dla 1782:4d00.",
    "checksum": "Błąd sumy kontrolnej przesyłanego bloku — sprawdź kabel/port USB.",
    "partition not found": "Partycja nie istnieje na tym urządzeniu (sprawdź partition_list).",
    "timeout": "Przekroczony czas komunikacji — urządzenie wyszło z trybu Download.",
}


def analyze_flash_log(text: str) -> list[str]:
    """Analiza błędów flashowania Unisoc na podstawie logu spd_dump."""
    low = text.lower()
    hits = [hint for key, hint in SPD_ERRORS.items() if key.lower() in low]
    return hits or ["Nie rozpoznano znanych błędów w logu."]


def parse_partition_list(text: str) -> list[dict]:
    out = []
    for m in re.finditer(r"^\s*\d*\s*([\w\-]+)\s+(\d+)\s*(?:MB|KB|B)?\s*$", text, re.M):
        out.append({"nazwa": m.group(1), "rozmiar": int(m.group(2))})
    return out


class SpdDump:
    def __init__(self, fdl1: Path | None = None, fdl1_addr: int = 0x5000, fdl2: Path | None = None,
                 fdl2_addr: int = 0x9EFFFE00, wait: int = 300):
        self.fdl1, self.fdl1_addr, self.fdl2, self.fdl2_addr, self.wait = fdl1, fdl1_addr, fdl2, fdl2_addr, wait

    @classmethod
    def from_pac(cls, pac_path: Path, workdir: Path) -> "SpdDump":
        from gsm_toolkit.firmware.pac import PacFile

        pac = PacFile(pac_path)
        f1 = pac.find("FDL") or pac.find("FDL1")
        f2 = pac.find("FDL2")
        if not f1 or not f2:
            raise ValueError("PAC nie zawiera FDL1/FDL2")
        p1, p2 = pac.extract(f1, workdir), pac.extract(f2, workdir)
        return cls(p1, f1.addresses[0] if f1.addresses else 0x5000, p2, f2.addresses[0] if f2.addresses else 0x9EFFFE00)

    def build(self, *commands: str) -> list[str]:
        base = TOOLS["spd_dump"].require() + ["--wait", str(self.wait)]
        if self.fdl1 and self.fdl2:
            base += ["fdl", str(self.fdl1), hex(self.fdl1_addr), "fdl", str(self.fdl2), hex(self.fdl2_addr), "exec"]
        return base + list(commands)

    def _run(self, *commands: str, ctx: OpContext | None = None) -> str:
        return run(self.build(*commands), timeout=None, on_line=ctx.log if ctx else None, cancel=ctx.cancel if ctx else None)

    def device_info(self, ctx: OpContext | None = None) -> str:
        return self._run("partition_list", "partitions.xml", ctx=ctx)

    def read_partition(self, name: str, out: Path, ctx: OpContext) -> str:
        return self._run("read_part", name, "0", "0", str(out), ctx=ctx)

    def backup_partition(self, name: str, ctx: OpContext) -> Path:
        out = backup_path(ctx.device_serial, name)
        self.read_partition(name, out, ctx)
        write_backup_meta(out, ctx.device_serial, "unisoc-partition", {"partition": name})
        return out

    def write_partition(self, name: str, image: Path, ctx: OpContext) -> str:
        check_partition_write(name)
        if ctx.auto_backup and not ctx.dry_run:
            ctx.step(f"Automatyczna kopia {name}: {self.backup_partition(name, ctx)}")
        if not ctx.guard(f"Unisoc zapis partycji {name} z {image.name}"):
            return "dry-run"
        return self._run("write_part", name, str(image), ctx=ctx)

    def flash_pac(self, pac_path: Path, workdir: Path, ctx: OpContext, only: list[str] | None = None) -> list[str]:
        from gsm_toolkit.firmware.pac import PacFile

        pac = PacFile(pac_path)
        done = []
        for e in pac.entries:
            if not e.file_name or e.size == 0 or e.file_id.upper().startswith("FDL") or e.file_id.upper() in ("NV", "PHASECHECK"):
                continue
            part = e.file_id.lower()
            if only and part not in only:
                continue
            img = pac.extract(e, workdir)
            self.write_partition(part, img, ctx)
            done.append(part)
        return done

    def reset(self) -> str:
        return run(self.build("reset"), timeout=120)
