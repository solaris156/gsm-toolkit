"""Linux: reguły udev, grupy plugdev/dialout, konflikty (ModemManager, qcserial/option/cdc_acm), biblioteki systemowe.

Instalacja (zapis do /etc) wymaga uprawnień administratora — wykonywana przez pkexec po potwierdzeniu.
"""
from __future__ import annotations

import grp
import os
import platform
import pwd
import shutil
from pathlib import Path

from gsm_toolkit.core.safety import OpContext
from gsm_toolkit.core.tools import TOOLS, run

RULES_PATH = Path("/etc/udev/rules.d/51-gsm-toolkit.rules")

VENDORS = {
    "ADB/Fastboot (Google)": ["18d1"], "Samsung": ["04e8"], "Qualcomm": ["05c6"], "MediaTek": ["0e8d"],
    "Unisoc/Spreadtrum": ["1782"], "Xiaomi": ["2717"], "Huawei": ["12d1"], "Motorola/Lenovo": ["22b8", "17ef"],
    "LG": ["1004"], "Sony": ["0fce"], "OnePlus": ["2a70"], "Oppo/Realme": ["22d9"], "Vivo": ["2d95"],
    "ZTE": ["19d2"], "HTC": ["0bb4"], "Nokia/HMD": ["2e04", "0421"], "Asus": ["0b05"], "Meizu": ["2a45"],
    "Tecno/Infinix (Transsion)": ["1d5c"], "CH341 programator": ["1a86"],
}
SYSTEM_PACKAGES = ["adb", "fastboot", "heimdall-flash", "usbutils", "e2fsprogs", "android-sdk-libsparse-utils", "lz4",
                   "libusb-1.0-0", "python3-venv", "python3-pip", "libxcb-cursor0", "flashrom", "i2c-tools",
                   "jmtpfs", "libmtp-runtime", "gphoto2", "git"]
CONFLICT_MODULES = {
    "qcserial": "Przejmuje port Qualcomm DIAG/EDL jako ttyUSB — może kolidować z edl (libusb). DIAG przez qcdm z niego korzysta.",
    "option": "Sterownik modemów GSM — może przejąć interfejsy telefonu jako ttyUSB.",
    "cdc_acm": "Porty ACM (MTK Preloader, Samsung Download) — wymagany dla META/Download; mtkclient korzysta z libusb.",
    "usb_wwan": "Warstwa modemów USB — zależność option/qcserial.",
    "qmi_wwan": "Interfejs danych QMI — zwykle niegroźny.",
}


def generate_udev_rules(group: str = "plugdev") -> str:
    lines = ["# GSM Toolkit — reguły udev dla urządzeń mobilnych (ADB/Fastboot/EDL/BROM/Download/Unisoc)",
             "# Zainstaluj: sudo cp 51-gsm-toolkit.rules /etc/udev/rules.d/ && sudo udevadm control --reload-rules && sudo udevadm trigger", ""]
    for name, vids in VENDORS.items():
        lines.append(f"# {name}")
        for v in vids:
            lines.append(f'SUBSYSTEM=="usb", ATTR{{idVendor}}=="{v}", MODE="0660", GROUP="{group}", TAG+="uaccess"')
    lines += ["", "# Tryby serwisowe — ModemManager ma ignorować te urządzenia",
              'ATTRS{idVendor}=="05c6", ATTRS{idProduct}=="9008", ENV{ID_MM_DEVICE_IGNORE}="1"',
              'ATTRS{idVendor}=="0e8d", ENV{ID_MM_DEVICE_IGNORE}="1"',
              'ATTRS{idVendor}=="1782", ENV{ID_MM_DEVICE_IGNORE}="1"',
              'ATTRS{idVendor}=="04e8", ATTRS{idProduct}=="685d", ENV{ID_MM_DEVICE_IGNORE}="1"',
              f'SUBSYSTEM=="tty", ATTRS{{idVendor}}=="0e8d", MODE="0660", GROUP="dialout"',
              f'SUBSYSTEM=="tty", ATTRS{{idVendor}}=="05c6", MODE="0660", GROUP="dialout"',
              f'SUBSYSTEM=="tty", ATTRS{{idVendor}}=="1782", MODE="0660", GROUP="dialout"', ""]
    return "\n".join(lines)


def current_groups(user: str | None = None) -> list[str]:
    user = user or pwd.getpwuid(os.getuid()).pw_name
    gids = os.getgrouplist(user, pwd.getpwnam(user).pw_gid)
    out = []
    for g in gids:
        try:
            out.append(grp.getgrgid(g).gr_name)
        except KeyError:
            pass
    return out


def modemmanager_status() -> dict:
    if not shutil.which("systemctl"):
        return {"aktywny": None, "uwaga": "brak systemctl"}
    out = run(["systemctl", "is-active", "ModemManager"], timeout=10, check=False).strip()
    enabled = run(["systemctl", "is-enabled", "ModemManager"], timeout=10, check=False).strip()
    return {"aktywny": out == "active", "stan": out, "autostart": enabled}


def loaded_modules() -> list[str]:
    try:
        return [l.split()[0] for l in Path("/proc/modules").read_text().splitlines()]
    except OSError:
        return []


def detect_conflicts() -> list[dict]:
    res = []
    mm = modemmanager_status()
    if mm.get("aktywny"):
        res.append({"konflikt": "ModemManager", "opis": "Sonduje porty szeregowe telefonów (EDL/MTK/Unisoc) i przerywa handshake.",
                    "rozwiązanie": "Zainstaluj reguły udev (ID_MM_DEVICE_IGNORE) lub: sudo systemctl stop ModemManager"})
    mods = set(loaded_modules())
    for m, desc in CONFLICT_MODULES.items():
        if m in mods:
            res.append({"konflikt": f"moduł {m}", "opis": desc, "rozwiązanie": f"W razie problemów: sudo modprobe -r {m}"})
    if shutil.which("brltty") or Path("/usr/bin/brltty").exists():
        res.append({"konflikt": "brltty", "opis": "Przejmuje adaptery USB-serial (CH340/CH341).",
                    "rozwiązanie": "sudo apt remove brltty (jeśli niepotrzebny)"})
    return res


def verify_drivers() -> dict:
    """Weryfikacja środowiska sterowników (Linux)."""
    groups = current_groups() if platform.system() == "Linux" else []
    rules_installed = RULES_PATH.exists() or any(Path("/etc/udev/rules.d").glob("*android*")) \
        if Path("/etc/udev/rules.d").exists() else False
    tools = {k: TOOLS[k].available() for k in ("adb", "fastboot", "heimdall", "edl", "mtkclient", "spd_dump", "lsusb")}
    issues = []
    if "plugdev" not in groups:
        issues.append("Użytkownik nie należy do grupy plugdev: sudo usermod -aG plugdev $USER (wyloguj się).")
    if "dialout" not in groups:
        issues.append("Użytkownik nie należy do grupy dialout (porty COM/ttyUSB): sudo usermod -aG dialout $USER.")
    if not rules_installed:
        issues.append("Brak reguł udev — użyj 'Instaluj reguły udev'.")
    for t, ok in tools.items():
        if not ok and t in ("adb", "fastboot"):
            issues.append(f"Brak narzędzia {t}: sudo apt install {t}")
    return {"system": platform.platform(), "grupy": groups, "reguły_udev": rules_installed, "narzędzia": tools,
            "konflikty": detect_conflicts(), "problemy": issues or ["Brak problemów"],
            "wersja_reguł": _rules_version()}


def _rules_version() -> str:
    if RULES_PATH.exists():
        current = RULES_PATH.read_text(errors="replace")
        return "aktualne" if current.strip() == generate_udev_rules().strip() else "nieaktualne (dostępna aktualizacja)"
    return "brak"


def install_udev_rules(ctx: OpContext, group: str = "plugdev") -> str:
    """Instalacja/aktualizacja reguł udev (pkexec). Zapisuje plik tymczasowy, następnie kopiuje z uprawnieniami root."""
    from gsm_toolkit.core.paths import data_dir
    tmp = data_dir() / "51-gsm-toolkit.rules"
    tmp.write_text(generate_udev_rules(group), encoding="utf-8")
    if not ctx.guard(f"Instalacja reguł udev do {RULES_PATH}"):
        return f"dry-run (reguły zapisane w {tmp})"
    script = (f"install -m 0644 '{tmp}' '{RULES_PATH}' && getent group {group} >/dev/null || groupadd {group}; "
              "udevadm control --reload-rules && udevadm trigger")
    return run(TOOLS["pkexec"].require() + ["sh", "-c", script], timeout=120, on_line=ctx.log)


def add_user_to_groups(ctx: OpContext, groups: tuple[str, ...] = ("plugdev", "dialout")) -> str:
    user = pwd.getpwuid(os.getuid()).pw_name
    if not ctx.guard(f"Dodanie użytkownika {user} do grup {', '.join(groups)}"):
        return "dry-run"
    return run(TOOLS["pkexec"].require() + ["usermod", "-aG", ",".join(groups), user], timeout=60, on_line=ctx.log)


def stop_modemmanager(ctx: OpContext, disable: bool = False) -> str:
    if not ctx.guard(f"{'Wyłączenie' if disable else 'Zatrzymanie'} usługi ModemManager"):
        return "dry-run"
    cmd = ["systemctl", "disable", "--now", "ModemManager"] if disable else ["systemctl", "stop", "ModemManager"]
    return run(TOOLS["pkexec"].require() + cmd, timeout=60, on_line=ctx.log)


def install_system_packages(ctx: OpContext, packages: list[str] | None = None) -> str:
    """Instalacja wymaganych bibliotek/narzędzi systemowych przez apt (pkexec)."""
    pk = packages or SYSTEM_PACKAGES
    if not ctx.guard(f"apt install {' '.join(pk)}"):
        return "dry-run: " + " ".join(["sudo", "apt", "install", "-y", *pk])
    return run(TOOLS["pkexec"].require() + ["apt-get", "install", "-y", *pk], timeout=1800, on_line=ctx.log)


def driver_management_info() -> dict:
    """Zarządzanie sterownikami per platforma (Linux: brak instalowalnych sterowników — reguły + moduły jądra)."""
    mods = set(loaded_modules())
    return {
        "ADB": {"linux": "Brak sterownika — dostęp przez libusb + reguła udev (18d1 i VID producenta).", "narzędzie": TOOLS["adb"].available()},
        "Fastboot": {"linux": "Jak ADB (18d1:4ee0/d00d).", "narzędzie": TOOLS["fastboot"].available()},
        "Qualcomm": {"linux": "EDL 05c6:9008 przez libusb (edl); DIAG przez qcserial/option.",
                     "qcserial_załadowany": "qcserial" in mods},
        "MediaTek": {"linux": "BROM/Preloader 0e8d przez libusb (mtkclient) lub cdc_acm (META).",
                     "cdc_acm_załadowany": "cdc_acm" in mods},
        "Unisoc": {"linux": "1782:4d00 przez libusb (spd_dump).", "narzędzie": TOOLS["spd_dump"].available()},
    }
