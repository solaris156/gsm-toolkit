"""Qualcomm EDL (Sahara/Firehose) — integracja z bkerler/edl.

Protokół Sahara/Firehose realizuje narzędzie edl; tu: budowa poleceń, parsowanie wyjścia,
walidacja programmera (loadera), diagnostyka błędów. Wymaga sprzętu — NIETESTOWANE na telefonie.
"""
from __future__ import annotations

import re
import struct
from pathlib import Path

from gsm_toolkit.core.safety import OpContext, check_partition_write
from gsm_toolkit.core.tools import TOOLS, run
from gsm_toolkit.platforms.qualcomm import chipset_from_hwid

SAHARA_HELLO = 0x01
EDL_ERRORS = {
    "sahara": "Błąd handshake Sahara — urządzenie mogło już przyjąć loader. Odłącz/podłącz (reset EDL) i spróbuj ponownie.",
    "Couldn't find device": "Brak urządzenia 9008 — sprawdź reguły udev, kabel i czy ModemManager nie przejął portu.",
    "Access denied": "Brak uprawnień USB — zainstaluj reguły udev (Sterowniki i środowisko) lub uruchom z grupą plugdev.",
    "Couldn't detect the loader": "Nie znaleziono pasującego programmera dla HWID/PK hash — wskaż plik ręcznie.",
    "Firehose": "Błąd Firehose — niezgodny programmer, zły typ pamięci (--memory=ufs/emmc) lub uszkodzony loader.",
    "Timeout": "Przekroczony czas — urządzenie wyszło z EDL (po ~60 s bez komunikacji). Wejdź ponownie w EDL.",
    "Auth": "Programmer wymaga autoryzacji producenta (konto serwisowe) — nieobsługiwane przez GSM Toolkit.",
}


def parse_sahara_hello(pkt: bytes) -> dict:
    """Parsuje pakiet Sahara HELLO (cmd=1): wersja, minimalna wersja, max długość pakietu, tryb."""
    if len(pkt) < 0x30:
        raise ValueError("Pakiet Sahara HELLO za krótki")
    cmd, length, ver, ver_min, max_len, mode = struct.unpack_from("<6I", pkt, 0)
    if cmd != SAHARA_HELLO:
        raise ValueError(f"To nie jest pakiet HELLO (cmd={cmd})")
    return {"cmd": cmd, "length": length, "version": ver, "version_min": ver_min, "max_cmd_len": max_len,
            "mode": {0: "image_tx_pending", 1: "image_tx_complete", 2: "memory_debug", 3: "command"}.get(mode, mode)}


def parse_edl_output(text: str) -> dict:
    info: dict = {}
    pats = {"hwid": r"HWID:\s*(0x[0-9a-fA-F]+)", "cpu": r"CPU detected:\s*\"?([^\"\n]+)",
            "pk_hash": r"PK_HASH:\s*(0x[0-9a-fA-F]+)", "serial": r"Serial:\s*(0x[0-9a-fA-F]+)",
            "msm_id": r"MSM_ID:\s*(0x[0-9a-fA-F]+)", "oem_id": r"OEM_ID:\s*(0x[0-9a-fA-F]+)",
            "model_id": r"MODEL_ID:\s*(0x[0-9a-fA-F]+)", "memory": r"(?:TargetName|MemoryName)[=:]\s*(\w+)",
            "sector_size": r"SECTOR_SIZE_IN_BYTES[=:]\s*\"?(\d+)"}
    for k, p in pats.items():
        m = re.search(p, text)
        if m:
            info[k] = m.group(1).strip()
    if "hwid" in info:
        info["chipset"] = chipset_from_hwid(info["hwid"])
    info["błędy"] = diagnose_edl_errors(text)
    return info


def diagnose_edl_errors(text: str) -> list[str]:
    return [hint for key, hint in EDL_ERRORS.items() if key.lower() in text.lower() and
            ("error" in text.lower() or "fail" in text.lower() or "couldn" in text.lower() or key == "Access denied")]


def validate_programmer(path: Path, hwid: str = "", pk_hash: str = "") -> dict:
    """Weryfikacja zgodności loadera: ELF/MBN, architektura, HWID/PK hash w nazwie (konwencja bkerler/Loaders)."""
    data = Path(path).read_bytes()[:0x1000]
    res: dict = {"plik": Path(path).name, "rozmiar": Path(path).stat().st_size}
    if data[:4] == b"\x7fELF":
        res["format"] = "ELF " + ("64-bit" if data[4] == 2 else "32-bit")
        machine = struct.unpack_from("<H", data, 18)[0]
        res["architektura"] = {0x28: "ARM", 0xB7: "AArch64", 0xA4: "Hexagon"}.get(machine, hex(machine))
    elif struct.unpack_from("<I", data, 4)[0] in (3, 5) if len(data) > 8 else False:
        res["format"] = "MBN (stary nagłówek)"
    else:
        res["format"] = "nieznany"
    name = Path(path).name.lower()
    m = re.match(r"([0-9a-f]{16})_([0-9a-f]{16})_", name)
    if m:
        res["hwid_w_nazwie"], res["pkhash_w_nazwie"] = m.group(1), m.group(2)
        res["chipset"] = chipset_from_hwid("0x" + m.group(1))
    checks = []
    if hwid and m:
        checks.append(("HWID", m.group(1).lstrip("0") == hwid.lower().replace("0x", "").lstrip("0")))
    if pk_hash and m:
        checks.append(("PK hash (prefiks)", pk_hash.lower().replace("0x", "").startswith(m.group(2))))
    res["zgodność"] = {k: ("OK" if v else "NIEZGODNY") for k, v in checks} or "brak danych urządzenia do porównania"
    res["ok"] = res["format"] != "nieznany" and all(v for _, v in checks)
    return res


class EdlTool:
    def __init__(self, loader: str | Path | None = None, memory: str = ""):
        self.loader = str(loader) if loader else ""
        self.memory = memory  # emmc | ufs | nand | spinor

    def _cmd(self, *args: str) -> list[str]:
        base = TOOLS["edl"].require()
        opts = ([f"--loader={self.loader}"] if self.loader else []) + ([f"--memory={self.memory}"] if self.memory else [])
        return base + list(args) + opts

    def build(self, *args: str) -> list[str]:
        return self._cmd(*args)

    def _run(self, *args: str, ctx: OpContext | None = None, timeout: float | None = None) -> str:
        return run(self._cmd(*args), timeout=timeout, on_line=ctx.log if ctx else None,
                   cancel=ctx.cancel if ctx else None)

    def info(self, ctx: OpContext | None = None) -> dict:
        out = self._run("printgpt", ctx=ctx, timeout=180)
        return {**parse_edl_output(out), "gpt": out}

    def storage_info(self, ctx: OpContext | None = None) -> str:
        return self._run("getstorageinfo", ctx=ctx, timeout=120)

    def read_partition(self, name: str, out: Path, ctx: OpContext) -> str:
        return self._run("r", name, str(out), ctx=ctx)

    def write_partition(self, name: str, image: Path, ctx: OpContext) -> str:
        check_partition_write(name)
        if ctx.auto_backup and not ctx.dry_run:
            from gsm_toolkit.core.safety import backup_path, write_backup_meta
            bp = backup_path(ctx.device_serial, f"{name}_przed_zapisem")
            self.read_partition(name, bp, ctx)
            write_backup_meta(bp, ctx.device_serial, "edl-partition", {"partition": name})
            ctx.step(f"Automatyczna kopia {name}: {bp}")
        if not ctx.guard(f"EDL zapis partycji {name} z {image.name}"):
            return "dry-run"
        return self._run("w", name, str(image), ctx=ctx)

    def read_all(self, outdir: Path, ctx: OpContext) -> str:
        return self._run("rl", str(outdir), "--genxml", ctx=ctx)

    def read_full_flash(self, out: Path, ctx: OpContext) -> str:
        return self._run("rf", str(out), ctx=ctx)

    def flash_qfil(self, rawprogram: Path, patch: Path, imagedir: Path, ctx: OpContext) -> str:
        from gsm_toolkit.firmware.rawprogram import parse_rawprogram

        for e in parse_rawprogram(rawprogram):
            if e.filename:
                check_partition_write(e.label)
        if not ctx.guard(f"EDL qfil {rawprogram.name} + {patch.name}"):
            return "dry-run"
        return self._run("qfil", str(rawprogram), str(patch), str(imagedir), ctx=ctx)

    def reset(self) -> str:
        return run(self._cmd("reset"), timeout=60)
