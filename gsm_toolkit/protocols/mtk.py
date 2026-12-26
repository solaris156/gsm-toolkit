"""MediaTek BROM / Preloader / DA / META — integracja z bkerler/mtkclient + handshake META (pyserial).

Wymaga sprzętu — NIETESTOWANE na telefonie.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from gsm_toolkit.core.safety import (OpContext, backup_path, check_partition_write, check_same_device,
                                     read_backup_meta, write_backup_meta)
from gsm_toolkit.core.tools import TOOLS, run
from gsm_toolkit.platforms.mediatek import chipset_from_hwcode

NV_PARTITIONS = {"nvram": ["nvram"], "nvdata": ["nvdata"], "nvcfg": ["nvcfg"], "protect": ["protect1", "protect2"]}
MTK_ERRORS = {
    "Handshake failed": "Handshake BROM nieudany — ponownie wejdź w BROM (Vol+/Vol- przy podłączaniu) w ciągu kilku sekund.",
    "Preloader": "Urządzenie w Preloader zamiast BROM — mtkclient spróbuje crash do BROM; czasem wymagany punkt testowy.",
    "Access denied": "Brak uprawnień libusb — reguły udev MediaTek oraz wyłączony ModemManager.",
    "SLA": "Włączone SLA/DAA (autoryzacja serwisowa) — wymaga obsługiwanego exploita mtkclient lub autoryzacji producenta.",
    "DA": "Błąd Download Agent — niezgodny DA, spróbuj innego pliku DA (--loader).",
    "Status: Waiting": "Oczekiwanie na urządzenie — podłącz telefon w trybie BROM/Preloader.",
}


def parse_mtk_output(text: str) -> dict:
    info: dict = {}
    for k, p in {"hw_code": r"HW code:\s*(0x[0-9a-fA-F]+)", "hw_sub_code": r"HW subcode:\s*(0x[0-9a-fA-F]+)",
                 "hw_ver": r"HW Ver:\s*(0x[0-9a-fA-F]+)", "sw_ver": r"SW Ver:\s*(0x[0-9a-fA-F]+)",
                 "cpu": r"CPU:\s*([^\n]+)", "target_config": r"Target config:\s*(0x[0-9a-fA-F]+)",
                 "sbc": r"SBC enabled:\s*(\w+)", "sla": r"SLA enabled:\s*(\w+)", "daa": r"DAA enabled:\s*(\w+)",
                 "me_id": r"ME_ID:\s*([0-9A-Fa-f]+)", "soc_id": r"SOC_ID:\s*([0-9A-Fa-f]+)",
                 "emmc": r"(EMMC[^\n]*)", "ufs": r"(UFS[^\n]*)"}.items():
        m = re.search(p, text)
        if m:
            info[k] = m.group(1).strip()
    if "hw_code" in info:
        info["chipset"] = chipset_from_hwcode(int(info["hw_code"], 16))
    info["błędy"] = [h for k, h in MTK_ERRORS.items() if k.lower() in text.lower() and ("error" in text.lower() or "fail" in text.lower())]
    return info


class MtkClient:
    def __init__(self, da_loader: str | Path | None = None):
        self.loader = str(da_loader) if da_loader else ""

    def _cmd(self, *args: str) -> list[str]:
        return TOOLS["mtkclient"].require() + list(args) + ([f"--loader={self.loader}"] if self.loader else [])

    def build(self, *args: str) -> list[str]:
        return self._cmd(*args)

    def _run(self, *args: str, ctx: OpContext | None = None, timeout: float | None = None) -> str:
        return run(self._cmd(*args), timeout=timeout, on_line=ctx.log if ctx else None, cancel=ctx.cancel if ctx else None)

    def target_config(self, ctx: OpContext | None = None) -> dict:
        return parse_mtk_output(self._run("gettargetconfig", ctx=ctx, timeout=300))

    def printgpt(self, ctx: OpContext | None = None) -> str:
        return self._run("printgpt", ctx=ctx, timeout=300)

    def read_partition(self, name: str, out: Path, ctx: OpContext) -> str:
        return self._run("r", name, str(out), ctx=ctx)

    def write_partition(self, name: str, image: Path, ctx: OpContext) -> str:
        check_partition_write(name)
        if ctx.auto_backup and not ctx.dry_run:
            bp = backup_path(ctx.device_serial, f"{name}_przed_zapisem")
            self.read_partition(name, bp, ctx)
            write_backup_meta(bp, ctx.device_serial, "mtk-partition", {"partition": name})
            ctx.step(f"Automatyczna kopia {name}: {bp}")
        if not ctx.guard(f"MTK zapis partycji {name} z {image.name}"):
            return "dry-run"
        return self._run("w", name, str(image), ctx=ctx)

    def read_full(self, out: Path, ctx: OpContext) -> str:
        return self._run("rf", str(out), ctx=ctx)

    def read_rpmb(self, out: Path, ctx: OpContext) -> str:
        return self._run("da", "rpmb", "r", str(out), ctx=ctx)

    def backup_nv(self, kind: str, outdir: Path, ctx: OpContext) -> list[Path]:
        """Kopia NVRAM/NVDATA (partycje nvram, nvdata, nvcfg, protect1/2)."""
        outdir.mkdir(parents=True, exist_ok=True)
        files = []
        for part in NV_PARTITIONS[kind]:
            p = outdir / f"{part}.bin"
            self.read_partition(part, p, ctx)
            write_backup_meta(p, ctx.device_serial, f"mtk-{kind}", {"partition": part})
            files.append(p)
        return files

    def restore_nv(self, kind: str, files: list[Path], ctx: OpContext) -> None:
        for f in files:
            check_same_device(read_backup_meta(f), ctx.device_serial)
        for f in files:
            part = f.stem
            if part not in NV_PARTITIONS[kind]:
                raise ValueError(f"Plik {f.name} nie odpowiada partycji {kind}")
            self.write_partition(part, f, ctx)

    def flash_scatter(self, scatter: Path, ctx: OpContext, only: list[str] | None = None) -> list[str]:
        """Flash partycji z pliku scatter przez mtkclient (partycja po partycji)."""
        from gsm_toolkit.firmware.scatter import parse_scatter

        done = []
        for p in parse_scatter(scatter):
            if not p.is_download or not p.file_name or p.file_name == "NONE":
                continue
            if only and p.name not in only:
                continue
            img = scatter.parent / p.file_name
            if not img.exists():
                ctx.step(f"Pominięto {p.name}: brak pliku {p.file_name}")
                continue
            self.write_partition(p.name, img, ctx)
            done.append(p.name)
        return done

    def reset(self) -> str:
        return run(self._cmd("reset"), timeout=60)


def enter_meta_mode(port: str, mode: bytes = b"METAMETA", timeout: float = 10.0) -> bool:
    """Wejście w META/ATE przez Preloader: wysyła b'METAMETA' (lub b'FACTFACT'), oczekuje odpowiedzi odwróconej."""
    from gsm_toolkit.protocols.serial_ports import open_port

    expected = mode[4:][::-1] + mode[:4][::-1] if mode == b"FACTFACT" else b"ATEMATEM"
    ser = open_port(port, 115200, 0.2)
    try:
        deadline = time.time() + timeout
        buf = b""
        while time.time() < deadline:
            ser.write(mode)
            buf = (buf + ser.read(64))[-64:]
            if expected in buf or b"READY" in buf:
                return True
        return False
    finally:
        ser.close()


def analyze_rpmb(path: Path) -> dict:
    """Analiza zrzutu RPMB: rozmiar, liczba niepustych bloków 256B (dane RPMB są szyfrowane/autoryzowane)."""
    data = Path(path).read_bytes()
    blocks = [data[i:i + 256] for i in range(0, len(data), 256)]
    used = [i for i, b in enumerate(blocks) if b.strip(b"\x00") and b.strip(b"\xff")]
    return {"rozmiar": len(data), "bloków_256B": len(blocks), "niepustych": len(used),
            "pierwsze_niepuste": used[:16], "uwaga": "Zawartość RPMB jest chroniona kluczem — analiza statystyczna."}
