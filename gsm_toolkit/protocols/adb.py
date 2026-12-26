"""Klient ADB (opakowanie binarki `adb`) z obsługą wielu urządzeń."""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from gsm_toolkit.core.config import get_config
from gsm_toolkit.core.tools import TOOLS, CancelToken, CommandError, run

REBOOT_TARGETS = {
    "system": [], "recovery": ["recovery"], "bootloader": ["bootloader"], "fastboot": ["fastboot"],
    "sideload": ["sideload"], "sideload-auto-reboot": ["sideload-auto-reboot"],
    "download": ["download"], "edl": ["edl"],
}


@dataclass
class AdbDevice:
    serial: str
    state: str
    product: str = ""
    model: str = ""
    device: str = ""
    transport_id: str = ""
    usb: str = ""


def parse_devices(text: str) -> list[AdbDevice]:
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(("List of devices", "*")):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        dev = AdbDevice(parts[0], parts[1])
        for kv in parts[2:]:
            if ":" in kv:
                k, v = kv.split(":", 1)
                if k == "transport_id":
                    dev.transport_id = v
                elif hasattr(dev, k):
                    setattr(dev, k, v)
        out.append(dev)
    return out


def parse_getprop(text: str) -> dict[str, str]:
    props = {}
    for m in re.finditer(r"^\[([^\]]+)\]: \[(.*?)\]\s*$", text, re.M):
        props[m.group(1)] = m.group(2)
    return props


class Adb:
    def __init__(self, serial: str | None = None, binary: str | None = None):
        self.serial = serial
        self._bin = binary

    @property
    def binary(self) -> list[str]:
        if self._bin:
            return [self._bin]
        cfg = get_config().get("adb_path", "adb")
        if cfg and cfg != "adb" and Path(cfg).exists():
            return [cfg]
        return TOOLS["adb"].require()

    def _cmd(self, *args: str) -> list[str]:
        base = self.binary
        if self.serial:
            base = base + ["-s", self.serial]
        return base + list(args)

    def raw(self, *args: str, timeout: float | None = 60, on_line: Callable[[str], None] | None = None,
            check: bool = True, cancel: CancelToken | None = None) -> str:
        return run(self._cmd(*args), timeout=timeout, on_line=on_line, check=check, cancel=cancel)

    # --- urządzenia -------------------------------------------------------
    def devices(self) -> list[AdbDevice]:
        return parse_devices(run(self.binary + ["devices", "-l"], timeout=15))

    def state(self) -> str:
        try:
            return self.raw("get-state", timeout=10).strip()
        except CommandError as e:
            return "unauthorized" if "unauthorized" in e.output else "offline"

    def connect(self, host: str) -> str:
        return run(self.binary + ["connect", host], timeout=20)

    def kill_server(self) -> str:
        return run(self.binary + ["kill-server"], timeout=15, check=False)

    def start_server(self) -> str:
        return run(self.binary + ["start-server"], timeout=30, check=False)

    # --- powłoka ----------------------------------------------------------
    def shell(self, command: str, timeout: float | None = 60, check: bool = False,
              on_line: Callable[[str], None] | None = None) -> str:
        return self.raw("shell", command, timeout=timeout, check=check, on_line=on_line).strip()

    def getprop(self, key: str | None = None) -> dict[str, str] | str:
        if key:
            return self.shell(f"getprop {shlex.quote(key)}")
        return parse_getprop(self.shell("getprop", timeout=30))

    def is_root(self) -> dict:
        uid = self.shell("id -u")
        su = self.shell("command -v su || which su")
        su_ok = ""
        if su:
            su_ok = self.shell("su -c id -u", timeout=15)
        return {"adb_root": uid.strip() == "0", "su_binary": su or "", "su_works": su_ok.strip() == "0",
                "magisk": bool(self.shell("command -v magisk")) or "com.topjohnwu.magisk" in self.shell("pm list packages magisk")}

    def root_shell(self, command: str, timeout: float | None = 120) -> str:
        """Polecenie z uprawnieniami root (adb root lub su). Rzuca wyjątek, gdy brak roota."""
        if self.shell("id -u").strip() == "0":
            return self.shell(command, timeout=timeout)
        out = self.raw("shell", f"su -c {shlex.quote(command)}", timeout=timeout, check=False)
        if "not found" in out and "su" in out:
            raise PermissionError("Operacja wymaga roota (adb root lub su)")
        return out.strip()

    # --- pliki ------------------------------------------------------------
    def push(self, local: str | Path, remote: str, on_line=None) -> str:
        return self.raw("push", str(local), remote, timeout=None, on_line=on_line)

    def pull(self, remote: str, local: str | Path, on_line=None) -> str:
        return self.raw("pull", remote, str(local), timeout=None, on_line=on_line)

    # --- tryby -------------------------------------------------------------
    def reboot(self, target: str = "system") -> str:
        if target not in REBOOT_TARGETS:
            raise ValueError(f"Nieznany tryb restartu: {target}")
        return self.raw("reboot", *REBOOT_TARGETS[target], timeout=30, check=False)

    def sideload(self, zip_path: str | Path, on_line=None, cancel: CancelToken | None = None) -> str:
        return self.raw("sideload", str(zip_path), timeout=None, on_line=on_line, cancel=cancel)

    # --- aplikacje ---------------------------------------------------------
    def install(self, apk: str | Path, replace: bool = True, grant: bool = False, downgrade: bool = False,
                on_line=None) -> str:
        args = ["install"] + (["-r"] if replace else []) + (["-g"] if grant else []) + (["-d"] if downgrade else [])
        return self.raw(*args, str(apk), timeout=600, on_line=on_line)

    def install_multiple(self, apks: list[str | Path], grant: bool = False, on_line=None) -> str:
        args = ["install-multiple", "-r"] + (["-g"] if grant else [])
        return self.raw(*args, *map(str, apks), timeout=900, on_line=on_line)

    def logcat(self, lines: int = 2000, buffer: str = "main", filterspec: str = "") -> str:
        args = ["logcat", "-d", "-b", buffer, "-t", str(lines)]
        if filterspec:
            args += filterspec.split()
        return self.raw(*args, timeout=60, check=False)
