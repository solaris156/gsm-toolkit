"""MediaTek: rozpoznawanie chipsetów po HW code (BROM) i nazwie platformy."""
from __future__ import annotations

import re

PLATFORM = "MediaTek"

HW_CODES = {
    0x6572: "MT6572", 0x6580: "MT6580", 0x6582: "MT6582", 0x6592: "MT6592", 0x0321: "MT6735/MT6737",
    0x0335: "MT6737M", 0x0326: "MT6755 (Helio P10)", 0x0551: "MT6757 (Helio P20)", 0x0699: "MT6739",
    0x0690: "MT6763 (Helio P23)", 0x0707: "MT6768/MT6769 (Helio P65/G85)", 0x0766: "MT6765 (Helio P35)",
    0x0717: "MT6761 (Helio A22)", 0x0788: "MT6771 (Helio P60/P70)", 0x0725: "MT6779 (Helio P90)",
    0x0813: "MT6785 (Helio G90)", 0x0816: "MT6885 (Dimensity 1000)", 0x0886: "MT6873 (Dimensity 800)",
    0x0989: "MT6833 (Dimensity 700)", 0x0996: "MT6853 (Dimensity 720)", 0x0950: "MT6893 (Dimensity 1200)",
    0x1066: "MT6781 (Helio G96)", 0x0601: "MT6750", 0x0279: "MT6797 (Helio X20)", 0x0562: "MT6799 (Helio X30)",
    0x1172: "MT6895 (Dimensity 8100)", 0x0907: "MT6983 (Dimensity 9000)",
    0x0959: "MT6877 (Dimensity 900)", 0x1129: "MT6855 (Dimensity 930)", 0x1208: "MT6789 (Helio G99)",
    0x0337: "MT6753", 0x0633: "MT6570", 0x0688: "MT6758", 0x0930: "MT8195", 0x6516: "MT6516",
    0x6575: "MT6575/MT6577", 0x6583: "MT6589", 0x6595: "MT6595", 0x8135: "MT8135", 0x8167: "MT8167",
    0x8173: "MT8173", 0x8176: "MT8176",
    0x6261: "MT6261", 0x2601: "MT2601", 0x8127: "MT8127", 0x8163: "MT8163", 0x0908: "MT8696",
}


def chipset_from_hwcode(code: int) -> str:
    return HW_CODES.get(code & 0xFFFF, f"nieznany (HW code 0x{code:04x})")


def match_props(hw: str) -> str:
    m = re.search(r"\b(mt\d{4}[a-z]?)\b", hw)
    if m:
        return m.group(1).upper()
    if "mediatek" in hw or "helio" in hw or "dimensity" in hw:
        return "MediaTek (model nieustalony)"
    return ""
