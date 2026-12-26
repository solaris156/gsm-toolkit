"""Samsung: parser PIT, analiza tablicy partycji, CSC, rozpoznawanie SoC (Exynos/Qualcomm/MediaTek), Download Mode.

Zmiana CSC: wyłącznie oficjalnym mechanizmem — wgranie pakietu CSC (HOME_CSC = bez kasowania danych,
CSC = z czyszczeniem) przez Odin4/Heimdall lub sekretny kod producenta. Brak modyfikacji EFS/IMEI.
"""
from __future__ import annotations

import re
import struct
from dataclasses import asdict, dataclass
from pathlib import Path

PIT_MAGIC = 0x12349876
PIT_HEADER = struct.Struct("<II8s8sI")          # 28 bajtów
PIT_ENTRY = struct.Struct("<9I32s32s32s")        # 132 bajty
DEVICE_TYPES = {0: "OneNAND", 1: "File/FAT", 2: "MMC/eMMC", 3: "All", 8: "UFS", 9: "UFS (LU)"}
BINARY_TYPES = {0: "AP", 1: "CP"}


@dataclass
class PitEntry:
    binary_type: int
    device_type: int
    identifier: int
    attributes: int
    update_attributes: int
    block_size_or_offset: int
    block_count: int
    file_offset: int
    file_size: int
    partition_name: str
    flash_filename: str
    fota_filename: str

    @property
    def device(self) -> str:
        return DEVICE_TYPES.get(self.device_type, str(self.device_type))

    def to_dict(self) -> dict:
        d = asdict(self)
        d["device"] = self.device
        d["binary"] = BINARY_TYPES.get(self.binary_type, str(self.binary_type))
        return d


@dataclass
class PitFile:
    count: int
    com_tar: str
    cpu: str
    entries: list[PitEntry]

    def to_dict(self) -> dict:
        return {"count": self.count, "com_tar": self.com_tar, "cpu": self.cpu,
                "entries": [e.to_dict() for e in self.entries]}


def _s(b: bytes) -> str:
    return b.split(b"\0", 1)[0].decode("ascii", "replace")


def parse_pit(data: bytes) -> PitFile:
    if len(data) < PIT_HEADER.size:
        raise ValueError("Plik PIT jest za krótki")
    magic, count, com, cpu, _ = PIT_HEADER.unpack_from(data, 0)
    if magic != PIT_MAGIC:
        raise ValueError(f"Nieprawidłowa sygnatura PIT: 0x{magic:08x}")
    entries = []
    for i in range(count):
        off = PIT_HEADER.size + i * PIT_ENTRY.size
        if off + PIT_ENTRY.size > len(data):
            raise ValueError(f"PIT uszkodzony: brak wpisu {i}")
        v = PIT_ENTRY.unpack_from(data, off)
        entries.append(PitEntry(*v[:9], _s(v[9]), _s(v[10]), _s(v[11])))
    return PitFile(count, _s(com), _s(cpu), entries)


def parse_pit_file(path: str | Path) -> PitFile:
    return parse_pit(Path(path).read_bytes())


def build_pit(entries: list[dict], com_tar: str = "COM_TAR2", cpu: str = "SM8250") -> bytes:
    """Buduje PIT (do testów/analizy). entries: dict z polami PitEntry (brakujące = 0/'')."""
    out = bytearray(PIT_HEADER.pack(PIT_MAGIC, len(entries), com_tar.encode()[:8], cpu.encode()[:8], 0))
    for e in entries:
        out += PIT_ENTRY.pack(e.get("binary_type", 0), e.get("device_type", 2), e.get("identifier", 0),
                              e.get("attributes", 0), e.get("update_attributes", 0),
                              e.get("block_size_or_offset", 0), e.get("block_count", 0),
                              e.get("file_offset", 0), e.get("file_size", 0),
                              e.get("partition_name", "").encode()[:32], e.get("flash_filename", "").encode()[:32],
                              e.get("fota_filename", "").encode()[:32])
    return bytes(out)


def analyze_pit(pit: PitFile, sector_size: int = 512) -> dict:
    """Analiza tablicy partycji Samsung: rozmiary, nakładanie się, duplikaty, partycje bez pliku."""
    issues: list[str] = []
    names: set[str] = set()
    rows = []
    ranges = []
    for e in pit.entries:
        if e.partition_name in names:
            issues.append(f"Zduplikowana nazwa partycji: {e.partition_name}")
        names.add(e.partition_name)
        size = e.block_count * sector_size
        rows.append({"id": e.identifier, "nazwa": e.partition_name, "plik": e.flash_filename,
                     "start_blok": e.block_size_or_offset, "bloki": e.block_count, "rozmiar_MiB": round(size / 2**20, 2),
                     "pamięć": e.device})
        if e.block_count:
            ranges.append((e.block_size_or_offset, e.block_size_or_offset + e.block_count, e.partition_name, e.device_type))
    ranges.sort()
    for a, b in zip(ranges, ranges[1:]):
        if a[3] == b[3] and b[0] < a[1]:
            issues.append(f"Partycje nachodzą na siebie: {a[2]} i {b[2]}")
    return {"cpu": pit.cpu, "liczba": pit.count, "partycje": rows, "problemy": issues}


# --- CSC -----------------------------------------------------------------------------------------
CSC_PROPS = ["ro.csc.sales_code", "ro.boot.carrierid", "persist.sys.omc_etcpath", "ro.csc.country_code",
             "ro.csc.countryiso_code", "ril.official_cscver", "ro.omc.build.version", "persist.omc.sales_code",
             "ril.matchedcsc", "mdc.sys.omc_salescode"]


def read_csc(adb) -> dict:
    props = adb.getprop()
    info = {k: props.get(k, "") for k in CSC_PROPS if props.get(k)}
    sales = props.get("ro.csc.sales_code") or props.get("persist.omc.sales_code") or props.get("ro.boot.carrierid", "")
    info["aktywny_CSC"] = sales
    omc = adb.shell("cat /efs/imei/mps_code.dat 2>/dev/null; ls /optics/configs/carriers 2>/dev/null | head -50")
    info["dostępne_kody"] = sorted(set(re.findall(r"\b[A-Z0-9]{3}\b", omc)))
    return info


CSC_CHANGE_GUIDE = (
    "Zmiana CSC (obsługiwane, oficjalne metody):\n"
    "1. Pobierz oficjalny firmware dla modelu i docelowego regionu (multi-CSC zawiera wiele kodów).\n"
    "2. W trybie Download wgraj BL+AP+CP i plik HOME_CSC (zachowuje dane) lub CSC (czyści dane).\n"
    "3. Po starcie wybór kodu CSC z pakietu multi-CSC może wymagać przywrócenia ustawień fabrycznych.\n"
    "GSM Toolkit NIE modyfikuje EFS, nie zmienia IMEI i nie obchodzi blokad operatora.")


def change_csc(csc_file: Path, ctx, home: bool = True) -> str:
    """Zmiana CSC przez wgranie oficjalnego pliku HOME_CSC/CSC przez odin4 (lub heimdall)."""
    from gsm_toolkit.firmware.tar_md5 import classify
    kind = classify(Path(csc_file).name)
    if kind not in ("CSC", "HOME_CSC"):
        raise ValueError(f"Plik nie wygląda na pakiet CSC/HOME_CSC (rozpoznano: {kind})")
    ctx.step(f"Zmiana CSC plikiem {Path(csc_file).name} ({'bez' if kind == 'HOME_CSC' else 'z'} czyszczeniem danych)")
    from gsm_toolkit.protocols.heimdall import odin4_flash
    return odin4_flash({"CSC": Path(csc_file)}, ctx)


# --- SoC i Download Mode -------------------------------------------------------------------------
def soc_family(props: dict) -> dict:
    """Exynos / Qualcomm / MediaTek w urządzeniach Samsung + uwagi serwisowe."""
    hw = " ".join(props.get(k, "") for k in ("ro.hardware", "ro.board.platform", "ro.chipname", "ro.boot.hardware")).lower()
    model = props.get("ro.product.model", "")
    if "exynos" in hw or re.search(r"\b(universal|s5e|erd)\d+", hw):
        fam, notes = "Exynos", "Flashowanie przez Download Mode (Odin4/Heimdall). EDL/BROM nie dotyczy."
    elif "qcom" in hw or re.search(r"\b(sm|sdm|msm)\d+", hw) or hw.strip() in ("kona", "lahaina", "taro", "kalama"):
        fam, notes = "Qualcomm", ("Download Mode (Odin) jako podstawowa metoda; EDL u Samsunga wymaga podpisanego "
                                  "programmera producenta — zwykle niedostępny.")
    elif re.search(r"\bmt\d{4}", hw):
        fam, notes = "MediaTek", "Download Mode (Odin); BROM często zablokowany przez SLA/DAA Samsunga."
    else:
        fam, notes = "nieznana", "Nie rozpoznano SoC."
    return {"model": model, "rodzina": fam, "uwagi": notes, "sprzęt": hw.strip()}


def parse_download_mode_screen(text: str) -> dict:
    """Parsuje informacje z ekranu/odpowiedzi Download Mode (np. wpisane ręcznie lub z odin4 -l/heimdall)."""
    info = {}
    for k, p in {"product": r"PRODUCT NAME:\s*(\S+)", "frp_lock": r"FRP LOCK:\s*(\w+)", "kg_state": r"KG STATE:\s*(\w+)",
                 "oem_lock": r"OEM LOCK:\s*([^\n]+)", "current_binary": r"CURRENT BINARY:\s*([^\n]+)",
                 "warranty_void": r"WARRANTY VOID:\s*([^\n]+)", "rp_swrev": r"RP SWREV:\s*([^\n]+)",
                 "secure_download": r"SECURE DOWNLOAD:\s*(\w+)"}.items():
        m = re.search(p, text, re.I)
        if m:
            info[k] = m.group(1).strip()
    hints = []
    if info.get("rp_swrev"):
        hints.append("RP SWREV: nie można wgrać firmware ze starszą wersją bootloadera (binary) niż obecna.")
    if info.get("frp_lock", "").upper() == "ON":
        hints.append("FRP włączone — po flashowaniu wymagane będzie konto Google właściciela.")
    info["wskazówki"] = hints
    return info


def diagnose_download_mode() -> dict:
    """Diagnostyka Download Mode: obecność USB 04e8:685d, narzędzia heimdall/odin4, sterownik cdc_acm."""
    from gsm_toolkit.core.tools import TOOLS
    from gsm_toolkit.protocols import usb_detect
    devs = [d.to_dict() for d in usb_detect.scan() if d.vid == 0x04E8]
    dl = [d for d in devs if d.get("mode") == "download"]
    res = {"urządzenia_samsung": devs, "download_mode": bool(dl),
           "heimdall": TOOLS["heimdall"].available(), "odin4": TOOLS["odin4"].available(), "problemy": []}
    if not dl:
        res["problemy"].append("Nie wykryto urządzenia w Download Mode (04e8:685d). Wyłącz telefon i przytrzymaj Vol-+Vol+ "
                               "podłączając kabel (nowsze modele) lub Vol-+Home+Power (starsze).")
    if not (res["heimdall"] or res["odin4"]):
        res["problemy"].append("Brak heimdall i odin4 — zainstaluj: sudo apt install heimdall-flash")
    for d in dl:
        if d.get("driver") and d["driver"] not in ("cdc_acm", "usbfs", ""):
            res["problemy"].append(f"Interfejs przejęty przez sterownik {d['driver']} — może blokować heimdall.")
    return res
