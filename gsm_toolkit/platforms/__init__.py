"""Obsługa platform sprzętowych (Qualcomm, MediaTek, Unisoc, Samsung) i firmware producentów."""


def identify_platform(props: dict) -> dict:
    """Rozpoznaje platformę SoC na podstawie właściwości Androida (getprop)."""
    from gsm_toolkit.platforms import mediatek, qualcomm, unisoc
    hw = " ".join(str(props.get(k, "")) for k in (
        "ro.board.platform", "ro.hardware", "ro.soc.manufacturer", "ro.soc.model", "ro.chipname",
        "ro.hardware.chipname", "ro.product.board")).lower()
    for mod in (qualcomm, mediatek, unisoc):
        name = mod.match_props(hw)
        if name:
            return {"platform": mod.PLATFORM, "chipset": name}
    if "exynos" in hw or "universal" in hw or hw.strip().startswith("s5e"):
        return {"platform": "Samsung Exynos", "chipset": hw.split()[0] if hw.split() else ""}
    if "kirin" in hw or "hi3" in hw or "hi6" in hw:
        return {"platform": "HiSilicon Kirin", "chipset": hw.split()[0]}
    if "tensor" in hw or "gs101" in hw or "gs201" in hw or "zuma" in hw:
        return {"platform": "Google Tensor", "chipset": hw.split()[0]}
    return {"platform": "nieznana", "chipset": hw.split()[0] if hw.split() else ""}
