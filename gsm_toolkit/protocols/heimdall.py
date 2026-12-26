"""Samsung Download Mode (protokół Odin) — integracja z heimdall oraz odin4.

Wymaga sprzętu — NIETESTOWANE na telefonie.
"""
from __future__ import annotations

import tarfile
from pathlib import Path

from gsm_toolkit.core.safety import OpContext, check_partition_write
from gsm_toolkit.core.tools import TOOLS, run


def detect() -> dict:
    cmd = TOOLS["heimdall"].find()
    if not cmd:
        return {"heimdall": False, "komunikat": TOOLS["heimdall"].install_hint()}
    out = run(cmd + ["detect"], timeout=20, check=False)
    return {"heimdall": True, "wykryto": "Device detected" in out, "wyjście": out}


def download_pit(out: Path, ctx: OpContext | None = None) -> Path:
    run(TOOLS["heimdall"].require() + ["download-pit", "--output", str(out), "--no-reboot"], timeout=120,
        on_line=ctx.log if ctx else None)
    return out


def print_pit() -> str:
    return run(TOOLS["heimdall"].require() + ["print-pit", "--no-reboot"], timeout=120)


def reboot_from_download() -> str:
    """Zamyka sesję i restartuje (heimdall restartuje urządzenie po operacji bez --no-reboot)."""
    return run(TOOLS["heimdall"].require() + ["print-pit"], timeout=120, check=False)


def heimdall_flash(mapping: dict[str, Path], ctx: OpContext, repartition_pit: Path | None = None) -> str:
    """mapping: nazwa partycji PIT (np. BOOT, RECOVERY, SYSTEM) -> plik obrazu (rozpakowany z tar.md5)."""
    for part in mapping:
        check_partition_write(part)
    args = TOOLS["heimdall"].require() + ["flash"]
    if repartition_pit:
        args += ["--repartition", "--pit", str(repartition_pit)]
    for part, img in mapping.items():
        args += [f"--{part}", str(img)]
    if not ctx.guard("heimdall flash " + ", ".join(f"{k}={Path(v).name}" for k, v in mapping.items())):
        return "dry-run"
    return run(args, timeout=None, on_line=ctx.log, cancel=ctx.cancel)


def odin4_list() -> str:
    return run(TOOLS["odin4"].require() + ["-l"], timeout=20, check=False)


def odin4_flash(files: dict[str, Path], ctx: OpContext, device: str = "") -> str:
    """files: klucze BL/AP/CP/CSC/USERDATA -> pliki .tar.md5. Używa oficjalnego odin4 (Linux)."""
    flags = {"BL": "-b", "AP": "-a", "CP": "-c", "CSC": "-s", "USERDATA": "-u"}
    args = TOOLS["odin4"].require()
    for k, f in files.items():
        args += [flags[k.upper()], str(f)]
    if device:
        args += ["-d", device]
    if "USERDATA" in {k.upper() for k in files}:
        ctx.step("UWAGA: USERDATA/CSC (nie HOME_CSC) usuwa dane użytkownika.")
    if not ctx.guard("odin4 flash " + ", ".join(f"{k}={Path(v).name}" for k, v in files.items())):
        return "dry-run"
    return run(args, timeout=None, on_line=ctx.log, cancel=ctx.cancel)


def odin_package_to_heimdall(tar_paths: list[Path], pit_entries: list, workdir: Path) -> dict[str, Path]:
    """Rozpakowuje pliki Odin (.tar/.tar.md5, z obrazami .lz4) i mapuje na nazwy partycji PIT."""
    from gsm_toolkit.firmware.lz4util import decompress_file

    by_file = {e.flash_filename.lower(): e.partition_name for e in pit_entries if e.flash_filename}
    mapping: dict[str, Path] = {}
    workdir.mkdir(parents=True, exist_ok=True)
    for tp in tar_paths:
        with tarfile.open(tp) as tf:
            for m in tf.getmembers():
                if not m.isfile():
                    continue
                name = Path(m.name).name
                tf.extract(m, workdir, filter="data") if hasattr(tarfile, "data_filter") else tf.extract(m, workdir)
                p = workdir / m.name
                if name.endswith(".lz4"):
                    p = decompress_file(p, p.with_suffix(""))
                    name = p.name
                part = by_file.get(name.lower())
                if part:
                    mapping[part] = p
    return mapping
