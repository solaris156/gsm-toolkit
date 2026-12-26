"""Wykrywanie urządzeń i trybów po USB VID/PID oraz klasach interfejsów.

Źródła (w kolejności): sysfs (/sys/bus/usb/devices, Linux, bez zależności), pyusb, `lsusb`.
"""
from __future__ import annotations

import os
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from gsm_toolkit.core.tools import CommandError, TOOLS, run

# (vid, pid) -> (tryb, platforma, opis). pid None = dowolny PID producenta.
KNOWN_IDS: dict[tuple[int, int | None], tuple[str, str, str]] = {
    (0x05C6, 0x9008): ("edl", "qualcomm", "Qualcomm HS-USB QDLoader 9008 (EDL)"),
    (0x05C6, 0x900E): ("qc_dump", "qualcomm", "Qualcomm HS-USB Diagnostics 900E (crash dump)"),
    (0x05C6, 0x9006): ("qc_mass", "qualcomm", "Qualcomm 9006 (eMMC jako pamięć masowa)"),
    (0x05C6, 0x9091): ("diag", "qualcomm", "Qualcomm DIAG + ADB (9091)"),
    (0x05C6, 0x901D): ("diag", "qualcomm", "Qualcomm DIAG + ADB (901D)"),
    (0x05C6, 0x9025): ("diag", "qualcomm", "Qualcomm DIAG + Modem + ADB (9025)"),
    (0x05C6, 0x90DB): ("diag", "qualcomm", "Qualcomm DIAG (90DB)"),
    (0x0E8D, 0x0003): ("brom", "mediatek", "MediaTek USB Port (BROM)"),
    (0x0E8D, 0x2000): ("preloader", "mediatek", "MediaTek PreLoader USB VCOM"),
    (0x0E8D, 0x2001): ("da", "mediatek", "MediaTek DA USB VCOM"),
    (0x0E8D, 0x2007): ("meta", "mediatek", "MediaTek META / VCOM (2007)"),
    (0x0E8D, 0x20FF): ("meta", "mediatek", "MediaTek META composite"),
    (0x1782, 0x4D00): ("unisoc_download", "unisoc", "Unisoc/Spreadtrum U2S Diag (Download)"),
    (0x1782, 0x4D12): ("unisoc_diag", "unisoc", "Unisoc DIAG"),
    (0x04E8, 0x685D): ("samsung_download", "samsung", "Samsung Download Mode (Odin)"),
    (0x04E8, 0x6860): ("mtp_adb", "samsung", "Samsung MTP/ADB"),
    (0x04E8, 0x6866): ("ptp", "samsung", "Samsung PTP"),
    (0x18D1, 0x4EE0): ("fastboot", "android", "Android Fastboot (Google)"),
    (0x18D1, 0xD00D): ("fastboot", "android", "Android Fastboot (generic)"),
    (0x18D1, 0x4EE7): ("adb", "android", "Android ADB"),
    (0x18D1, 0xD001): ("recovery_adb", "android", "Android Recovery/Sideload ADB"),
    (0x18D1, 0x4EE1): ("mtp", "android", "Android MTP"),
    (0x18D1, 0x4EE2): ("mtp_adb", "android", "Android MTP + ADB"),
    (0x18D1, 0x4EE5): ("ptp_adb", "android", "Android PTP + ADB"),
    (0x18D1, 0x4EE6): ("ptp", "android", "Android PTP"),
    (0x12D1, 0x3609): ("huawei_download", "huawei", "Huawei USB COM 1.0 (Download/Factory)"),
    (0x1004, 0x633E): ("mtp_adb", "lg", "LG MTP/ADB"),
    (0x1004, 0x6000): ("lg_download", "lg", "LG Download Mode (LGE AndroidNet)"),
    (0x22B8, 0x2E80): ("fastboot", "motorola", "Motorola Fastboot"),
    (0x2717, None): ("android", "xiaomi", "Xiaomi"),
    (0x22D9, None): ("android", "oppo", "OPPO/Realme"),
    (0x2A70, None): ("android", "oneplus", "OnePlus"),
    (0x2D95, None): ("android", "vivo", "vivo"),
    (0x0BB4, None): ("android", "htc", "HTC"),
    (0x2A45, None): ("android", "meizu", "Meizu"),
    (0x1EBF, None): ("android", "tecno", "Transsion (Tecno/Infinix/itel)"),
    (0x2E04, None): ("android", "nokia", "HMD/Nokia"),
    (0x1A86, 0x7523): ("serial", "programmer", "CH340 USB-Serial (programator/UART)"),
    (0x1A86, 0x5512): ("ch341", "programmer", "CH341A (programator SPI/I2C)"),
}
VENDOR_NAMES = {0x05C6: "Qualcomm", 0x0E8D: "MediaTek", 0x1782: "Unisoc", 0x04E8: "Samsung", 0x18D1: "Google",
                0x12D1: "Huawei", 0x1004: "LG", 0x22B8: "Motorola", 0x2717: "Xiaomi", 0x22D9: "OPPO",
                0x2A70: "OnePlus", 0x2D95: "vivo", 0x0BB4: "HTC", 0x2E04: "HMD Global", 0x1EBF: "Transsion"}


@dataclass
class UsbDevice:
    vid: int
    pid: int
    bus: str = ""
    path: str = ""
    manufacturer: str = ""
    product: str = ""
    serial: str = ""
    speed: str = ""
    driver: str = ""
    interfaces: list[tuple[int, int, int]] = field(default_factory=list)
    mode: str = "unknown"
    platform: str = ""
    description: str = ""

    @property
    def id_str(self) -> str:
        return f"{self.vid:04x}:{self.pid:04x}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["id"] = self.id_str
        d["interfaces"] = [f"{c:02x}/{s:02x}/{p:02x}" for c, s, p in self.interfaces]
        return d


def classify(dev: UsbDevice) -> UsbDevice:
    """Ustala tryb pracy na podstawie VID/PID i klas interfejsów."""
    hit = KNOWN_IDS.get((dev.vid, dev.pid)) or KNOWN_IDS.get((dev.vid, None))
    if hit:
        dev.mode, dev.platform, dev.description = hit
    ifs = set(dev.interfaces)
    if (0xFF, 0x42, 0x03) in ifs:
        dev.mode = "fastboot"
    elif (0xFF, 0x42, 0x01) in ifs and dev.mode in ("unknown", "android"):
        dev.mode = "adb"
    elif any(c == 0x06 for c, _, _ in ifs) and dev.mode in ("unknown", "android"):
        dev.mode = "mtp" if "mtp" in dev.product.lower() else "ptp"
    if not dev.description:
        dev.description = VENDOR_NAMES.get(dev.vid, "")
    return dev


def _read(p: Path) -> str:
    try:
        return p.read_text().strip()
    except OSError:
        return ""


def scan_sysfs(root: str = "/sys/bus/usb/devices") -> list[UsbDevice]:
    out = []
    base = Path(root)
    if not base.exists():
        return out
    for d in sorted(base.iterdir()):
        vid, pid = _read(d / "idVendor"), _read(d / "idProduct")
        if not vid or not pid or ":" in d.name:
            continue
        dev = UsbDevice(int(vid, 16), int(pid, 16), bus=_read(d / "busnum"), path=d.name,
                        manufacturer=_read(d / "manufacturer"), product=_read(d / "product"),
                        serial=_read(d / "serial"), speed=_read(d / "speed"))
        for intf in sorted(d.glob(f"{d.name}:*")):
            c, s, p = _read(intf / "bInterfaceClass"), _read(intf / "bInterfaceSubClass"), _read(intf / "bInterfaceProtocol")
            if c:
                dev.interfaces.append((int(c, 16), int(s or "0", 16), int(p or "0", 16)))
            drv = intf / "driver"
            if drv.exists() and not dev.driver:
                dev.driver = os.path.basename(os.path.realpath(drv))
        out.append(classify(dev))
    return out


def scan_pyusb() -> list[UsbDevice]:
    try:
        import usb.core  # type: ignore
        import usb.util  # type: ignore
    except ImportError:
        return []
    out = []
    try:
        for d in usb.core.find(find_all=True):
            dev = UsbDevice(d.idVendor, d.idProduct, bus=str(d.bus), path=f"{d.bus}-{d.address}")
            try:
                for cfg in d:
                    for intf in cfg:
                        dev.interfaces.append((intf.bInterfaceClass, intf.bInterfaceSubClass, intf.bInterfaceProtocol))
                dev.product = usb.util.get_string(d, d.iProduct) or "" if d.iProduct else ""
                dev.manufacturer = usb.util.get_string(d, d.iManufacturer) or "" if d.iManufacturer else ""
            except Exception:  # brak uprawnień do deskryptorów — VID/PID wystarczy
                pass
            out.append(classify(dev))
    except Exception:  # brak backendu libusb
        return []
    return out


LSUSB_RE = re.compile(r"Bus (\d+) Device (\d+): ID ([0-9a-fA-F]{4}):([0-9a-fA-F]{4})\s*(.*)")


def parse_lsusb(text: str) -> list[UsbDevice]:
    out = []
    for line in text.splitlines():
        m = LSUSB_RE.search(line)
        if m:
            out.append(classify(UsbDevice(int(m.group(3), 16), int(m.group(4), 16), bus=m.group(1),
                                          path=f"{m.group(1)}-{m.group(2)}", product=m.group(5).strip())))
    return out


def scan_lsusb() -> list[UsbDevice]:
    cmd = TOOLS["lsusb"].find()
    if not cmd:
        return []
    try:
        return parse_lsusb(run(cmd, timeout=10))
    except CommandError:
        return []


def scan(include_hubs: bool = False) -> list[UsbDevice]:
    devs = scan_sysfs() if sys.platform.startswith("linux") else []
    if not devs:
        devs = scan_pyusb() or scan_lsusb()
    if not include_hubs:
        devs = [d for d in devs if d.vid != 0x1D6B and not all(c == 0x09 for c, _, _ in d.interfaces or [(0, 0, 0)])]
    return devs


def mobile_devices() -> list[UsbDevice]:
    return [d for d in scan() if d.mode != "unknown" or d.vid in VENDOR_NAMES]


def usb_diagnostics() -> dict:
    """Diagnostyka połączenia USB: lista urządzeń, prędkość, sterownik, typowe problemy."""
    devs = scan(include_hubs=False)
    issues = []
    for d in devs:
        if d.mode != "unknown" and d.speed and d.speed in ("1.5", "12"):
            issues.append(f"{d.id_str}: niska prędkość USB ({d.speed} Mb/s) — sprawdź kabel/port (zalecany USB 2.0/3.x).")
        if d.mode == "edl" and d.driver not in ("", "qcserial", "usbfs"):
            issues.append(f"{d.id_str}: EDL przejęty przez sterownik '{d.driver}' — może kolidować z edl (libusb).")
        if d.mode in ("brom", "preloader") and d.driver == "cdc_acm":
            issues.append(f"{d.id_str}: MTK jako cdc_acm — mtkclient wymaga dostępu libusb (reguły udev, brak ModemManager).")
    return {"urządzenia": [d.to_dict() for d in devs], "problemy": issues or ["Nie wykryto problemów"]}
