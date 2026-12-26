"""Porty szeregowe (COM / ttyUSB / ttyACM): lista, diagnostyka, otwarcie z kontrolą uprawnień."""
from __future__ import annotations

import glob
import os
import sys


def list_ports() -> list[dict]:
    try:
        from serial.tools import list_ports as lp  # type: ignore

        ports = [{"port": p.device, "opis": p.description, "vid": f"{p.vid:04x}" if p.vid else "",
                  "pid": f"{p.pid:04x}" if p.pid else "", "hwid": p.hwid} for p in lp.comports()]
    except ImportError:
        ports = [{"port": p, "opis": "", "vid": "", "pid": "", "hwid": ""}
                 for p in sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*"))]
    for p in ports:
        p["dostęp"] = _access(p["port"])
    return ports


def _access(port: str) -> str:
    if sys.platform.startswith("win"):
        return "?"
    if not os.path.exists(port):
        return "brak"
    return "RW" if os.access(port, os.R_OK | os.W_OK) else "brak uprawnień (dodaj użytkownika do grupy dialout)"


def find_port(vid: int, pid: int | None = None) -> str | None:
    for p in list_ports():
        if p["vid"] and int(p["vid"], 16) == vid and (pid is None or (p["pid"] and int(p["pid"], 16) == pid)):
            return p["port"]
    return None


def open_port(port: str, baudrate: int = 115200, timeout: float = 2.0):
    try:
        import serial  # type: ignore
    except ImportError as e:
        raise RuntimeError("Brak pyserial: pip install pyserial") from e
    return serial.Serial(port, baudrate=baudrate, timeout=timeout)


def com_diagnostics() -> dict:
    ports = list_ports()
    issues = [f"{p['port']}: {p['dostęp']}" for p in ports if p["dostęp"] not in ("RW", "?")]
    return {"porty": ports or ["Brak portów szeregowych"], "problemy": issues or ["Brak problemów z dostępem"]}
