"""Rozpoznawanie trybu pracy urządzeń (ADB/Recovery/Sideload/Fastboot/fastbootd/EDL/BROM/...)
oraz automatyczne przełączanie między obsługiwanymi trybami."""
from __future__ import annotations

from dataclasses import asdict, dataclass

from gsm_toolkit.core.logging_setup import get_logger
from gsm_toolkit.core.tools import CommandError, ToolMissingError
from gsm_toolkit.protocols import usb_detect
from gsm_toolkit.protocols.adb import Adb
from gsm_toolkit.protocols.fastboot import Fastboot

log = get_logger("modes")

MODE_LABELS = {
    "device": "System (ADB)", "adb": "System (ADB)", "recovery": "Recovery", "sideload": "Sideload",
    "rescue": "Rescue", "unauthorized": "ADB — nieautoryzowane", "offline": "ADB — offline",
    "fastboot": "Fastboot (bootloader)", "fastbootd": "Fastbootd (userspace)", "edl": "Qualcomm EDL 9008",
    "diag": "Qualcomm DIAG", "qc_dump": "Qualcomm crash dump 900E", "brom": "MediaTek BROM",
    "preloader": "MediaTek Preloader", "da": "MediaTek DA", "meta": "MediaTek META",
    "unisoc_download": "Unisoc Download", "unisoc_diag": "Unisoc DIAG", "samsung_download": "Samsung Download (Odin)",
    "lg_download": "LG Download", "huawei_download": "Huawei Download/COM", "mtp": "MTP", "ptp": "PTP",
    "mtp_adb": "MTP + ADB", "ptp_adb": "PTP + ADB", "recovery_adb": "Recovery/Sideload",
}


@dataclass
class DetectedDevice:
    serial: str
    mode: str
    transport: str            # adb | fastboot | usb
    model: str = ""
    platform: str = ""
    usb_id: str = ""
    description: str = ""

    @property
    def label(self) -> str:
        return MODE_LABELS.get(self.mode, self.mode)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["label"] = self.label
        return d


def detect_all() -> tuple[list[DetectedDevice], list[str]]:
    """Wykrywa wszystkie urządzenia. Zwraca (urządzenia, błędy komunikacji)."""
    found: list[DetectedDevice] = []
    errors: list[str] = []
    adb_serials: set[str] = set()
    try:
        for d in Adb().devices():
            found.append(DetectedDevice(d.serial, d.state, "adb", d.model.replace("_", " "), usb_id=d.usb))
            adb_serials.add(d.serial)
    except ToolMissingError as e:
        errors.append(str(e))
    except CommandError as e:
        errors.append(f"ADB: {e}")
    fb_serials: set[str] = set()
    try:
        fb = Fastboot()
        for d in fb.devices():
            mode = "fastbootd" if d["state"] == "fastbootd" else "fastboot"
            found.append(DetectedDevice(d["serial"], mode, "fastboot"))
            fb_serials.add(d["serial"])
    except ToolMissingError as e:
        errors.append(str(e))
    except CommandError as e:
        errors.append(f"Fastboot: {e}")
    # Tryby niskopoziomowe — tylko po USB (nie widoczne dla adb/fastboot)
    for u in usb_detect.scan():
        if u.serial and (u.serial in adb_serials or u.serial in fb_serials):
            continue
        if u.mode in ("adb", "fastboot", "mtp_adb", "ptp_adb", "recovery_adb") and (adb_serials or fb_serials):
            continue
        if u.mode == "unknown" or u.platform == "programmer" and u.mode == "serial":
            continue
        found.append(DetectedDevice(u.serial or u.path, u.mode, "usb", u.product, u.platform, u.id_str, u.description))
    return found, errors


def switch_mode(device: DetectedDevice, target: str) -> str:
    """Automatyczne przełączanie trybów tam, gdzie jest to obsługiwane programowo."""
    if device.transport == "adb":
        if target == "edl":
            log.warning("adb reboot edl działa tylko na części urządzeń Qualcomm (zwykle wymaga odblokowanego/inżynieryjnego bootloadera)")
        return Adb(device.serial).reboot(target)
    if device.transport == "fastboot":
        if target in ("download", "sideload"):
            raise ValueError(f"Z fastboot nie można przejść bezpośrednio do '{target}'. Uruchom system/recovery.")
        return Fastboot(device.serial).reboot(target)
    if device.mode == "samsung_download" and target == "system":
        from gsm_toolkit.protocols.heimdall import reboot_from_download
        return reboot_from_download()
    if device.mode == "edl" and target == "system":
        from gsm_toolkit.protocols.edl import EdlTool
        return EdlTool().reset()
    raise ValueError(f"Przełączenie z trybu {device.label} do '{target}' nie jest obsługiwane programowo. "
                     "Użyj kombinacji klawiszy właściwej dla modelu.")


def exit_service_mode(device: DetectedDevice) -> str:
    """Wyjście z trybów serwisowych — restart do systemu."""
    return switch_mode(device, "system")


KEY_COMBOS = {
    "Samsung Download": "Wyłącz, przytrzymaj Vol- + Vol+ i podłącz kabel USB (nowsze) / Vol- + Home + Power (starsze).",
    "Recovery (ogólne)": "Wyłącz, przytrzymaj Vol+ + Power.",
    "Fastboot (ogólne)": "Wyłącz, przytrzymaj Vol- + Power.",
    "MediaTek BROM": "Wyłącz, przytrzymaj Vol+ i Vol- (lub punkt testowy) i podłącz USB.",
    "Qualcomm EDL": "adb reboot edl (gdy obsługiwane), fastboot oem edl, kabel 'deep flash' lub punkt testowy.",
    "Unisoc Download": "Wyłącz, przytrzymaj Vol- (czasem Vol+) i podłącz USB.",
    "LG Download": "Wyłącz, przytrzymaj Vol+ i podłącz USB.",
    "Huawei eRecovery": "Wyłącz, przytrzymaj Vol+ + Power przy podłączonym USB.",
}
