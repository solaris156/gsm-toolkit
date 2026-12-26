"""Obsługa pamięci: eMMC/UFS (przez ADB sysfs, EDL, mtkclient), NAND/NOR/SPI (flashrom, CH341), EEPROM (i2c-tools, ch341eeprom).

eMMC/UFS: odczyt identyfikacji (CID/CSD, producent, rozmiar, life-time) z /sys przez ADB.
SPI/NOR/EEPROM: wymaga programatora (np. CH341A) — NIETESTOWANE ze sprzętem.
"""
from __future__ import annotations

import re
from pathlib import Path

from gsm_toolkit.core.safety import OpContext, backup_path, write_backup_meta
from gsm_toolkit.core.tools import TOOLS, run

EMMC_MANUFACTURERS = {0x15: "Samsung", 0x90: "SK Hynix", 0x13: "Micron", 0x45: "SanDisk/WD", 0x11: "Toshiba/Kioxia",
                      0x70: "Kingston", 0x88: "Foresee", 0xD6: "Foresee", 0x9B: "YMTC", 0xFE: "Micron", 0x32: "Phison",
                      0x8F: "UNIC", 0xF4: "Biwin"}
UFS_VENDORS = {"SAMSUNG": "Samsung", "SKHYNIX": "SK Hynix", "MICRON": "Micron", "KIOXIA": "Kioxia", "TOSHIBA": "Toshiba",
               "WDC": "Western Digital", "YMTC": "YMTC"}
LIFE_TIME = {0x01: "0-10%", 0x02: "10-20%", 0x03: "20-30%", 0x04: "30-40%", 0x05: "40-50%", 0x06: "50-60%",
             0x07: "60-70%", 0x08: "70-80%", 0x09: "80-90%", 0x0A: "90-100%", 0x0B: "przekroczony"}


def parse_emmc_cid(cid: str) -> dict:
    """Dekoduje rejestr CID eMMC (32 znaki hex)."""
    c = cid.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{32}", c):
        return {"błąd": "Nieprawidłowy CID"}
    b = bytes.fromhex(c)
    mid = b[0]
    name = b[3:9].decode("ascii", "replace").strip()
    prv = b[9]
    psn = int.from_bytes(b[10:14], "big")
    mdt = b[14]
    return {"producent_id": f"0x{mid:02x}", "producent": EMMC_MANUFACTURERS.get(mid, "nieznany"),
            "produkt": name, "rewizja": f"{prv >> 4}.{prv & 0xF}", "numer_seryjny": f"0x{psn:08x}",
            "data_produkcji": f"{(mdt & 0xF):02d}/{1997 + (mdt >> 4)} (lub +16 lat dla eMMC 4.41+)"}


def parse_life_time(text: str) -> dict:
    vals = re.findall(r"0x([0-9a-fA-F]{2})", text)
    if len(vals) >= 2:
        a, b = int(vals[0], 16), int(vals[1], 16)
        return {"zużycie_typ_A": LIFE_TIME.get(a, f"0x{a:02x}"), "zużycie_typ_B": LIFE_TIME.get(b, f"0x{b:02x}")}
    return {}


def parse_pre_eol(text: str) -> str:
    m = re.search(r"0x([0-9a-fA-F]{2})", text)
    return {1: "normalny", 2: "ostrzeżenie (80% bloków zapasowych)", 3: "krytyczny"}.get(int(m.group(1), 16), "?") if m else ""


def memory_info_adb(adb) -> dict:
    """Identyfikacja pamięci przez ADB (sysfs, bez roota w większości przypadków)."""
    script = ("for d in /sys/block/mmcblk0/device /sys/class/mmc_host/mmc0/mmc0:0001; do "
              "[ -d $d ] && for f in name cid csd manfid oemid date life_time pre_eol_info fwrev type; do "
              "[ -f $d/$f ] && echo \"emmc.$f=$(cat $d/$f 2>/dev/null)\"; done; done; "
              "for d in /sys/class/scsi_device/0:0:0:0/device /sys/block/sda/device; do "
              "[ -d $d ] && for f in vendor model rev; do [ -f $d/$f ] && echo \"ufs.$f=$(cat $d/$f 2>/dev/null)\"; done; done; "
              "for f in /sys/devices/platform/soc/*ufshc*/health_descriptor/life_time_estimation_a "
              "/sys/devices/platform/soc/*ufshc*/health_descriptor/life_time_estimation_b "
              "/sys/devices/platform/soc/*ufshc*/string_descriptors/manufacturer_name "
              "/sys/devices/platform/soc/*ufshc*/string_descriptors/product_name; do "
              "[ -f $f ] && echo \"ufshc.$(basename $f)=$(cat $f 2>/dev/null)\"; done; "
              "cat /proc/partitions 2>/dev/null | awk 'NR>2 && ($4==\"mmcblk0\"||$4==\"sda\"||$4==\"sdb\"||$4==\"sdc\") {print \"blk.\"$4\"=\"$3}'; "
              "getprop ro.boot.bootdevice | sed 's/^/prop.bootdevice=/'")
    out = adb.shell(script, timeout=30)
    return parse_memory_info(out)


def parse_memory_info(out: str) -> dict:
    raw: dict[str, str] = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            raw[k.strip()] = v.strip()
    res: dict = {"surowe": raw}
    if any(k.startswith("emmc.") for k in raw):
        res["typ"] = "eMMC"
        if raw.get("emmc.cid"):
            res["cid"] = parse_emmc_cid(raw["emmc.cid"])
        res["nazwa"] = raw.get("emmc.name", "")
        res["firmware"] = raw.get("emmc.fwrev", "")
        if raw.get("emmc.life_time"):
            res.update(parse_life_time(raw["emmc.life_time"]))
        if raw.get("emmc.pre_eol_info"):
            res["pre_EOL"] = parse_pre_eol(raw["emmc.pre_eol_info"])
        if raw.get("blk.mmcblk0"):
            res["rozmiar_GB"] = round(int(raw["blk.mmcblk0"]) * 1024 / 1e9, 2)
    elif any(k.startswith(("ufs.", "ufshc.")) for k in raw) or "ufs" in raw.get("prop.bootdevice", "").lower():
        res["typ"] = "UFS"
        vendor = raw.get("ufs.vendor") or raw.get("ufshc.manufacturer_name", "")
        res["producent"] = UFS_VENDORS.get(vendor.upper().replace(" ", ""), vendor)
        res["model"] = raw.get("ufs.model") or raw.get("ufshc.product_name", "")
        res["firmware"] = raw.get("ufs.rev", "")
        lt = " ".join(raw.get(f"ufshc.life_time_estimation_{x}", "") for x in "ab")
        if lt.strip():
            res.update(parse_life_time(lt))
        total = sum(int(v) for k, v in raw.items() if k.startswith("blk.sd") and v.isdigit())
        if total:
            res["rozmiar_GB"] = round(total * 1024 / 1e9, 2)
    else:
        res["typ"] = "nieustalony"
    return res


def verify_structure(gpt_table, memory_size: int | None = None) -> dict:
    """Weryfikacja struktury pamięci: CRC GPT, nakładanie partycji, kluczowe partycje Androida."""
    from gsm_toolkit.storage.gpt import analyze
    names = {p.name.lower() for p in gpt_table.partitions}
    base = {n[:-2] if n.endswith(("_a", "_b")) else n for n in names}
    required = ["boot", "system", "vbmeta", "userdata"]
    missing = [r for r in required if r not in base and not (r == "system" and "super" in base)]
    issues = analyze(gpt_table, memory_size)
    if missing:
        issues.append("Brak typowych partycji: " + ", ".join(missing))
    return {"A/B": any(n.endswith("_a") for n in names), "dynamiczne_partycje": "super" in base,
            "liczba_partycji": len(gpt_table.partitions), "problemy": issues, "ok": not issues}


# --- SPI / NOR / NAND / EEPROM -------------------------------------------------------------------
def flashrom_probe(programmer: str = "ch341a_spi") -> dict:
    out = run(TOOLS["flashrom"].require() + ["-p", programmer], timeout=120, check=False)
    chips = re.findall(r'Found (.+?) flash chip "(.+?)" \((\d+) kB', out)
    return {"programator": programmer, "układy": [{"producent": a, "model": b, "kB": int(c)} for a, b, c in chips],
            "wyjście": out[-2000:]}


def flashrom_read(out: Path, ctx: OpContext, programmer: str = "ch341a_spi", chip: str = "") -> Path:
    cmd = TOOLS["flashrom"].require() + ["-p", programmer, "-r", str(out)] + (["-c", chip] if chip else [])
    run(cmd, timeout=1800, on_line=ctx.log, cancel=ctx.cancel)
    write_backup_meta(out, ctx.device_serial or "spi", "spi_flash", {"programmer": programmer, "chip": chip})
    return out


def flashrom_write(image: Path, ctx: OpContext, programmer: str = "ch341a_spi", chip: str = "") -> str:
    if ctx.auto_backup:
        b = backup_path(ctx.device_serial or "spi", "spi_before_write", ".bin")
        ctx.step(f"Kopia SPI przed zapisem → {b}")
        if not ctx.dry_run:
            flashrom_read(b, ctx, programmer, chip)
    if not ctx.guard(f"Zapis SPI/NOR {image.name} programatorem {programmer}"):
        return "dry-run"
    cmd = TOOLS["flashrom"].require() + ["-p", programmer, "-w", str(image)] + (["-c", chip] if chip else [])
    return run(cmd, timeout=3600, on_line=ctx.log, cancel=ctx.cancel)


def eeprom_read_ch341(chip: str, out: Path, ctx: OpContext) -> Path:
    """EEPROM 24Cxx przez programator CH341 (ch341eeprom)."""
    run(TOOLS["ch341eeprom"].require() + ["-s", chip, "-r", str(out)], timeout=300, on_line=ctx.log)
    write_backup_meta(out, ctx.device_serial or "eeprom", "eeprom", {"chip": chip})
    return out


def eeprom_write_ch341(chip: str, image: Path, ctx: OpContext) -> str:
    if ctx.auto_backup and not ctx.dry_run:
        eeprom_read_ch341(chip, backup_path(ctx.device_serial or "eeprom", f"{chip}_before", ".bin"), ctx)
    if not ctx.guard(f"Zapis EEPROM {chip} z {image.name}"):
        return "dry-run"
    return run(TOOLS["ch341eeprom"].require() + ["-s", chip, "-w", str(image)], timeout=300, on_line=ctx.log)


def i2c_dump(bus: int, address: int) -> str:
    """Zrzut EEPROM/układu na magistrali I2C (i2cdump, tylko odczyt)."""
    return run(["i2cdump", "-y", str(bus), hex(address)], timeout=60)


def nand_info_mtk(mtk) -> dict:
    """NAND/eMMC/UFS przez mtkclient (target config + GPT)."""
    return mtk.target_config()


MEMORY_SUPPORT = {
    "eMMC": "ADB sysfs (identyfikacja, zużycie), EDL/mtkclient/spd_dump (odczyt/zapis partycji), dd przez root.",
    "UFS": "ADB sysfs (identyfikacja), EDL --memory=ufs, mtkclient; LUN-y przez EDL.",
    "NAND": "Starsze MTK/Unisoc przez mtkclient/spd_dump; surowy NAND — programator zewnętrzny.",
    "NOR": "flashrom z programatorem SPI (CH341A, FT2232, Raspberry Pi linux_spi).",
    "SPI Flash": "flashrom (-p ch341a_spi / linux_spi:dev=/dev/spidev0.0).",
    "EEPROM": "ch341eeprom (24Cxx) oraz i2cdump (i2c-tools) do odczytu.",
}
