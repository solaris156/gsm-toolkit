"""Qualcomm: rozpoznawanie chipsetów (MSM_ID z HWID Sahara, nazwy platform z getprop)."""
from __future__ import annotations

import re

PLATFORM = "Qualcomm"

# MSM_ID (bity 32..63 HWID w Saharze / pierwsze 8 cyfr hex) → chipset. Wybór popularnych układów.
MSM_IDS = {
    0x000460E1: "MSM8953 (Snapdragon 625)", 0x0004F0E1: "SDM450", 0x000560E1: "SDM632",
    0x0009A0E1: "SM6125 (Snapdragon 665)", 0x000910E1: "SDM670", 0x0008B0E1: "SDM845",
    0x000A50E1: "SM8150 (Snapdragon 855)", 0x000C30E1: "SM8250 (Snapdragon 865)",
    0x0011E0E1: "SM7125 (Snapdragon 720G)", 0x000E70E1: "SM7150 (Snapdragon 730)",
    0x0013F0E1: "SM6115 (Snapdragon 662)", 0x001350E1: "SM8350 (Snapdragon 888)",
    0x001900E1: "SM7325 (Snapdragon 778G)", 0x001B80E1: "SM8450 (Snapdragon 8 Gen 1)",
    0x0007B0E1: "MSM8998 (Snapdragon 835)", 0x0006B0E1: "MSM8996 (Snapdragon 820)",
    0x000BE0E1: "SM6150 (Snapdragon 675)", 0x0014D0E1: "SM4250 (Snapdragon 460)",
    0x001750E1: "SM4350 (Snapdragon 480)", 0x009600E1: "MSM8916 (Snapdragon 410)",
    0x0006F0E1: "MSM8937 (Snapdragon 430)", 0x000BF0E1: "SM6250", 0x0019B0E1: "SM6375 (Snapdragon 695)",
    0x001CA0E1: "SM8475 (Snapdragon 8+ Gen 1)", 0x001CE0E1: "SM8550 (Snapdragon 8 Gen 2)",
}
OEM_IDS = {0x0000: "Qualcomm (referencyjny)", 0x0051: "Oppo/OnePlus", 0x0072: "Xiaomi", 0x00FF: "Samsung",
           0x0050: "Motorola", 0x1543: "Nokia/HMD", 0x0031: "LG", 0x0015: "Vivo", 0x0039: "Lenovo", 0x01B0: "ZTE"}
PROP_NAMES = {
    "msm8953": "Snapdragon 625", "sdm450": "Snapdragon 450", "sdm632": "Snapdragon 632", "trinket": "Snapdragon 665",
    "sm6150": "Snapdragon 675/730", "sdm845": "Snapdragon 845", "msmnile": "Snapdragon 855", "kona": "Snapdragon 865/870",
    "lahaina": "Snapdragon 888/778G", "taro": "Snapdragon 8 Gen 1", "kalama": "Snapdragon 8 Gen 2",
    "pineapple": "Snapdragon 8 Gen 3", "bengal": "Snapdragon 662/460", "holi": "Snapdragon 480/695",
    "lito": "Snapdragon 765G/750G", "atoll": "Snapdragon 720G", "sdm660": "Snapdragon 660", "msm8937": "Snapdragon 430",
    "msm8996": "Snapdragon 820", "msm8998": "Snapdragon 835", "parrot": "Snapdragon 6/7 Gen 1", "crow": "Snapdragon 7 Gen 3",
    "blair": "Snapdragon 4 Gen 1", "sun": "Snapdragon 8 Elite",
}


def chipset_from_hwid(hwid: str | int) -> dict:
    """Dekoduje HWID z Sahara (np. '0x000460e100510000' lub '000460E1'). Zwraca msm_id, oem, model, chipset."""
    if isinstance(hwid, int):
        val = hwid
    else:
        s = hwid.strip().lower().replace("0x", "")
        if not re.fullmatch(r"[0-9a-f]+", s or "x"):
            return {"chipset": "nieznany", "hwid": hwid}
        val = int(s, 16)
        if len(s) <= 8:
            val <<= 32
    msm = (val >> 32) & 0xFFFFFFFF
    oem = (val >> 16) & 0xFFFF
    model = val & 0xFFFF
    return {"hwid": f"0x{val:016x}", "msm_id": f"0x{msm:08x}", "oem_id": f"0x{oem:04x}",
            "oem": OEM_IDS.get(oem, "nieznany"), "model_id": f"0x{model:04x}",
            "chipset": MSM_IDS.get(msm, f"nieznany (MSM_ID 0x{msm:08x})")}


def match_props(hw: str) -> str:
    for key, name in PROP_NAMES.items():
        if re.search(rf"\b{key}\b", hw):
            return f"{key} ({name})"
    m = re.search(r"\b(msm\d{4}|sdm\d{3}|sm\d{4}|apq\d{4}|qcm\d{4})\b", hw)
    if m:
        return m.group(1)
    if "qcom" in hw or "qualcomm" in hw:
        return "Qualcomm (model nieustalony)"
    return ""
