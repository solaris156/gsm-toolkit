"""Identyfikacja i diagnostyka."""
from __future__ import annotations

from gsm_toolkit.actions.base import DEVICE, FULL, Action, Param, RunCtx
from gsm_toolkit.android import device_info as di

S = "ident"


def _detect(c: RunCtx):
    from gsm_toolkit.protocols.modes import detect_all
    devs, errors = detect_all()
    return {"urządzenia": [d.to_dict() for d in devs], "błędy komunikacji": errors or ["brak"]}


def _full(c: RunCtx):
    info = di.collect_all(c.adb)
    from gsm_toolkit.platforms import identify_platform
    info["Platforma"] = identify_platform(c.adb.getprop())
    return info


def _section(key: str):
    def f(c: RunCtx):
        return di.collect_all(c.adb)[key]
    return f


def _props(c: RunCtx):
    named, _ = di.collect_props(c.adb)
    return named


def _cpu(c: RunCtx):
    from gsm_toolkit.platforms import identify_platform
    a = c.adb
    props = a.getprop()
    return {**di.parse_cpuinfo(a.shell("cat /proc/cpuinfo")), "ABI": props.get("ro.product.cpu.abi", ""),
            "ABI lista": props.get("ro.product.cpu.abilist", ""), "rdzenie": a.shell("nproc"),
            "architektura": a.shell("uname -m"), **identify_platform(props)}


def _ram_storage(c: RunCtx):
    a = c.adb
    mem = di.parse_meminfo(a.shell("cat /proc/meminfo"))
    from gsm_toolkit.storage.memory import memory_info_adb
    return {"RAM_MiB": {k: v // 2**20 for k, v in mem.items() if k in ("MemTotal", "MemAvailable", "MemFree", "SwapTotal", "Cached")},
            "pamięć_wewnętrzna": di.parse_df(a.shell("df -k /data /system /sdcard 2>/dev/null")),
            "układ_pamięci": memory_info_adb(a)}


def _battery(c: RunCtx):
    return di.parse_battery(c.adb.shell("dumpsys battery"))


def _screen(c: RunCtx):
    a = c.adb
    return {"rozdzielczość": di.parse_wm_size(a.shell("wm size")), "gęstość_dpi": di.parse_wm_density(a.shell("wm density")),
            "jasność": a.shell("settings get system screen_brightness"),
            "wyświetlacz": a.shell("dumpsys display | grep -m3 -E 'mBaseDisplayInfo|DisplayDeviceInfo'")[:600]}


def _network(c: RunCtx):
    a = c.adb
    named, props = di.collect_props(a)
    return {"sieć": {k: named[k] for k in ("operator (sieć)", "typ sieci", "roaming")},
            "SIM": {k: named[k] for k in ("stan SIM", "operator (SIM)", "kraj SIM")},
            "modem": {"baseband": named["baseband (modem)"], "RIL": props.get("gsm.version.ril-impl", "")},
            "rejestracja": a.shell("dumpsys telephony.registry | grep -m5 -E 'mServiceState|mSignalStrength'")[:1500]}


def _security(c: RunCtx):
    named, _ = di.collect_props(c.adb)
    keys = ("poprawki bezpieczeństwa", "szyfrowanie", "typ szyfrowania", "SELinux", "debuggable", "build type",
            "stan bootloadera", "flash.locked", "vbmeta", "bootloader", "slot A/B")
    return {k: named[k] for k in keys} | {"SELinux (getenforce)": c.adb.shell("getenforce"), "root": c.adb.is_root()}


def _partitions(c: RunCtx):
    from gsm_toolkit.storage.partitions import list_partitions_adb
    return {"partycje": list_partitions_adb(c.adb), "systemy_plików": di.parse_mounts(c.adb.shell("cat /proc/mounts"))}


def _logs(c: RunCtx):
    return c.adb.logcat(int(c.p("lines", 1000)), c.p("buffer", "main"), c.p("filter", ""))


def _usb_diag(c: RunCtx):
    from gsm_toolkit.protocols.serial_ports import com_diagnostics
    from gsm_toolkit.protocols.usb_detect import usb_diagnostics
    return {"USB": usb_diagnostics(), "porty COM": com_diagnostics()}


def _driver_diag(c: RunCtx):
    from gsm_toolkit.drivers.linux import verify_drivers
    return verify_drivers()


def _adb_diag(c: RunCtx):
    return di.adb_diagnostics(c.adb)


def _fb_diag(c: RunCtx):
    return c.fastboot.diagnose()


def _mode(c: RunCtx):
    from gsm_toolkit.protocols.modes import detect_all
    devs, errors = detect_all()
    return [{"urządzenie": d.serial or d.usb_id, "tryb": d.label, "transport": d.transport, "platforma": d.platform,
             "opis": d.description} for d in devs] or [{"tryb": "brak urządzeń", "błędy": "; ".join(errors)}]


ACTIONS = [
    Action("ident.detect", S, "Wykryj podłączone urządzenia", _detect, needs="",
           description="Skanuje ADB, Fastboot i magistralę USB (VID/PID): EDL 9008, MTK BROM/Preloader, Unisoc, Samsung Download.",
           covers=["Automatyczne wykrywanie podłączonego telefonu.", "Wykrywanie błędów komunikacji."],
           status=DEVICE, module="protocols.modes, protocols.usb_detect"),
    Action("ident.full", S, "Pełna identyfikacja (ADB)", _full, needs="adb",
           description="Producent, model, numer seryjny, IMEI (tylko odczyt), Android, firmware, bootloader, procesor, RAM, "
                       "pamięć, bateria, ekran, sieć, SIM, zabezpieczenia, root, partycje, systemy plików.",
           covers=["Odczyt producenta urządzenia.", "Odczyt modelu urządzenia.", "Odczyt numeru seryjnego.",
                   "Odczyt numeru IMEI.", "Odczyt wersji Androida.", "Odczyt wersji firmware.", "Odczyt wersji bootloadera.",
                   "Odczyt informacji o bootloaderze."],
           module="android.device_info"),
    Action("ident.props", S, "Właściwości systemu (getprop)", _props, needs="adb", covers=["Odczyt wersji firmware."],
           module="android.device_info"),
    Action("ident.imei", S, "Odczyt IMEI (tylko odczyt)", lambda c: di.read_imei(c.adb), needs="adb",
           description="Przez service call iphonesubinfo. Zmiana IMEI nie jest obsługiwana.",
           covers=["Odczyt numeru IMEI."], module="android.device_info.read_imei"),
    Action("ident.cpu", S, "Procesor i architektura", _cpu, needs="adb",
           covers=["Odczyt informacji o procesorze.", "Odczyt architektury procesora."], module="android.device_info, platforms"),
    Action("ident.memory", S, "RAM i pamięć wewnętrzna", _ram_storage, needs="adb",
           covers=["Odczyt informacji o pamięci RAM.", "Odczyt informacji o pamięci wewnętrznej."],
           module="android.device_info, storage.memory"),
    Action("ident.battery", S, "Bateria", _battery, needs="adb",
           covers=["Odczyt informacji o baterii.", "Odczyt temperatury baterii.", "Odczyt stanu ładowania."],
           module="android.device_info.parse_battery"),
    Action("ident.screen", S, "Ekran", _screen, needs="adb",
           covers=["Odczyt informacji o ekranie.", "Odczyt rozdzielczości ekranu."], module="android.device_info"),
    Action("ident.network", S, "Sieć komórkowa, SIM, operator, modem", _network, needs="adb",
           covers=["Odczyt informacji o sieci komórkowej.", "Odczyt informacji o karcie SIM.",
                   "Odczyt informacji o operatorze.", "Odczyt informacji o wersji modemu."], module="android.device_info"),
    Action("ident.security", S, "Zabezpieczenia, poprawki, bootloader, root", _security, needs="adb",
           covers=["Odczyt informacji o zabezpieczeniach Androida.", "Odczyt poziomu poprawek bezpieczeństwa.",
                   "Odczyt informacji o bootloaderze.", "Odczyt informacji o Root."], module="android.device_info"),
    Action("ident.partitions", S, "Partycje i systemy plików", _partitions, needs="adb",
           covers=["Odczyt informacji o partycjach.", "Odczyt informacji o systemie plików."],
           module="storage.partitions, android.device_info"),
    Action("ident.logs", S, "Logi systemowe (logcat)", _logs, needs="adb",
           params=[Param("lines", "Liczba linii", "int", 1000), Param("buffer", "Bufor", "choice", "main",
                                                                        ["main", "system", "crash", "events", "radio", "all"]),
                   Param("filter", "Filtr (np. *:E)", placeholder="*:E")],
           covers=["Odczyt logów systemowych."], module="protocols.adb.logcat"),
    Action("ident.usb", S, "Diagnostyka połączenia USB", _usb_diag, needs="", status=FULL,
           description="Analiza sysfs/lsusb/pyusb: prędkość, sterownik, konflikty.",
           covers=["Diagnostyka połączenia USB."], module="protocols.usb_detect, protocols.serial_ports"),
    Action("ident.drivers", S, "Diagnostyka sterowników", _driver_diag, needs="", status=FULL,
           covers=["Diagnostyka sterowników."], module="drivers.linux"),
    Action("ident.adbdiag", S, "Diagnostyka komunikacji ADB", _adb_diag, needs="",
           covers=["Diagnostyka komunikacji ADB.", "Wykrywanie błędów komunikacji."], module="android.device_info.adb_diagnostics"),
    Action("ident.fbdiag", S, "Diagnostyka Fastboot", _fb_diag, needs="",
           covers=["Diagnostyka Fastboot."], module="protocols.fastboot.diagnose"),
    Action("ident.mode", S, "Rozpoznaj tryb pracy urządzenia", _mode, needs="",
           covers=["Rozpoznawanie trybu pracy urządzenia."], module="protocols.modes"),
]
