"""Rejestr narzędzi zewnętrznych, wykrywanie obecności, instalator i uruchamianie procesów.

Każda operacja niskopoziomowa (Sahara/Firehose, BROM/DA, Odin, SPD) jest delegowana do
sprawdzonego narzędzia open-source. Gdy narzędzia brak, zgłaszamy ToolMissingError
z czytelnym komunikatem i poleceniem instalacji.
"""
from __future__ import annotations

import importlib.util
import os
import shlex
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Sequence

from gsm_toolkit.core import paths
from gsm_toolkit.core.logging_setup import get_logger

log = get_logger("tools")


class ToolMissingError(RuntimeError):
    def __init__(self, tool: "ExternalTool"):
        self.tool = tool
        super().__init__(
            f"Brak narzędzia '{tool.name}' ({tool.description}). Instalacja: {tool.install_hint()}"
        )


class CommandError(RuntimeError):
    def __init__(self, cmd: Sequence[str], code: int, output: str):
        self.cmd, self.code, self.output = list(cmd), code, output
        tail = "\n".join(output.strip().splitlines()[-15:])
        super().__init__(f"Polecenie zakończone kodem {code}: {' '.join(map(shlex.quote, cmd))}\n{tail}")


@dataclass
class ExternalTool:
    name: str
    description: str
    binaries: list[str] = field(default_factory=list)
    python_module: str = ""          # moduł uruchamiany przez `python -m`
    apt: str = ""
    pip: str = ""
    git: str = ""
    homepage: str = ""
    windows_hint: str = ""

    def find(self) -> list[str] | None:
        """Zwraca prefiks polecenia uruchamiającego narzędzie albo None."""
        for b in self.binaries:
            p = shutil.which(b) or _local_bin(b)
            if p:
                return [p]
        if self.python_module and importlib.util.find_spec(self.python_module.split(".")[0]) is not None:
            return [sys.executable, "-m", self.python_module]
        return None

    def available(self) -> bool:
        return self.find() is not None

    def require(self) -> list[str]:
        cmd = self.find()
        if not cmd:
            raise ToolMissingError(self)
        return cmd

    def install_hint(self) -> str:
        hints = []
        if self.apt:
            hints.append(f"sudo apt install {self.apt}")
        if self.pip:
            hints.append(f"pip install {self.pip}")
        if self.git:
            hints.append(f"git clone {self.git}")
        if sys.platform.startswith("win") and self.windows_hint:
            hints.insert(0, self.windows_hint)
        return " | ".join(hints) or self.homepage


def _local_bin(name: str) -> str | None:
    cand = paths.tools_dir() / "bin" / name
    return str(cand) if cand.exists() and os.access(cand, os.X_OK) else None


TOOLS: dict[str, ExternalTool] = {t.name: t for t in [
    ExternalTool("adb", "Android Debug Bridge", ["adb"], apt="adb", homepage="https://developer.android.com/tools/releases/platform-tools",
                 windows_hint="Pobierz platform-tools od Google i dodaj do PATH"),
    ExternalTool("fastboot", "Fastboot / fastbootd", ["fastboot"], apt="fastboot"),
    ExternalTool("lsusb", "Lista urządzeń USB", ["lsusb"], apt="usbutils"),
    ExternalTool("heimdall", "Samsung Odin/Download protocol (open-source)", ["heimdall"], apt="heimdall-flash",
                 homepage="https://git.sr.ht/~grimler/Heimdall"),
    ExternalTool("odin4", "Samsung odin4 (Linux CLI)", ["odin4"], homepage="https://xdaforums.com/t/official-samsung-odin-v4-1-2-1-dc05e3ea-for-linux.4453423/"),
    ExternalTool("edl", "Qualcomm Sahara/Firehose (bkerler/edl)", ["edl", "edl.py"], python_module="edlclient.edl",
                 pip="git+https://github.com/bkerler/edl", git="https://github.com/bkerler/edl"),
    ExternalTool("mtkclient", "MediaTek BROM/Preloader/DA (bkerler/mtkclient)", ["mtk", "mtk.py"], python_module="mtkclient.mtk",
                 pip="git+https://github.com/bkerler/mtkclient", git="https://github.com/bkerler/mtkclient"),
    ExternalTool("spd_dump", "Unisoc/Spreadtrum download protocol (spreadtrum_flash)", ["spd_dump"],
                 git="https://github.com/ilyakurdyukov/spreadtrum_flash"),
    ExternalTool("qcdm", "Qualcomm DIAG/QCDM (ModemManager libqcdm tool)", ["qcdm"], apt="modemmanager"),
    ExternalTool("debugfs", "Edycja/przeglądanie EXT4 (e2fsprogs)", ["debugfs"], apt="e2fsprogs"),
    ExternalTool("e2fsck", "Sprawdzanie EXT4 (e2fsprogs)", ["e2fsck"], apt="e2fsprogs"),
    ExternalTool("simg2img", "Konwersja sparse→raw (android-sdk-libsparse-utils)", ["simg2img"], apt="android-sdk-libsparse-utils"),
    ExternalTool("lz4", "Kompresja LZ4", ["lz4"], apt="lz4"),
    ExternalTool("samloader", "Pobieranie firmware Samsung FUS", ["samloader"], python_module="samloader",
                 pip="git+https://github.com/martinetd/samloader"),
    ExternalTool("oppo_decrypt", "Deszyfrowanie OFP/OZIP (bkerler/oppo_decrypt)", ["ofp_qc_decrypt.py", "ofp_mtk_decrypt.py"],
                 git="https://github.com/bkerler/oppo_decrypt"),
    ExternalTool("flashrom", "Programator SPI/NOR Flash", ["flashrom"], apt="flashrom"),
    ExternalTool("ch341eeprom", "Programator EEPROM CH341A", ["ch341eeprom"], git="https://github.com/command-tab/ch341eeprom"),
    ExternalTool("i2c-tools", "Odczyt EEPROM przez I2C", ["i2cdump"], apt="i2c-tools"),
    ExternalTool("jmtpfs", "Montowanie MTP (FUSE)", ["jmtpfs", "go-mtpfs"], apt="jmtpfs"),
    ExternalTool("mtp-detect", "Diagnostyka MTP (libmtp)", ["mtp-detect"], apt="mtp-tools"),
    ExternalTool("gphoto2", "Obsługa PTP", ["gphoto2"], apt="gphoto2"),
    ExternalTool("pkexec", "Podnoszenie uprawnień (polkit)", ["pkexec"], apt="pkexec"),
    ExternalTool("kdztools", "Ekstrakcja LG KDZ/DZ (kdztools)", ["unkdz", "undz"], git="https://github.com/steadfasterX/kdztools"),
]}


def tool_status() -> list[dict]:
    return [{"narzędzie": t.name, "opis": t.description, "dostępne": t.available(),
             "ścieżka": " ".join(t.find() or []), "instalacja": t.install_hint()} for t in TOOLS.values()]


class CancelToken:
    def __init__(self):
        self._ev = threading.Event()

    def cancel(self) -> None:
        self._ev.set()

    @property
    def cancelled(self) -> bool:
        return self._ev.is_set()


def run(cmd: Sequence[str], timeout: float | None = 120, on_line: Callable[[str], None] | None = None,
        check: bool = True, cancel: CancelToken | None = None, input_data: bytes | None = None,
        env: dict | None = None, cwd: str | Path | None = None) -> str:
    """Uruchamia polecenie, strumieniuje wyjście linia po linii, wspiera anulowanie."""
    cmd = [str(c) for c in cmd]
    log.debug("run: %s", " ".join(map(shlex.quote, cmd)))
    if on_line is None and cancel is None:
        try:
            cp = subprocess.run(cmd, input=input_data, capture_output=True, timeout=timeout, env=env, cwd=cwd)
        except FileNotFoundError as e:
            raise CommandError(cmd, 127, str(e)) from e
        except subprocess.TimeoutExpired as e:
            raise CommandError(cmd, -1, f"Przekroczono limit czasu {timeout}s") from e
        out = (cp.stdout or b"").decode("utf-8", "replace") + (cp.stderr or b"").decode("utf-8", "replace")
        if check and cp.returncode != 0:
            raise CommandError(cmd, cp.returncode, out)
        return out
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                stdin=subprocess.PIPE if input_data else None, env=env, cwd=cwd)
    except FileNotFoundError as e:
        raise CommandError(cmd, 127, str(e)) from e
    if input_data:
        proc.stdin.write(input_data)  # type: ignore[union-attr]
        proc.stdin.close()  # type: ignore[union-attr]
    lines: list[str] = []
    timer = threading.Timer(timeout, proc.kill) if timeout else None
    if timer:
        timer.start()
    try:
        assert proc.stdout is not None
        buf = b""
        while True:
            if cancel and cancel.cancelled:
                proc.kill()
                raise CommandError(cmd, -2, "Anulowano przez użytkownika")
            chunk = proc.stdout.read1(4096) if hasattr(proc.stdout, "read1") else proc.stdout.readline()
            if not chunk:
                break
            buf += chunk
            # \r obsługuje paski postępu narzędzi (edl/mtkclient)
            parts = buf.replace(b"\r", b"\n").split(b"\n")
            buf = parts.pop()
            for p in parts:
                s = p.decode("utf-8", "replace").rstrip()
                if s:
                    lines.append(s)
                    if on_line:
                        on_line(s)
        if buf.strip():
            s = buf.decode("utf-8", "replace").rstrip()
            lines.append(s)
            if on_line:
                on_line(s)
        code = proc.wait()
    finally:
        if timer:
            timer.cancel()
    out = "\n".join(lines)
    if check and code != 0:
        raise CommandError(cmd, code, out)
    return out


def install_python_tool(name: str, on_line: Callable[[str], None] | None = None) -> str:
    """Instalator zależności: pip install dla narzędzi Pythonowych (edl, mtkclient, samloader)."""
    tool = TOOLS[name]
    if not tool.pip:
        raise RuntimeError(f"Narzędzie {name} nie ma instalatora pip. Ręcznie: {tool.install_hint()}")
    return run([sys.executable, "-m", "pip", "install", "--user", tool.pip], timeout=1800, on_line=on_line)


def apt_install_command(names: list[str]) -> list[str]:
    pkgs = sorted({TOOLS[n].apt for n in names if n in TOOLS and TOOLS[n].apt})
    return ["pkexec", "apt-get", "install", "-y", *pkgs] if pkgs else []
