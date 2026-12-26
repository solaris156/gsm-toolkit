"""Obsługa firmware producentów: Huawei, Motorola, Xiaomi, Oppo, Vivo, Realme, Tecno, Infinix, Nokia, LG.

Mapuje producenta → formaty pakietów → moduł parsera → metoda flashowania.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class VendorSupport:
    name: str
    formats: list[str]
    methods: list[str]
    parser: str
    notes: str = ""
    platforms: list[str] = field(default_factory=list)


VENDORS = {
    "huawei": VendorSupport("Huawei/Honor", ["UPDATE.APP", "update.zip (OTA)"], ["fastboot", "sideload (eRecovery)"],
                            "firmware.vendor_formats.huawei_app_*",
                            "Rozpakowanie UPDATE.APP w czystym Pythonie; flashowanie obrazów przez fastboot wymaga odblokowanego bootloadera.",
                            ["HiSilicon Kirin", "Qualcomm", "MediaTek"]),
    "motorola": VendorSupport("Motorola", ["flashfile.xml + IMG", "servicefile.xml"], ["fastboot"],
                              "firmware.vendor_formats.motorola_*", "Plan flashowania tworzony z flashfile.xml.",
                              ["Qualcomm", "MediaTek"]),
    "xiaomi": VendorSupport("Xiaomi/Redmi/POCO", ["Fastboot ROM (.tgz, flash_all.sh)", "Recovery ROM (.zip, payload.bin)"],
                            ["fastboot", "sideload", "edl (MSM)", "mtk (BROM)"], "firmware.vendor_formats.xiaomi_flash_script",
                            "flash_all.sh / flash_all_except_storage.sh → plan fastboot; payload.bin → ekstrakcja.",
                            ["Qualcomm", "MediaTek"]),
    "oppo": VendorSupport("Oppo", [".ofp", ".ozip", "payload.bin"], ["mtk/edl (po odszyfrowaniu)", "sideload"],
                          "firmware.ofp", "OFP/OZIP szyfrowane — odszyfrowanie przez oppo_decrypt (bkerler).",
                          ["Qualcomm", "MediaTek"]),
    "realme": VendorSupport("Realme", [".ofp", ".ozip", "payload.bin"], ["mtk/edl (po odszyfrowaniu)", "sideload"],
                            "firmware.ofp", "Jak Oppo (ten sam format OFP).", ["Qualcomm", "MediaTek", "Unisoc"]),
    "oneplus": VendorSupport("OnePlus", ["payload.bin (OTA zip)", ".ops"], ["fastboot", "sideload"], "firmware.payload",
                             "OPS wymaga zewnętrznego narzędzia (opscrypto).", ["Qualcomm", "MediaTek"]),
    "vivo": VendorSupport("Vivo/iQOO", ["update.zip / payload.bin", "QFIL (rawprogram XML)", "scatter"],
                          ["sideload", "edl", "mtk"], "firmware.payload / firmware.rawprogram / firmware.scatter",
                          "Pakiety serwisowe QFIL/scatter obsługiwane przez parsery XML/scatter.", ["Qualcomm", "MediaTek"]),
    "tecno": VendorSupport("Tecno", ["scatter MTK", "PAC Unisoc"], ["mtk (BROM/Preloader)", "unisoc"],
                           "firmware.scatter / firmware.pac", "Grupa Transsion: MediaTek lub Unisoc.", ["MediaTek", "Unisoc"]),
    "infinix": VendorSupport("Infinix", ["scatter MTK", "PAC Unisoc"], ["mtk (BROM/Preloader)", "unisoc"],
                             "firmware.scatter / firmware.pac", "Grupa Transsion: MediaTek lub Unisoc.", ["MediaTek", "Unisoc"]),
    "itel": VendorSupport("itel", ["PAC Unisoc", "scatter MTK"], ["unisoc", "mtk"], "firmware.pac / firmware.scatter",
                          "Grupa Transsion.", ["Unisoc", "MediaTek"]),
    "nokia": VendorSupport("Nokia (HMD)", [".nb0", "payload.bin (OTA)", "QFIL XML"], ["sideload", "edl", "fastboot"],
                           "firmware.vendor_formats.nb0_*", "NB0 rozpakowywany w czystym Pythonie.", ["Qualcomm", "MediaTek", "Unisoc"]),
    "lg": VendorSupport("LG", [".kdz", ".dz", ".tot"], ["LGUP (Windows)", "edl (zgodne modele)"], "firmware.kdz",
                        "KDZ/DZ: rozpoznawanie i ekstrakcja w czystym Pythonie; TOT — tylko rozpoznanie.", ["Qualcomm", "MediaTek"]),
    "samsung": VendorSupport("Samsung", ["TAR.MD5 (BL/AP/CP/CSC/HOME_CSC)", "LZ4", "PIT"], ["odin4", "heimdall"],
                             "firmware.tar_md5 / platforms.samsung", "Download Mode.", ["Exynos", "Qualcomm", "MediaTek"]),
    "google": VendorSupport("Google Pixel", ["factory image zip (flash-all.sh)", "OTA payload.bin"], ["fastboot", "sideload"],
                            "firmware.payload", "", ["Google Tensor", "Qualcomm"]),
}

ALIASES = {"honor": "huawei", "redmi": "xiaomi", "poco": "xiaomi", "iqoo": "vivo", "hmd": "nokia", "lenovo": "motorola",
           "transsion": "tecno"}


def vendor_for(manufacturer: str) -> VendorSupport | None:
    m = (manufacturer or "").lower().strip()
    for k in VENDORS:
        if k in m:
            return VENDORS[k]
    for a, k in ALIASES.items():
        if a in m:
            return VENDORS[k]
    return None


def analyze_package(path: str | Path, manufacturer: str = "") -> dict:
    """Rozpoznaje pakiet firmware i proponuje producenta + metodę flashowania."""
    from gsm_toolkit.firmware.detect import identify
    info = identify(path)
    typ = info.get("typ", "").lower()
    guess = next((v for k, v in (("samsung", "samsung"), ("huawei", "huawei"), ("nokia", "nokia"), ("lg ", "lg"),
                                 ("oppo", "oppo"), ("motorola", "motorola"), ("xiaomi", "xiaomi"),
                                 ("unisoc pac", "tecno"), ("mediatek scatter", "tecno")) if k in typ), "")
    v = vendor_for(manufacturer) or (VENDORS.get(guess) if guess in VENDORS else None)
    return {"plik": str(path), "rozpoznanie": info,
            "producent": v.name if v else (guess or "nieustalony"),
            "metody": v.methods if v else [], "uwagi": v.notes if v else ""}


def support_matrix() -> list[dict]:
    return [{"producent": v.name, "formaty": ", ".join(v.formats), "metody": ", ".join(v.methods),
             "moduł": v.parser, "platformy": ", ".join(v.platforms), "uwagi": v.notes} for v in VENDORS.values()]
