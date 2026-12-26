"""Unisoc / Spreadtrum: PAC w Pythonie, komunikacja przez spd_dump."""
from __future__ import annotations

from pathlib import Path

from gsm_toolkit.actions.base import DEVICE, EXTERNAL, FULL, NATIVE, Action, Param, RunCtx, names_param, out_dir

S = "unisoc"
PAC = Param("pac", "Plik PAC (źródło FDL1/FDL2)", "file", filter="PAC (*.pac)")
FDL = [Param("fdl1", "FDL1 (gdy brak PAC)", "file"), Param("fdl2", "FDL2 (gdy brak PAC)", "file")]


def _spd(c: RunCtx):
    from gsm_toolkit.protocols.unisoc import SpdDump
    if c.p("pac"):
        pac = c.path("pac")
        return SpdDump.from_pac(pac, out_dir(c, "workdir", "unisoc_work") / pac.stem)
    f1, f2 = c.p("fdl1"), c.p("fdl2")
    return SpdDump(Path(f1) if f1 else None, fdl2=Path(f2) if f2 else None)


def _chipset(c: RunCtx):
    from gsm_toolkit.platforms.unisoc import chipset_from_string, match_props
    if c.p("text"):
        return {"chipset": chipset_from_string(c.p("text")) or "nie rozpoznano"}
    if c.device.get("transport") == "adb":
        props = c.adb.getprop()
        hw = " ".join(props.get(k, "") for k in ("ro.board.platform", "ro.hardware", "ro.soc.model", "ro.product.board"))
        return {"chipset": match_props(hw) or "nie rozpoznano", "właściwości": hw}
    if c.p("pac"):
        from gsm_toolkit.firmware.pac import PacFile
        info = PacFile(c.path("pac")).info()
        return {"pac": info, "chipset": chipset_from_string(str(info)) or "nie rozpoznano"}
    raise ValueError("Podaj tekst/PAC lub podłącz urządzenie przez ADB")


def _download(c: RunCtx):
    from gsm_toolkit.core.tools import TOOLS
    from gsm_toolkit.protocols.modes import detect_all
    devs, errors = detect_all()
    return {"urządzenia": [d.to_dict() for d in devs if "unisoc" in d.mode or "spd" in d.mode] or
            "brak urządzenia 1782:4d00 (wyłącz telefon, przytrzymaj Vol-, podłącz USB)",
            "spd_dump": "dostępny" if TOOLS["spd_dump"].available() else TOOLS["spd_dump"].install_hint(),
            "błędy": errors}


VAGUE = ("nieznany", "Unisoc (model nieustalony)")


def bsl_info(c: RunCtx) -> dict:
    """Natywnie: wersja BootROM, chipset (wersja + nazwa produktu PAC), opcjonalnie FDL1/FDL2 do RAM."""
    from gsm_toolkit.platforms.unisoc import chipset_from_string
    from gsm_toolkit.protocols.native import unisoc_bsl
    fdl = None
    if c.p("pac"):
        fdl = unisoc_bsl.fdl_from_pac(c.path("pac"))
    elif c.p("fdl1"):
        fdl = {"fdl1": c.path("fdl1").read_bytes(), "fdl1_addr": unisoc_bsl.FDL1_DEFAULT_ADDR,
               "fdl2": c.path("fdl2").read_bytes() if c.p("fdl2") else None, "fdl2_addr": unisoc_bsl.FDL2_DEFAULT_ADDR}
    t = unisoc_bsl.open_spd_transport()
    try:
        cl = unisoc_bsl.BslClient(t, c.log)
        res = unisoc_bsl.bootrom_info(cl)
        if fdl and fdl.get("produkt"):
            res["produkt_pac"] = fdl["produkt"]
            if res["chipset"] in VAGUE:
                res["chipset"] = chipset_from_string(fdl["produkt"])
        if res["chipset"] in VAGUE:
            res["uwagi"] = "BootROM nie podaje modelu układu; wskaż PAC, by rozpoznać chipset z nazwy produktu."
        if c.p("load_fdl"):
            if not fdl:
                raise ValueError("Do wysłania FDL wskaż PAC albo pliki FDL1/FDL2")
            if not c.op.guard(f"Wysłanie FDL1 ({len(fdl['fdl1'])} B) i FDL2 do pamięci RAM urządzenia"):
                res["fdl"] = "dry-run"
                return res
            res["fdl"] = cl.load_fdl(fdl["fdl1"], fdl.get("fdl2"), fdl["fdl1_addr"], fdl["fdl2_addr"], c.op.progress)
        return res
    finally:
        t.close()


def _info(c: RunCtx):
    from gsm_toolkit.protocols.unisoc import parse_partition_list
    out = _spd(c).device_info(c.op)
    return {"partycje": parse_partition_list(out or ""), "wyjście": out}


def _pac(c: RunCtx):
    from gsm_toolkit.firmware.pac import PacFile
    pac = PacFile(c.path("pac"))
    if c.p("extract"):
        return [str(x) for x in pac.extract_all(out_dir(c, "outdir", "pac"), log=c.log)]
    return pac.info()


def _flash(c: RunCtx):
    from gsm_toolkit.firmware.flasher import FlashItem, FlashPlan, Flasher
    pac = c.path("pac")
    plan = FlashPlan("unisoc", [FlashItem(n, pac) for n in names_param(c)], package=pac)
    return Flasher(c.op, c.serial).execute(plan)


def _read(c: RunCtx):
    names = names_param(c)
    if not names:
        raise ValueError("Podaj partycje")
    od = out_dir(c, "outdir", "unisoc_read")
    spd = _spd(c)
    return [spd.read_partition(n, od / f"{n}.img", c.op) for n in names]


def _backup(c: RunCtx):
    from gsm_toolkit.storage.partitions import backup_partitions
    names = names_param(c)
    if not names:
        raise ValueError("Podaj partycje")
    return backup_partitions(_spd(c), names, c.op, "unisoc")


def _conn(c: RunCtx):
    from gsm_toolkit.protocols.serial_ports import com_diagnostics
    from gsm_toolkit.protocols.usb_detect import usb_diagnostics
    return {**_download(c), "usb": usb_diagnostics(), "com": com_diagnostics()}


def _errors(c: RunCtx):
    from gsm_toolkit.protocols.unisoc import analyze_flash_log
    text = c.p("text") or (c.path("log").read_text(errors="replace") if c.p("log") else "")
    return analyze_flash_log(text)


PARTS = Param("partitions", "Partycje", required=True, placeholder="boot, recovery")

ACTIONS = [
    Action("spd.chipset", S, "Rozpoznawanie chipsetu Unisoc", _chipset,
           [Param("text", "Nazwa/platforma (opcjonalnie, np. ums9230)"), PAC], status=FULL,
           covers=["Rozpoznawanie chipsetów Unisoc."], module="platforms.unisoc"),
    Action("spd.download", S, "Tryb Download — wykrywanie", _download, status=FULL,
           covers=["Obsługa trybu Download."], module="protocols.modes, protocols.unisoc"),
    Action("spd.bsl", S, "BootROM / FDL — informacje o urządzeniu (natywnie)", bsl_info,
           [PAC] + FDL + [Param("load_fdl", "Wyślij FDL1/FDL2 do RAM", "bool", False)], status=NATIVE,
           description="Protokół BSL (ramki 0x7E, CRC16/suma FDL): wersja BootROM, chipset, FDL1/FDL2 z PAC. "
                       "Odczyt partycji dalej przez spd_dump.",
           covers=["Odczyt informacji o urządzeniu."], module="protocols.native.unisoc_bsl"),
    Action("spd.info", S, "Informacje o pamięci i partycjach (spd_dump)", _info, [PAC] + FDL, status=EXTERNAL,
           covers=["Odczyt informacji o pamięci."], module="protocols.unisoc.device_info"),
    Action("spd.pac", S, "Plik PAC — analiza / ekstrakcja", _pac,
           [Param("pac", "Plik PAC", "file", filter="PAC (*.pac)", required=True),
            Param("extract", "Rozpakuj", "bool", False), Param("outdir", "Katalog", "dir")],
           status=FULL, covers=["Obsługa plików PAC."], module="firmware.pac"),
    Action("spd.flash", S, "Flashowanie firmware (PAC)", _flash,
           [Param("pac", "Plik PAC", "file", filter="PAC (*.pac)", required=True),
            Param("partitions", "Tylko partycje (opcjonalnie)")],
           dangerous=True, status=EXTERNAL, covers=["Flashowanie firmware."], module="firmware.flasher → protocols.unisoc"),
    Action("spd.read", S, "Odczyt partycji", _read, [PARTS, PAC] + FDL + [Param("outdir", "Katalog", "dir")],
           status=EXTERNAL, covers=["Odczyt partycji."], module="protocols.unisoc.read_partition"),
    Action("spd.backup", S, "Kopia partycji (z manifestem)", _backup, [PARTS, PAC] + FDL, status=EXTERNAL,
           covers=["Tworzenie kopii partycji."], module="storage.partitions.backup_partitions (unisoc)"),
    Action("spd.conn", S, "Diagnostyka połączenia", _conn, status=FULL,
           covers=["Diagnostyka połączenia."], module="protocols.usb_detect"),
    Action("spd.errors", S, "Analiza błędów flashowania", _errors,
           [Param("log", "Log spd_dump", "file"), Param("text", "lub wklej log", "multiline")], status=FULL,
           covers=["Analiza błędów flashowania."], module="protocols.unisoc.analyze_flash_log"),
]
