"""Narzędzia serwisowe i naprawcze."""
from __future__ import annotations

from gsm_toolkit.actions.base import DEVICE, FULL, Action, Param, RunCtx

S = "service"
LOG = [Param("log", "Plik logu (opcjonalnie — zamiast odczytu z urządzenia)", "file"),
       Param("text", "lub wklej log", "multiline")]


def _text(c: RunCtx) -> str:
    if c.p("text"):
        return c.p("text")
    if c.p("log"):
        return c.path("log").read_text(errors="replace")
    return ""


def _area(area: str):
    def f(c: RunCtx):
        from gsm_toolkit.service import diagnostics as d
        txt = _text(c)
        if txt and area in ("bootloop", "boot", "update", "system"):
            fn = {"bootloop": lambda: d.diagnose_bootloop({}, txt), "boot": lambda: d.diagnose_boot_errors(txt),
                  "update": lambda: d.diagnose_update({}, txt), "system": lambda: d.diagnose_system({}, txt)}[area]
            return fn().to_dict()
        if area == "usb":
            from gsm_toolkit.protocols.serial_ports import com_diagnostics
            from gsm_toolkit.protocols.usb_detect import usb_diagnostics
            return d.diagnose_usb(usb_diagnostics(), com_diagnostics()).to_dict()
        return [r.to_dict() for r in d.collect_and_diagnose(c.adb, [area], log=c.log)]
    return f


def _soft_brick(c: RunCtx):
    from gsm_toolkit.service.diagnostics import diagnose_soft_brick
    mode = c.device.get("mode", "") or c.p("mode", "")
    fb = {}
    if c.device.get("transport") == "fastboot" or mode in ("fastboot", "fastbootd"):
        try:
            fb = c.fastboot.getvar_all()
        except Exception as e:  # noqa: BLE001
            c.log(f"getvar all: {e}")
    return diagnose_soft_brick(mode or "brak", fb).to_dict()


def _repair(c: RunCtx):
    from gsm_toolkit.service.diagnostics import repair_system_files
    parts = [x.strip() for x in str(c.p("partitions", "")).split(",") if x.strip()] or None
    return repair_system_files(c.path("fwdir"), c.op, c.serial, parts)


def _official(c: RunCtx):
    from gsm_toolkit.service.diagnostics import restore_official_firmware
    return restore_official_firmware(c.path("package"), c.op, c.serial, c.p("method", "auto"))


def _crash(c: RunCtx):
    from gsm_toolkit.service.diagnostics import analyze_crash_log
    txt = _text(c) or c.adb.logcat(5000, "crash") + "\n" + c.adb.logcat(3000, "main")
    return analyze_crash_log(txt)


def _report(c: RunCtx):
    from gsm_toolkit.service.diagnostics import analyze_crash_log, collect_and_diagnose, diagnostic_report
    adb = c.adb
    results = collect_and_diagnose(adb, None, log=c.log)
    crash = analyze_crash_log(adb.logcat(3000, "crash"))
    dev = dict(c.device)
    try:
        from gsm_toolkit.android.device_info import summary
        dev.update(summary(adb))
    except Exception as e:  # noqa: BLE001
        c.log(f"Podsumowanie urządzenia niedostępne: {e}")
    return diagnostic_report(dev, results, crash)


ACTIONS = [
    Action("svc.bootloop", S, "Diagnostyka bootloopów", _area("bootloop"), LOG, status=DEVICE,
           description="Z urządzenia (ADB) lub z wklejonego logu (analiza w Pythonie).",
           covers=["Diagnostyka bootloopów."], module="service.diagnostics.diagnose_bootloop"),
    Action("svc.softbrick", S, "Diagnostyka Soft Brick", _soft_brick,
           [Param("mode", "Tryb (gdy nie wykryto)", "choice", "", ["", "fastboot", "recovery", "edl", "mtk_brom", "download", "brak"])],
           status=FULL, covers=["Diagnostyka Soft Brick."], module="service.diagnostics.diagnose_soft_brick"),
    Action("svc.boot", S, "Analiza błędów uruchamiania", _area("boot"), LOG, status=DEVICE,
           covers=["Analiza błędów uruchamiania."], module="service.diagnostics.diagnose_boot_errors"),
    Action("svc.repair", S, "Naprawa plików systemowych (oficjalny firmware)", _repair,
           [Param("fwdir", "Katalog obrazów z oficjalnego firmware", "dir", required=True),
            Param("partitions", "Partycje (puste = system, vendor, product, boot, dtbo, vbmeta)")],
           dangerous=True, status=DEVICE,
           description="Tylko przez ponowny zapis obrazów z oficjalnego firmware dla tego modelu (fastboot).",
           covers=["Naprawa uszkodzonych plików systemowych w uprawnionych przypadkach."],
           module="service.diagnostics.repair_system_files"),
    Action("svc.official", S, "Przywracanie oficjalnego firmware", _official,
           [Param("package", "Pakiet / katalog oficjalnego firmware", "file", required=True),
            Param("method", "Metoda", "choice", "auto", ["auto", "fastboot", "sideload", "odin4", "edl", "mtk", "unisoc"])],
           dangerous=True, status=DEVICE, covers=["Przywracanie oficjalnego firmware."],
           module="service.diagnostics.restore_official_firmware → firmware.flasher"),
    Action("svc.update", S, "Diagnostyka problemów z aktualizacją", _area("update"), LOG, status=DEVICE,
           covers=["Diagnostyka problemów z aktualizacją."], module="service.diagnostics.diagnose_update"),
    Action("svc.usb", S, "Diagnostyka problemów z USB", _area("usb"), status=FULL,
           covers=["Diagnostyka problemów z USB."], module="service.diagnostics.diagnose_usb"),
    Action("svc.charging", S, "Diagnostyka ładowania", _area("charging"), status=DEVICE,
           covers=["Diagnostyka problemów z ładowaniem."], module="service.diagnostics.diagnose_charging"),
    Action("svc.battery", S, "Diagnostyka baterii", _area("battery"), status=DEVICE,
           covers=["Diagnostyka problemów z baterią."], module="service.diagnostics.diagnose_battery"),
    Action("svc.memory", S, "Diagnostyka pamięci", _area("memory"), status=DEVICE,
           covers=["Diagnostyka problemów z pamięcią."], module="service.diagnostics.diagnose_memory"),
    Action("svc.modem", S, "Diagnostyka modemu", _area("modem"), status=DEVICE,
           covers=["Diagnostyka problemów z modemem."], module="service.diagnostics.diagnose_modem"),
    Action("svc.network", S, "Diagnostyka sieci", _area("network"), status=DEVICE,
           covers=["Diagnostyka problemów z siecią."], module="service.diagnostics.diagnose_network"),
    Action("svc.system", S, "Diagnostyka systemu", _area("system"), LOG, status=DEVICE,
           covers=["Diagnostyka problemów z systemem."], module="service.diagnostics.diagnose_system"),
    Action("svc.crash", S, "Analiza logów awarii", _crash, LOG, status=FULL,
           description="Analiza w Pythonie (FATAL EXCEPTION, ANR, tombstone, kernel panic…); log z pliku lub z ADB.",
           covers=["Analiza logów awarii."], module="service.diagnostics.analyze_crash_log"),
    Action("svc.report", S, "Raport diagnostyczny (wszystkie obszary)", _report, status=DEVICE,
           covers=["Generowanie raportów diagnostycznych."], module="service.diagnostics.diagnostic_report"),
]
