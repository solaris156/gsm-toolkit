"""Kopie zapasowe i przywracanie."""
from __future__ import annotations

import time
from pathlib import Path

from gsm_toolkit.actions.base import (DEVICE, FULL, LOADER_PARAMS, Action, Param, RunCtx, make_tool, names_param,
                                      out_dir)

S = "backup"
FIRMWARE_PARTS = "boot, vendor_boot, init_boot, dtbo, vbmeta, vbmeta_system, recovery, super, system, vendor, product, " \
                 "abl, xbl, xbl_config, tz, hyp, aop, keymaster, devcfg, modem, dsp, preloader, lk, tee, md1img, scp, sspm"


def _fw_backup(c: RunCtx):
    from gsm_toolkit.storage.partitions import backup_partitions, list_partitions_adb
    m = c.p("method", "adb")
    wanted = names_param(c) or [x.strip() for x in FIRMWARE_PARTS.split(",")]
    if m == "adb":
        have = {p["nazwa"] for p in list_partitions_adb(c.adb)}
        variants = []
        for w in wanted:
            variants += [n for n in (w, f"{w}_a", f"{w}_b") if n in have]
        wanted = variants or wanted
    c.log(f"Partycje firmware do kopii: {', '.join(wanted)}")
    return backup_partitions(make_tool(c, m), wanted, c.op, m)


def _parts_backup(c: RunCtx):
    if not names_param(c):
        raise ValueError("Podaj nazwy partycji")
    return _fw_backup(c)


def _fw_restore(c: RunCtx):
    from gsm_toolkit.storage.partitions import restore_partitions
    m = c.p("method", "fastboot")
    return restore_partitions(make_tool(c, m), c.path("folder"), c.op, m, names_param(c) or None)


def _cfg_backup(c: RunCtx):
    from gsm_toolkit.android.system import backup_config
    out = Path(c.p("out") or out_dir(c, "outdir", "config_backups") / f"config_{c.serial or 'dev'}_{time.strftime('%Y%m%d-%H%M%S')}.json")
    return str(backup_config(c.adb, out, c.serial or ""))


def _cfg_restore(c: RunCtx):
    from gsm_toolkit.android.system import restore_config
    return restore_config(c.adb, c.path("backup"), c.op, bool(c.p("all_keys", False)))


def _user_data(c: RunCtx):
    from gsm_toolkit.android.system import backup_user_data
    folders = names_param(c, "folders") or None
    return backup_user_data(c.adb, out_dir(c, "outdir", "user_data") / (c.serial or "dev"), folders, c.op)


def _logs(c: RunCtx):
    from gsm_toolkit.android.system import export_service_logs
    od = out_dir(c, "outdir", "service_logs") / f"{c.serial or 'dev'}_{time.strftime('%Y%m%d-%H%M%S')}"
    return [str(p) for p in export_service_logs(c.adb, od)]


def _import(c: RunCtx):
    from gsm_toolkit.storage.partitions import import_backup
    return str(import_backup(c.path("src")))


def _verify(c: RunCtx):
    from gsm_toolkit.storage.partitions import verify_backup
    return verify_backup(c.path("folder"))


def _compare(c: RunCtx):
    from gsm_toolkit.storage.partitions import compare_backups
    return compare_backups(c.path("a"), c.path("b"))


def _archive(c: RunCtx):
    from gsm_toolkit.core.paths import backup_dir
    from gsm_toolkit.storage.partitions import archive_service_data
    folder = Path(c.p("folder") or backup_dir())
    out = Path(c.p("out")) if c.p("out") else None
    return str(archive_service_data(folder, out))


METHOD_R = Param("method", "Metoda", "choice", "adb", ["adb", "edl", "mtk", "unisoc"])
METHOD_W = Param("method", "Metoda", "choice", "fastboot", ["fastboot", "adb", "edl", "mtk", "unisoc"])
FOLDER = Param("folder", "Katalog kopii", "dir", required=True)

ACTIONS = [
    Action("bk.fw", S, "Kopia firmware (partycje systemowe)", _fw_backup,
           [Param("partitions", "Partycje (puste = typowy zestaw firmware)"), METHOD_R] + LOADER_PARAMS,
           status=DEVICE, description="Kopia z manifestem (SHA-256, numer seryjny). ADB wymaga roota.",
           covers=["Tworzenie kopii firmware."], module="storage.partitions.backup_partitions"),
    Action("bk.fw_restore", S, "Przywracanie firmware z kopii", _fw_restore,
           [FOLDER, Param("partitions", "Tylko partycje (opcjonalnie)"), METHOD_W] + LOADER_PARAMS,
           dangerous=True, status=DEVICE, covers=["Przywracanie firmware."], module="storage.partitions.restore_partitions"),
    Action("bk.parts", S, "Kopia wybranych partycji", _parts_backup,
           [Param("partitions", "Partycje", required=True), METHOD_R] + LOADER_PARAMS, status=DEVICE,
           covers=["Tworzenie kopii partycji."], module="storage.partitions.backup_partitions"),
    Action("bk.parts_restore", S, "Przywracanie partycji", _fw_restore,
           [FOLDER, Param("partitions", "Tylko partycje (opcjonalnie)"), METHOD_W] + LOADER_PARAMS,
           dangerous=True, status=DEVICE, covers=["Przywracanie partycji."], module="storage.partitions.restore_partitions"),
    Action("bk.cfg", S, "Kopia konfiguracji urządzenia", _cfg_backup,
           [Param("out", "Plik wynikowy (opcjonalnie)", "save", filter="JSON (*.json)")], status=DEVICE,
           covers=["Tworzenie kopii konfiguracji urządzenia."], module="android.system.backup_config"),
    Action("bk.cfg_restore", S, "Przywracanie konfiguracji", _cfg_restore,
           [Param("backup", "Plik kopii (JSON)", "file", filter="JSON (*.json)", required=True),
            Param("all_keys", "Wszystkie klucze (zamiast bezpiecznej listy)", "bool", False)],
           dangerous=True, status=DEVICE, covers=["Przywracanie konfiguracji urządzenia."],
           module="android.system.restore_config"),
    Action("bk.user", S, "Kopia danych użytkownika (/sdcard)", _user_data,
           [Param("folders", "Foldery (puste = DCIM, Pictures, Download, …)"), Param("outdir", "Katalog docelowy", "dir")],
           status=DEVICE, covers=["Tworzenie kopii dostępnych danych użytkownika."], module="android.system.backup_user_data"),
    Action("bk.logs", S, "Eksport logów serwisowych", _logs, [Param("outdir", "Katalog docelowy", "dir")], status=DEVICE,
           covers=["Eksportowanie logów serwisowych."], module="android.system.export_service_logs"),
    Action("bk.import", S, "Import kopii zapasowej", _import,
           [Param("src", "Katalog lub archiwum kopii", "file", required=True)], status=FULL,
           covers=["Importowanie kopii zapasowych."], module="storage.partitions.import_backup"),
    Action("bk.verify", S, "Weryfikacja kopii", _verify, [FOLDER], status=FULL,
           covers=["Weryfikacja kopii zapasowych."], module="storage.partitions.verify_backup"),
    Action("bk.compare", S, "Porównanie kopii", _compare,
           [Param("a", "Kopia A", "dir", required=True), Param("b", "Kopia B", "dir", required=True)], status=FULL,
           covers=["Porównywanie kopii zapasowych."], module="storage.partitions.compare_backups"),
    Action("bk.archive", S, "Archiwizacja danych serwisowych", _archive,
           [Param("folder", "Katalog (puste = katalog kopii)", "dir"), Param("out", "Archiwum (bez rozszerzenia)", "save")],
           status=FULL, covers=["Archiwizacja danych serwisowych."], module="storage.partitions.archive_service_data"),
]
