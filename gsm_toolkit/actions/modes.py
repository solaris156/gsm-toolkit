"""Obsługa trybów i protokołów."""
from __future__ import annotations

from pathlib import Path

from gsm_toolkit.actions.base import DEVICE, EXTERNAL, FULL, HARDWARE, NATIVE, Action, Param, RunCtx, out_dir

S = "modes"


def _dev(c: RunCtx):
    from gsm_toolkit.protocols.modes import DetectedDevice, detect_all
    if c.device:
        keys = DetectedDevice.__dataclass_fields__.keys()
        return DetectedDevice(**{k: v for k, v in c.device.items() if k in keys})
    devs, _ = detect_all()
    if not devs:
        raise RuntimeError("Brak podłączonego urządzenia")
    return devs[0]


def _reboot(target: str):
    def f(c: RunCtx):
        from gsm_toolkit.protocols.modes import switch_mode
        if not c.op.guard(f"Restart urządzenia do trybu: {target}"):
            return "dry-run"
        return switch_mode(_dev(c), target) or f"Wysłano polecenie restartu do: {target}"
    return f


def _adb_overview(c: RunCtx):
    a = c.adb
    return {"wersja": a.raw("version", timeout=10), "urządzenia": [d.__dict__ for d in a.devices()]}


def _fb_overview(c: RunCtx):
    fb = c.fastboot
    return {"urządzenia": fb.devices(), "info": fb.info() if fb.devices() else {}}


def _fastbootd(c: RunCtx):
    fb = c.fastboot
    return {"fastbootd": fb.is_fastbootd(), "info": fb.info()}


def _mtp(c: RunCtx):
    from gsm_toolkit.protocols import mtp
    mp = c.p("mountpoint")
    res = {"wykrywanie": mtp.detect()}
    if mp:
        Path(mp).mkdir(parents=True, exist_ok=True)
        res["montowanie"] = mtp.mount(Path(mp))
    return res


def _ptp(c: RunCtx):
    from gsm_toolkit.protocols import mtp
    if c.p("download"):
        return mtp.ptp_download_all(out_dir(c, "outdir", "ptp"))
    return mtp.ptp_list()


def _recovery(c: RunCtx):
    from gsm_toolkit.protocols.modes import detect_all
    devs, _ = detect_all()
    return [d.to_dict() for d in devs if d.mode in ("recovery", "sideload", "rescue", "recovery_adb")] or \
        "Brak urządzenia w trybie Recovery/Sideload."


def _sideload(c: RunCtx):
    z = c.path("zip")
    if not c.op.guard(f"adb sideload {z.name}"):
        return "dry-run"
    return c.adb.sideload(z, on_line=c.log, cancel=c.op.cancel)


def _download(c: RunCtx):
    from gsm_toolkit.platforms.samsung import diagnose_download_mode
    from gsm_toolkit.protocols.heimdall import detect
    res = {"heimdall": detect(), "diagnostyka": diagnose_download_mode()}
    if c.p("query"):
        from gsm_toolkit.actions.samsung import odin_info
        info = odin_info(c, with_pit=False)
        res["odin"] = info
    return res


def _edl(c: RunCtx):
    from gsm_toolkit.protocols.usb_detect import scan
    devs = [d.to_dict() for d in scan() if d.mode in ("edl", "diag", "qc_dump")]
    res = {"usb": devs or "Brak urządzenia 05c6:9008"}
    if devs and c.p("query"):
        from gsm_toolkit.actions.qualcomm import _with_edl
        res["sahara/firehose"] = _with_edl(c, lambda t: t.info(c.op))
    return res


def _mtk(c: RunCtx):
    from gsm_toolkit.protocols.usb_detect import scan
    devs = [d.to_dict() for d in scan() if d.vid == 0x0E8D]
    res = {"usb": devs or "Brak urządzenia MediaTek (0e8d)"}
    if c.p("query"):
        from gsm_toolkit.actions.mediatek import brom_info
        res["brom"] = brom_info(c)
    return res


def _meta(c: RunCtx):
    from gsm_toolkit.protocols.mtk import enter_meta_mode
    port = c.p("port")
    if not port:
        from gsm_toolkit.protocols.serial_ports import find_port
        port = find_port(0x0E8D)
    if not port:
        raise RuntimeError("Nie znaleziono portu MediaTek Preloader (ttyACM). Podłącz wyłączony telefon.")
    return {"port": port, "META": enter_meta_mode(port, b"METAMETA" if c.p("mode", "META") == "META" else b"FACTFACT")}


def _unisoc(c: RunCtx):
    from gsm_toolkit.protocols.usb_detect import scan
    devs = [d.to_dict() for d in scan() if d.vid == 0x1782]
    res = {"usb": devs or "Brak urządzenia Unisoc (1782:4d00)"}
    if c.p("query"):
        from gsm_toolkit.actions.unisoc import bsl_info
        res["bootrom"] = bsl_info(c)
    return res


def _diag(c: RunCtx):
    from gsm_toolkit.protocols.diag import DiagPort
    from gsm_toolkit.protocols.serial_ports import find_port
    port = c.p("port") or find_port(0x05C6)
    if not port:
        raise RuntimeError("Brak portu DIAG Qualcomm (ttyUSB). Włącz DIAG (np. setprop sys.usb.config diag,adb na rootowanym).")
    d = DiagPort(port)
    try:
        return {"port": port, "wersja": d.version(), "build": d.build_id()}
    finally:
        d.close()


def _vendor_modes(c: RunCtx):
    from gsm_toolkit.protocols.modes import KEY_COMBOS
    return {"kombinacje klawiszy": KEY_COMBOS,
            "kody serwisowe (wprowadzane na telefonie)": {"*#06#": "IMEI", "*#*#4636#*#*": "Informacje testowe (Android)",
                                                           "*#0*#": "Menu testów Samsung", "*#*#3646633#*#*": "Engineer Mode MTK",
                                                           "*#*#6484#*#*": "CIT Xiaomi", "*#*#2846579#*#*": "Menu projektowe Huawei"}}


def _auto_switch(c: RunCtx):
    return _reboot(c.p("target", "system"))(c)


def _exit(c: RunCtx):
    from gsm_toolkit.protocols.modes import exit_service_mode
    if not c.op.guard("Wyjście z trybu serwisowego (restart do systemu)"):
        return "dry-run"
    return exit_service_mode(_dev(c))


REBOOT_PARAM_TARGETS = ["system", "recovery", "bootloader", "fastboot", "download", "edl", "sideload"]

ACTIONS = [
    Action("modes.adb", S, "ADB — stan i urządzenia", _adb_overview, covers=["Obsługa ADB."], module="protocols.adb"),
    Action("modes.fastboot", S, "Fastboot — urządzenia i zmienne", _fb_overview, covers=["Obsługa Fastboot."],
           module="protocols.fastboot"),
    Action("modes.fastbootd", S, "Fastbootd (userspace)", _fastbootd, covers=["Obsługa Fastbootd."], module="protocols.fastboot"),
    Action("modes.mtp", S, "MTP — wykrywanie i montowanie", _mtp, status=EXTERNAL,
           params=[Param("mountpoint", "Punkt montowania (opcjonalnie)", "dir")], covers=["Obsługa MTP."],
           module="protocols.mtp (jmtpfs/mtp-detect)"),
    Action("modes.ptp", S, "PTP — lista / pobieranie zdjęć", _ptp, status=EXTERNAL,
           params=[Param("download", "Pobierz wszystkie", "bool", False), Param("outdir", "Katalog docelowy", "dir")],
           covers=["Obsługa PTP."], module="protocols.mtp (gphoto2)"),
    Action("modes.recovery", S, "Recovery — wykryj urządzenie", _recovery, covers=["Obsługa Recovery."], module="protocols.modes"),
    Action("modes.sideload", S, "Sideload pakietu ZIP", _sideload, dangerous=True,
           params=[Param("zip", "Pakiet OTA (ZIP)", "file", filter="ZIP (*.zip)", required=True)],
           covers=["Obsługa Sideload."], module="protocols.adb.sideload"),
    Action("modes.download", S, "Samsung Download Mode", _download, status=NATIVE,
           params=[Param("query", "Połącz (ODIN/LOKE, sesja, typ urządzenia)", "bool", False),
                   Param("dvif", "Zapytanie DVIF", "bool", False)],
           covers=["Obsługa Download Mode."], module="protocols.native.odin, protocols.heimdall"),
    Action("modes.edl", S, "Qualcomm EDL / Firehose", _edl, status=NATIVE,
           params=[Param("query", "Odpytaj przez Sahara/Firehose", "bool", False),
                   Param("loader", "Programmer (opcjonalnie)", "file", filter="Programmer (*.elf *.mbn *.bin)"),
                   Param("memory", "Pamięć", "choice", "", ["", "emmc", "ufs", "nand"]),
                   Param("engine", "Silnik EDL", "choice", "native", ["native", "edl"])],
           covers=["Obsługa Qualcomm EDL.", "Obsługa Qualcomm Firehose."], module="protocols.native.qualcomm_edl"),
    Action("modes.mtk", S, "MediaTek BROM / Preloader", _mtk, status=NATIVE,
           params=[Param("query", "Odczytaj HW code / target config / ME ID / SoC ID", "bool", False),
                   Param("port", "Port (puste = auto)", placeholder="/dev/ttyACM0")],
           covers=["Obsługa MediaTek BROM.", "Obsługa MediaTek Preloader."], module="protocols.native.mtk_brom"),
    Action("modes.meta", S, "MediaTek Meta Mode", _meta, status=HARDWARE,
           params=[Param("port", "Port (puste = auto)", placeholder="/dev/ttyACM0"),
                   Param("mode", "Tryb", "choice", "META", ["META", "FACTORY"])],
           covers=["Obsługa MediaTek Meta Mode."], module="protocols.mtk.enter_meta_mode (pyserial)"),
    Action("modes.unisoc", S, "Unisoc Download Mode", _unisoc, status=NATIVE,
           params=[Param("query", "Odczytaj wersję BootROM (BSL)", "bool", False),
                   Param("pac", "PAC (rozpoznanie chipsetu)", "file", filter="PAC (*.pac)")],
           covers=["Obsługa Unisoc Download Mode."], module="protocols.native.unisoc_bsl"),
    Action("modes.diag", S, "Qualcomm DIAG", _diag, status=HARDWARE,
           params=[Param("port", "Port DIAG (puste = auto)", placeholder="/dev/ttyUSB0")],
           covers=["Obsługa DIAG."], module="protocols.diag (HDLC/pyserial)"),
    Action("modes.vendor", S, "Tryby serwisowe producentów", _vendor_modes, status=FULL,
           covers=["Obsługa trybów serwisowych producentów."], module="protocols.modes.KEY_COMBOS"),
    Action("modes.switch", S, "Automatyczne przełączanie trybu", _auto_switch, dangerous=True,
           params=[Param("target", "Tryb docelowy", "choice", "system", REBOOT_PARAM_TARGETS)],
           covers=["Automatyczne przełączanie obsługiwanych trybów."], module="protocols.modes.switch_mode"),
    Action("modes.r_system", S, "Restart → System", _reboot("system"), dangerous=True,
           covers=["Restart urządzenia do System Mode."], module="protocols.modes"),
    Action("modes.r_recovery", S, "Restart → Recovery", _reboot("recovery"), dangerous=True,
           covers=["Restart urządzenia do Recovery."], module="protocols.modes"),
    Action("modes.r_bootloader", S, "Restart → Bootloader", _reboot("bootloader"), dangerous=True,
           covers=["Restart urządzenia do Bootloader."], module="protocols.modes"),
    Action("modes.r_fastboot", S, "Restart → Fastboot(d)", _reboot("fastboot"), dangerous=True,
           covers=["Restart urządzenia do Fastboot."], module="protocols.modes"),
    Action("modes.r_download", S, "Restart → Download Mode", _reboot("download"), dangerous=True,
           covers=["Restart urządzenia do Download Mode."], module="protocols.modes"),
    Action("modes.r_edl", S, "Restart → EDL (zgodne urządzenia)", _reboot("edl"), dangerous=True,
           description="adb reboot edl działa tylko na części urządzeń Qualcomm.",
           covers=["Restart urządzenia do EDL w zgodnych przypadkach."], module="protocols.modes"),
    Action("modes.r_sideload", S, "Restart → Sideload", _reboot("sideload"), dangerous=True,
           covers=["Restart urządzenia do Sideload."], module="protocols.modes"),
    Action("modes.exit", S, "Wyjście z trybu serwisowego", _exit, dangerous=True,
           covers=["Wyjście z trybów serwisowych."], module="protocols.modes.exit_service_mode"),
]
