"""Rozpoznawanie plików firmware, rozpakowywanie archiwów, automatyczne rozpoznawanie wersji i zgodności."""
from __future__ import annotations

import re
import struct
import tarfile
import zipfile
from pathlib import Path

from gsm_toolkit.firmware import kdz, lz4util, ofp, sparse

MAGICS = [
    (b"CrAU", "payload.bin (Android A/B OTA)"),
    (b"ANDROID!", "Android boot image"),
    (b"VNDRBOOT", "Android vendor_boot image"),
    (b"AVB0", "vbmeta (Android Verified Boot)"),
    (b"\x7fELF", "ELF (programmer/loader/bootloader)"),
    (b"MTK_BLOADER", "MediaTek preloader/bootloader"),
    (b"BFBF", "MediaTek preloader (EMMC_BOOT)"),
    (b"OPPOENCRYPT!", "OPPO OZIP (szyfrowany)"),
    (b"PK\x03\x04", "ZIP"),
    (b"\x1f\x8b", "GZIP/TGZ"),
    (b"\xfd7zXZ", "XZ"),
    (b"BZh", "BZIP2"),
    (b"7z\xbc\xaf", "7-Zip"),
    (b"Rar!", "RAR"),
    (b"\x28\xb5\x2f\xfd", "Zstandard"),
    (b"EFI PART", "GPT (bez MBR)"),
    (b"\x12\x34\x98\x76"[::-1], "Samsung PIT"),
    (b"\xe2\xe1\xf5\xe0", "EROFS (superblok na 1024)"),
]


def identify(path: str | Path) -> dict:
    p = Path(path)
    with open(p, "rb") as f:
        head = f.read(0x1200)
    name = p.name.lower()
    res: dict = {"plik": p.name, "rozmiar": p.stat().st_size, "typ": "nieznany", "szczegóły": {}}
    if sparse.is_sparse(p):
        res["typ"] = "Android sparse image"
        res["szczegóły"] = sparse.info(p)
        return res
    k = kdz.detect(p)
    if k:
        res["typ"] = f"LG {k}"
        return res
    lz = lz4util.detect(p)
    if lz:
        res["typ"] = f"LZ4 ({lz})"
        return res
    if len(head) >= 0x440 and struct.unpack_from("<H", head, 0x438)[0] == 0xEF53:
        res["typ"] = "EXT4/EXT2/3 image"
        return res
    if len(head) >= 0x400 + 4 and head[0x400:0x404] == b"\xe2\xe1\xf5\xe0":
        res["typ"] = "EROFS image"
        return res
    if len(head) >= 0x404 and head[0x400:0x404] == b"\x10\x20\xf5\xf2":
        res["typ"] = "F2FS image"
        return res
    if len(head) >= 0x208 and head[0x200:0x208] == b"EFI PART":
        res["typ"] = "Obraz dysku z GPT (MBR ochronny + GPT)"
        return res
    if head[0x1000:0x1008] == b"EFI PART":
        res["typ"] = "GPT (sektor 4096, UFS)"
        return res
    if len(head) >= 0x1004 and head[0x1000:0x1004] == b"\x67\x44\x6c\x61":
        res["typ"] = "super.img (LP metadata — dynamiczne partycje)"
        return res
    if name.endswith(".app") or head[92:96] == struct.pack("<I", 0xA55AAA55):
        res["typ"] = "Huawei UPDATE.APP"
        return res
    if head[:8] == "BP_R".encode("utf-16-le"):
        res["typ"] = "Unisoc PAC"
        return res
    for magic, label in MAGICS:
        if head.startswith(magic):
            res["typ"] = label
            break
    if res["typ"] == "ZIP":
        res["szczegóły"] = inspect_zip(p)
        res["typ"] = res["szczegóły"].get("rodzaj", "ZIP")
    elif res["typ"] == "nieznany":
        if name.endswith((".tar.md5", ".tar")) and _is_tar(p):
            res["typ"] = "Samsung TAR.MD5 (Odin)" if name.endswith(".md5") else "TAR"
        elif "scatter" in name and name.endswith(".txt"):
            res["typ"] = "MediaTek scatter"
        elif name.endswith(".xml") and b"<data" in head and b"<program" in head:
            res["typ"] = "Qualcomm rawprogram XML"
        elif name.endswith(".xml") and b"<patches" in head:
            res["typ"] = "Qualcomm patch XML"
        elif name.endswith(".xml") and (b"<flashing" in head or b"<step " in head):
            res["typ"] = "Motorola flashfile/servicefile XML"
        elif name.endswith(".ofp"):
            res["typ"] = "OPPO/Realme OFP"
            res["szczegóły"] = ofp.detect(p)
        elif name.endswith(".nb0"):
            res["typ"] = "Nokia NB0"
        elif name in ("flash_all.sh", "flash_all.bat", "flash_all_except_storage.sh"):
            res["typ"] = "Xiaomi skrypt fastboot"
        elif name.endswith(".img"):
            res["typ"] = "Obraz RAW (IMG)"
        elif name.endswith(".pit"):
            res["typ"] = "Samsung PIT"
    return res


def _is_tar(p: Path) -> bool:
    try:
        with tarfile.open(p, "r:"):
            return True
    except (tarfile.TarError, OSError):
        return False


def inspect_zip(p: Path) -> dict:
    with zipfile.ZipFile(p) as z:
        names = z.namelist()
        lower = [n.lower() for n in names]
        info: dict = {"plików": len(names)}
        if "payload.bin" in lower:
            info["rodzaj"] = "OTA A/B (payload.bin)"
        elif any(n.endswith("meta-inf/com/google/android/update-binary") for n in lower):
            info["rodzaj"] = "OTA/recovery ZIP (update-binary) — sideload"
        elif any(Path(n).name.startswith(("ap_", "bl_", "cp_", "csc_", "home_csc_")) for n in lower):
            info["rodzaj"] = "Samsung firmware (pakiet Odin)"
        elif "android-info.txt" in lower:
            info["rodzaj"] = "Obrazy fastboot (fastboot update)"
        elif any(n.endswith(".ofp") for n in lower):
            info["rodzaj"] = "OPPO/Realme (OFP w ZIP)"
        elif any("scatter" in n and n.endswith(".txt") for n in lower):
            info["rodzaj"] = "MediaTek SP Flash Tool"
        elif any(Path(n).name.startswith("rawprogram") for n in lower):
            info["rodzaj"] = "Qualcomm QFIL/EDL"
        elif any(n.endswith("update.app") for n in lower):
            info["rodzaj"] = "Huawei (UPDATE.APP)"
        elif any(n.endswith(".pac") for n in lower):
            info["rodzaj"] = "Unisoc (PAC w ZIP)"
        elif any(n.endswith(("flash_all.sh", "flash_all.bat")) for n in lower):
            info["rodzaj"] = "Xiaomi fastboot ROM"
        else:
            info["rodzaj"] = "ZIP"
        for cand in ("META-INF/com/android/metadata", "META-INF/com/android/metadata.pb"):
            if cand in names and not cand.endswith(".pb"):
                info["metadata"] = parse_ota_metadata(z.read(cand).decode(errors="replace"))
        for cand in ("system/build.prop", "android-info.txt"):
            if cand in names:
                info[cand] = z.read(cand).decode(errors="replace")[:4000]
        info["lista"] = names[:200]
    return info


def parse_ota_metadata(text: str) -> dict:
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)


def extract_archive(path: str | Path, outdir: str | Path, log=None) -> list[Path]:
    """Rozpakowywanie archiwów: ZIP, TAR/TAR.MD5/TGZ, LZ4, payload.bin, PAC, KDZ, UPDATE.APP, NB0, sparse."""
    from gsm_toolkit.firmware import pac, payload, tar_md5, vendor_formats

    p, outdir = Path(path), Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    kind = identify(p)["typ"]
    if kind.startswith("payload.bin"):
        return payload.Payload(p).extract(outdir, log=log)
    if kind.startswith("OTA A/B"):
        return payload.Payload.from_zip(p).extract(outdir, log=log)
    if kind == "Unisoc PAC":
        return pac.PacFile(p).extract_all(outdir, log=log)
    if kind.startswith("LG KDZ"):
        return kdz.extract_records(p, outdir)
    if kind == "Huawei UPDATE.APP":
        return vendor_formats.huawei_app_extract(p, outdir)
    if kind == "Nokia NB0":
        return vendor_formats.nb0_extract(p, outdir)
    if kind.startswith("LZ4"):
        return [lz4util.decompress_file(p, outdir / p.name.removesuffix(".lz4"))]
    if kind == "Android sparse image":
        return [sparse.unsparse(p, outdir / (p.stem + ".raw.img"))]
    if kind.startswith(("Samsung TAR", "TAR")):
        return tar_md5.extract(p, outdir, log=log)
    if zipfile.is_zipfile(p):
        with zipfile.ZipFile(p) as z:
            for m in z.infolist():
                target = (outdir / m.filename).resolve()
                if not str(target).startswith(str(outdir.resolve())):
                    raise ValueError(f"Niebezpieczna ścieżka w archiwum: {m.filename}")
            z.extractall(outdir)
            return [outdir / n for n in z.namelist() if not n.endswith("/")]
    if tarfile.is_tarfile(p):
        with tarfile.open(p) as tf:
            if hasattr(tarfile, "data_filter"):
                tf.extractall(outdir, filter="data")
            else:  # pragma: no cover
                tf.extractall(outdir)
            return [outdir / m.name for m in tf.getmembers() if m.isfile()]
    raise ValueError(f"Nie można rozpakować typu: {kind}")


# ------------------------------------------------ wersje i zgodność --------
def detect_version(path: str | Path) -> dict:
    """Automatyczne rozpoznawanie wersji firmware z nazwy pliku i metadanych."""
    from gsm_toolkit.firmware.tar_md5 import parse_samsung_version

    p = Path(path)
    res: dict = {"plik": p.name}
    sv = parse_samsung_version(p.name)
    if sv:
        res["samsung"] = sv
    m = re.search(r"(V?\d+\.\d+\.\d+\.\d+\.[A-Z]{4,}[A-Z]{2}(?:XM|MI|EU|IN|RU|TW|ID|TR)?)", p.name, re.I)
    if m:
        res["xiaomi_miui_hyperos"] = m.group(1)
    m = re.search(r"([A-Z]{3,5}\d{2}[A-Z]?_\d+\.\d+\.\d+(?:\.\d+)*)", p.name)
    if m:
        res["build"] = m.group(1)
    if p.exists() and zipfile.is_zipfile(p):
        info = inspect_zip(p)
        md = info.get("metadata", {})
        for k in ("post-build", "post-build-incremental", "pre-device", "post-timestamp", "ota-type"):
            if k in md:
                res[k] = md[k]
        bp = info.get("system/build.prop", "")
        for key in ("ro.build.display.id", "ro.build.version.release", "ro.product.model", "ro.build.version.security_patch"):
            m2 = re.search(rf"^{re.escape(key)}=(.*)$", bp, re.M)
            if m2:
                res[key] = m2.group(1).strip()
    return res


def check_compatibility(path: str | Path, device: dict) -> dict:
    """Weryfikacja zgodności firmware z modelem (device: model, device/codename, platform, anti)."""
    ver = detect_version(path)
    issues, ok_checks = [], []
    model = (device.get("model") or "").upper().replace("SM-", "")
    codename = (device.get("device") or "").lower()
    if "samsung" in ver:
        fw_model = ver["samsung"]["model"].upper()
        (ok_checks if model and model.startswith(fw_model[:5]) else issues).append(f"Model Samsung: firmware {fw_model} / urządzenie {model or '?'}")
        dev_bl = device.get("bootloader", "")
        if dev_bl and len(dev_bl) > 5:
            try:
                dev_rev = dev_bl.upper().split("U")[-1][0] if "U" in dev_bl.upper()[5:] else dev_bl[-5]
                if ver["samsung"]["rewizja_bootloadera"] < dev_rev:
                    issues.append(f"Rewizja bootloadera firmware ({ver['samsung']['rewizja_bootloadera']}) niższa niż urządzenia ({dev_rev}) — downgrade niemożliwy")
            except IndexError:
                pass
    pre = ver.get("pre-device", "")
    if pre:
        (ok_checks if codename and codename in pre.lower().split(",") else issues).append(f"pre-device OTA: {pre} / urządzenie {codename or '?'}")
    if device.get("anti") is not None and ver.get("anti_rollback") is not None:
        if ver["anti_rollback"] < int(device["anti"]):
            issues.append("Anti-rollback firmware niższy niż urządzenia — flash zablokuje urządzenie!")
    if not issues and not ok_checks:
        issues.append("Brak danych do jednoznacznej weryfikacji — sprawdź model ręcznie.")
    return {"zgodny": not issues, "zgodności": ok_checks, "problemy": issues, "wersja": ver}
