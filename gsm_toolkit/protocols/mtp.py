"""MTP / PTP — wykrywanie przez USB oraz integracja z mtp-tools/jmtpfs/gphoto2 i gio (GVfs)."""
from __future__ import annotations

import shutil
from pathlib import Path

from gsm_toolkit.core.tools import TOOLS, CommandError, run
from gsm_toolkit.protocols import usb_detect


def detect() -> dict:
    devs = [d.to_dict() for d in usb_detect.scan() if any(c == 0x06 for c, _, _ in d.interfaces) or "mtp" in d.mode or "ptp" in d.mode]
    res: dict = {"urządzenia_usb": devs}
    if TOOLS["mtp-detect"].available():
        try:
            res["mtp-detect"] = run(TOOLS["mtp-detect"].require(), timeout=30, check=False)[-3000:]
        except CommandError as e:
            res["mtp-detect"] = str(e)
    if shutil.which("gio"):
        res["gio"] = run(["gio", "mount", "-li"], timeout=10, check=False)[-3000:]
    return res


def mount(mountpoint: Path) -> str:
    mountpoint.mkdir(parents=True, exist_ok=True)
    return run(TOOLS["jmtpfs"].require() + [str(mountpoint)], timeout=60)


def unmount(mountpoint: Path) -> str:
    return run(["fusermount", "-u", str(mountpoint)], timeout=30, check=False)


def ptp_list() -> str:
    return run(TOOLS["gphoto2"].require() + ["--auto-detect", "--list-files"], timeout=120, check=False)


def ptp_download_all(outdir: Path) -> str:
    outdir.mkdir(parents=True, exist_ok=True)
    return run(TOOLS["gphoto2"].require() + ["--get-all-files", "--skip-existing"], timeout=None, cwd=outdir)
