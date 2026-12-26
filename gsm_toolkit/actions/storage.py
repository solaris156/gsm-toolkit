"""Pamięć i partycje."""
from __future__ import annotations

from pathlib import Path

from gsm_toolkit.actions.base import (DEVICE, EXTERNAL, FULL, HARDWARE, LOADER_PARAMS, Action, Param, RunCtx,
                                      make_tool, names_param, out_dir)

S = "storage"
SRC = Param("source", "Źródło", "choice", "plik", ["plik", "urządzenie (ADB root)"])
GPTFILE = Param("path", "Plik GPT / zrzut pamięci (dla źródła 'plik')", "file")
METHOD = Param("method", "Metoda", "choice", "adb", ["adb", "edl", "mtk", "unisoc"])


def _tables(c: RunCtx) -> dict:
    from gsm_toolkit.storage.gpt import parse_gpt_file
    if c.p("source", "plik") == "plik":
        return {"plik": parse_gpt_file(c.path("path")).to_dict()}
    from gsm_toolkit.storage.partitions import read_gpt_adb
    return read_gpt_adb(c.adb, c.op)


def _gpt(c: RunCtx):
    return _tables(c)


def _analyze(c: RunCtx):
    from gsm_toolkit.storage.gpt import analyze, parse_gpt_file
    if c.p("source", "plik") == "plik":
        p = c.path("path")
        t = parse_gpt_file(p)
        return {"partycje": len(t.partitions), "uwagi": analyze(t, p.stat().st_size) or ["Brak problemów."]}
    return _tables(c)


def _table(c: RunCtx):
    """Nazwy, rozmiary, adresy partycji."""
    from gsm_toolkit.storage.gpt import parse_gpt_file
    if c.p("source", "plik") == "plik":
        t = parse_gpt_file(c.path("path"))
        return [{"nazwa": p.name, "pierwszy_LBA": p.first_lba, "adres": hex(p.offset), "rozmiar": p.size,
                 "rozmiar_MiB": round(p.size / 1048576, 2)} for p in t.partitions]
    from gsm_toolkit.storage.partitions import list_partitions_adb
    return list_partitions_adb(c.adb)


def _read(c: RunCtx):
    from gsm_toolkit.storage.partitions import backup_partitions
    names = names_param(c)
    if not names:
        raise ValueError("Podaj nazwy partycji")
    m = c.p("method", "adb")
    return backup_partitions(make_tool(c, m), names, c.op, m)


def _write(c: RunCtx):
    from gsm_toolkit.core.safety import check_partition_write
    from gsm_toolkit.storage.partitions import write_partition_adb
    name, img, m = c.p("partition"), c.path("image"), c.p("method", "adb")
    if not name:
        raise ValueError("Podaj nazwę partycji")
    check_partition_write(name)
    if m == "fastboot":
        return c.fastboot.flash(name, img, c.op)
    if m == "adb":
        return write_partition_adb(c.adb, name, img, c.op)
    return make_tool(c, m).write_partition(name, img, c.op)


def _restore(c: RunCtx):
    from gsm_toolkit.storage.partitions import restore_partitions
    m = c.p("method", "fastboot")
    return restore_partitions(make_tool(c, m), c.path("folder"), c.op, m, names_param(c) or None)


def _compare(c: RunCtx):
    from gsm_toolkit.storage.images import compare
    return compare(c.path("a"), c.path("b"), progress=c.op.progress)


def _integrity(c: RunCtx):
    from gsm_toolkit.storage.images import verify_integrity
    return verify_integrity(c.path("path"), c.p("expected", ""))


def _raw(c: RunCtx):
    from gsm_toolkit.storage import images
    p, op = c.path("path"), c.p("op", "info")
    od = out_dir(c, "outdir", "raw")
    if op == "przytnij":
        return images.trim(p, od / (p.stem + "_trim" + p.suffix))
    if op == "podziel":
        return [str(x) for x in images.split(p, od, int(c.p("size", 64)) * 1048576)]
    if op == "wytnij region":
        return str(images.extract_region(p, od / f"{p.stem}_{c.p('offset', '0')}.bin",
                                         int(str(c.p("offset", "0")), 0), int(str(c.p("length", "0")), 0)))
    if op == "rozdziel pełny zrzut (GPT)":
        return [str(x) for x in images.split_full_dump(p, od)]
    if op == "konwertuj do RAW":
        return str(images.to_raw(p, od / (p.stem + ".raw")))
    return {"system_plików": images.fs_type(p), "rozmiar": p.stat().st_size}


def _mem_adb(c: RunCtx):
    from gsm_toolkit.storage.memory import memory_info_adb
    return memory_info_adb(c.adb)


def _nand(c: RunCtx):
    from gsm_toolkit.protocols.mtk import MtkClient
    from gsm_toolkit.storage.memory import MEMORY_SUPPORT, nand_info_mtk
    if c.p("query"):
        return nand_info_mtk(MtkClient(c.p("loader")))
    return {"NAND": MEMORY_SUPPORT["NAND"], "uwaga": "Zaznacz 'Odpytaj urządzenie', aby odczytać dane przez mtkclient."}


def _spi(c: RunCtx):
    from gsm_toolkit.storage import memory
    prog, op = c.p("programmer", "ch341a_spi"), c.p("op", "sonda")
    if op == "odczyt":
        return str(memory.flashrom_read(Path(c.p("out") or out_dir(c, "outdir", "spi") / "spi_dump.bin"), c.op, prog,
                                        c.p("chip", "")))
    if op == "zapis":
        return memory.flashrom_write(c.path("image"), c.op, prog, c.p("chip", ""))
    return memory.flashrom_probe(prog)


def _eeprom(c: RunCtx):
    from gsm_toolkit.storage import memory
    op = c.p("op", "odczyt")
    if op == "i2c dump":
        return memory.i2c_dump(int(c.p("bus", 1)), int(str(c.p("address", "0x50")), 0))
    if op == "zapis":
        return memory.eeprom_write_ch341(c.p("chip", "24c02"), c.path("image"), c.op)
    return str(memory.eeprom_read_ch341(c.p("chip", "24c02"), out_dir(c, "outdir", "eeprom") / "eeprom.bin", c.op))


def _ext4(c: RunCtx):
    from gsm_toolkit.storage.ext4 import Ext4Image
    img = Ext4Image(c.path("image"))
    try:
        return {"info": img.info(), "katalog": img.listdir(c.p("dir", "/"))}
    finally:
        img.close()


def _ext4_export(c: RunCtx):
    from gsm_toolkit.storage.ext4 import Ext4Image
    img = Ext4Image(c.path("image"))
    try:
        return [str(x) for x in img.export(c.p("target", "/"), out_dir(c, "outdir", "ext4_export"))]
    finally:
        img.close()


def _ext4_import(c: RunCtx):
    from gsm_toolkit.storage.ext4 import import_file
    return import_file(c.path("image"), c.path("local"), c.p("target", "/"), c.op)


def _damage(c: RunCtx):
    from gsm_toolkit.storage.images import damage_analysis
    return damage_analysis(c.path("path"), progress=c.op.progress)


def _structure(c: RunCtx):
    from gsm_toolkit.storage.gpt import parse_gpt_file
    from gsm_toolkit.storage.memory import verify_structure
    p = c.path("path")
    size = int(c.p("size", 0)) or p.stat().st_size
    return verify_structure(parse_gpt_file(p), size)


def _full(c: RunCtx):
    m = c.p("method", "edl")
    out = Path(c.p("out") or out_dir(c, "outdir", "full_dumps") / "full_flash.bin")
    if m == "edl":
        return make_tool(c, "edl").read_full_flash(out, c.op)
    if m == "mtk":
        return make_tool(c, "mtk").read_full(out, c.op)
    if m == "spi":
        from gsm_toolkit.storage.memory import flashrom_read
        return str(flashrom_read(out, c.op, c.p("programmer", "ch341a_spi")))
    raise ValueError("Pełny obraz: edl | mtk | spi")


FILE = Param("path", "Plik obrazu", "file", required=True)
OUT = Param("outdir", "Katalog docelowy", "dir")

ACTIONS = [
    Action("st.gpt", S, "Odczyt tablicy GPT", _gpt, [SRC, GPTFILE], status=FULL,
           description="Plik: czysty Python. Urządzenie: wymaga roota (dd).", covers=["Odczyt tablicy GPT."],
           module="storage.gpt, storage.partitions.read_gpt_adb"),
    Action("st.analyze", S, "Analiza struktury partycji", _analyze, [SRC, GPTFILE], status=FULL,
           covers=["Analiza struktury partycji."], module="storage.gpt.analyze"),
    Action("st.table", S, "Nazwy, rozmiary i adresy partycji", _table, [SRC, GPTFILE], status=FULL,
           covers=["Wyświetlanie nazw partycji.", "Wyświetlanie rozmiarów partycji.", "Wyświetlanie adresów partycji."],
           module="storage.gpt, storage.partitions.list_partitions_adb"),
    Action("st.read", S, "Odczyt obrazów partycji", _read,
           [Param("partitions", "Partycje", required=True, placeholder="boot, dtbo"), METHOD] + LOADER_PARAMS,
           status=DEVICE, description="ADB (root) lub EDL/MTK/Unisoc przez narzędzia open-source. Zapis do katalogu kopii + manifest.",
           covers=["Odczyt obrazów partycji.", "Tworzenie kopii zapasowych partycji."],
           module="storage.partitions.backup_partitions"),
    Action("st.write", S, "Zapis obrazu partycji", _write,
           [Param("partition", "Partycja", required=True), Param("image", "Obraz", "file", required=True),
            Param("method", "Metoda", "choice", "fastboot", ["fastboot", "adb", "edl", "mtk", "unisoc"])] + LOADER_PARAMS,
           dangerous=True, status=DEVICE, description="Automatyczna kopia przed zapisem (ADB/EDL/MTK). FRP/persist zablokowane.",
           covers=["Zapis obrazów partycji."], module="storage.partitions, protocols.*"),
    Action("st.restore", S, "Przywracanie partycji z kopii", _restore,
           [Param("folder", "Katalog kopii (manifest.json)", "dir", required=True),
            Param("partitions", "Tylko partycje (opcjonalnie)"),
            Param("method", "Metoda", "choice", "fastboot", ["fastboot", "adb", "edl", "mtk", "unisoc"])] + LOADER_PARAMS,
           dangerous=True, status=DEVICE, description="Weryfikacja sum i numeru seryjnego przed przywróceniem.",
           covers=["Przywracanie partycji."], module="storage.partitions.restore_partitions"),
    Action("st.compare", S, "Porównywanie obrazów", _compare,
           [Param("a", "Obraz A", "file", required=True), Param("b", "Obraz B", "file", required=True)], status=FULL,
           covers=["Porównywanie obrazów partycji."], module="storage.images.compare"),
    Action("st.integrity", S, "Weryfikacja integralności obrazu", _integrity,
           [FILE, Param("expected", "Oczekiwany SHA-256/MD5 (opcjonalnie)")], status=FULL,
           covers=["Weryfikacja integralności obrazów."], module="storage.images.verify_integrity"),
    Action("st.raw", S, "Obrazy RAW (przycinanie, podział, regiony)", _raw,
           [FILE, Param("op", "Operacja", "choice", "info",
                        ["info", "przytnij", "podziel", "wytnij region", "rozdziel pełny zrzut (GPT)", "konwertuj do RAW"]),
            Param("size", "Rozmiar części [MiB]", "int", 64), Param("offset", "Offset (np. 0x1000)"),
            Param("length", "Długość (np. 0x4000)"), OUT],
           status=FULL, covers=["Zarządzanie obrazami RAW."], module="storage.images"),
    Action("st.emmc", S, "Pamięć eMMC / UFS (identyfikacja, zużycie)", _mem_adb, status=DEVICE,
           description="CID/CSD, producent, life_time, pre_eol (eMMC) oraz vendor/model/health (UFS) z sysfs.",
           covers=["Obsługa pamięci eMMC.", "Obsługa pamięci UFS."], module="storage.memory.memory_info_adb"),
    Action("st.nand", S, "Pamięć NAND (MTK)", _nand,
           [Param("query", "Odpytaj urządzenie (mtkclient)", "bool", False), Param("loader", "DA loader", "file")],
           status=EXTERNAL, covers=["Obsługa pamięci NAND."], module="storage.memory.nand_info_mtk (mtkclient)"),
    Action("st.spi", S, "Pamięć NOR / SPI Flash (programator)", _spi,
           [Param("op", "Operacja", "choice", "sonda", ["sonda", "odczyt", "zapis"]),
            Param("programmer", "Programator flashrom", default="ch341a_spi"), Param("chip", "Układ (opcjonalnie)"),
            Param("image", "Obraz do zapisu", "file"), Param("out", "Plik wynikowy", "save"), OUT],
           dangerous=True, status=HARDWARE, description="Wymaga programatora (np. CH341A) i flashrom.",
           covers=["Obsługa pamięci NOR.", "Obsługa pamięci SPI Flash."], module="storage.memory (flashrom)"),
    Action("st.eeprom", S, "Pamięć EEPROM (CH341A / I²C)", _eeprom,
           [Param("op", "Operacja", "choice", "odczyt", ["odczyt", "zapis", "i2c dump"]),
            Param("chip", "Układ", default="24c02"), Param("image", "Obraz do zapisu", "file"),
            Param("bus", "Magistrala I²C", "int", 1), Param("address", "Adres I²C", default="0x50"), OUT],
           dangerous=True, status=HARDWARE, covers=["Obsługa pamięci EEPROM."], module="storage.memory (ch341eeprom/i2c-tools)"),
    Action("st.ext4", S, "EXT4 — przeglądanie", _ext4,
           [Param("image", "Obraz EXT4 (raw)", "file", required=True), Param("dir", "Katalog", default="/")], status=FULL,
           covers=["Obsługa systemów EXT4.", "Przeglądanie systemu plików."], module="storage.ext4 (czysty Python)"),
    Action("st.ext4_export", S, "Eksport plików z partycji EXT4", _ext4_export,
           [Param("image", "Obraz EXT4", "file", required=True), Param("target", "Ścieżka w obrazie", default="/"), OUT],
           status=FULL, covers=["Eksportowanie plików z partycji."], module="storage.ext4.Ext4Image.export"),
    Action("st.ext4_import", S, "Import pliku do obrazu EXT4", _ext4_import,
           [Param("image", "Obraz EXT4 (kopia robocza)", "file", required=True),
            Param("local", "Plik lokalny", "file", required=True), Param("target", "Ścieżka docelowa", default="/")],
           dangerous=True, status=EXTERNAL,
           description="Tylko na obrazie offline (debugfs), z kopią zapasową; nie na zamontowanych partycjach.",
           covers=["Importowanie plików do partycji w obsługiwanych warunkach."], module="storage.ext4.import_file (debugfs)"),
    Action("st.damage", S, "Analiza uszkodzeń partycji", _damage, [FILE], status=FULL,
           covers=["Analiza uszkodzeń partycji."], module="storage.images.damage_analysis"),
    Action("st.structure", S, "Weryfikacja struktury pamięci", _structure,
           [Param("path", "Zrzut z GPT", "file", required=True), Param("size", "Rozmiar pamięci [B] (opcjonalnie)", "int", 0)],
           status=FULL, covers=["Weryfikacja struktury pamięci."], module="storage.memory.verify_structure"),
    Action("st.full", S, "Pełny obraz pamięci", _full,
           [Param("method", "Metoda", "choice", "edl", ["edl", "mtk", "spi"]), Param("out", "Plik wynikowy", "save"), OUT,
            Param("programmer", "Programator (SPI)", default="ch341a_spi")] + LOADER_PARAMS,
           status=EXTERNAL, covers=["Tworzenie pełnych obrazów pamięci."],
           module="protocols.edl.read_full_flash, protocols.mtk.read_full, storage.memory"),
]
