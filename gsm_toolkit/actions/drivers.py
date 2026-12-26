"""Sterowniki i środowisko (Linux: udev/grupy/moduły; Windows: instrukcje)."""
from __future__ import annotations

import sys

from gsm_toolkit.actions.base import DEVICE, FULL, HARDWARE, Action, Param, RunCtx

S = "drivers"


def _install(c: RunCtx):
    from gsm_toolkit.drivers import linux, windows
    if sys.platform.startswith("win"):
        return windows.instructions()
    res = {"reguły_udev": linux.install_udev_rules(c.op, c.p("group", "plugdev"))}
    if c.p("groups"):
        res["grupy"] = linux.add_user_to_groups(c.op)
    if c.p("stop_mm"):
        res["ModemManager"] = linux.stop_modemmanager(c.op, disable=bool(c.p("disable_mm")))
    res["instrukcje_windows"] = windows.instructions()
    return res


def _update(c: RunCtx):
    from gsm_toolkit.drivers import linux
    st = linux.verify_drivers()
    res = {"stan_przed": st}
    if c.p("apply"):
        res["aktualizacja_reguł"] = linux.install_udev_rules(c.op, c.p("group", "plugdev"))
    else:
        res["podgląd_reguł"] = linux.generate_udev_rules(c.p("group", "plugdev"))
    return res


def _verify(c: RunCtx):
    from gsm_toolkit.drivers import linux
    return linux.verify_drivers()


def _conflicts(c: RunCtx):
    from gsm_toolkit.drivers import linux
    return {"konflikty": linux.detect_conflicts() or ["Nie wykryto konfliktów."],
            "ModemManager": linux.modemmanager_status()}


def _mgmt(key: str):
    def f(c: RunCtx):
        from gsm_toolkit.core.tools import TOOLS
        from gsm_toolkit.drivers import linux, windows
        info = linux.driver_management_info()[key]
        win = [d for d in windows.DRIVERS if key.lower() in str(d).lower()]
        res = {"linux": info, "windows": win}
        tool = {"ADB": "adb", "Fastboot": "fastboot", "Qualcomm": "edl", "MediaTek": "mtkclient", "Unisoc": "spd_dump"}[key]
        t = TOOLS[tool]
        res["narzędzie"] = {"nazwa": t.name, "dostępne": t.available(), "instalacja": t.install_hint()}
        if c.p("install") and not t.available():
            from gsm_toolkit.core.tools import install_python_tool
            if t.python_module:
                if c.op.guard(f"pip install {t.name}"):
                    res["instalacja_wynik"] = install_python_tool(tool, on_line=c.log)
            else:
                res["instalacja_wynik"] = linux.install_system_packages(c.op, [t.apt] if t.apt else None)
        return res
    return f


def _libs(c: RunCtx):
    from gsm_toolkit.core.tools import tool_status
    from gsm_toolkit.drivers import linux
    pk = [x.strip() for x in str(c.p("packages", "")).split() if x.strip()] or None
    return {"stan_narzędzi": tool_status(), "instalacja": linux.install_system_packages(c.op, pk)}


def _com(c: RunCtx):
    from gsm_toolkit.protocols.serial_ports import com_diagnostics
    return com_diagnostics()


def _usb(c: RunCtx):
    from gsm_toolkit.protocols.usb_detect import usb_diagnostics
    return usb_diagnostics()


def _conns(c: RunCtx):
    from gsm_toolkit.drivers import connections as cn
    op = c.p("op", "lista")
    if op == "zapisz":
        cn.save_connection(c.p("name"), c.p("kind", "adb_tcp"), c.p("address"))
    elif op == "usuń":
        cn.delete_connection(c.p("name"))
    elif op == "połącz":
        return cn.connect(c.p("name"))
    elif op == "włącz ADB TCP":
        return cn.enable_adb_tcp(c.serial, int(c.p("port", 5555)))
    return cn.list_connections()


def _mgmt_action(key: str, item: str):
    return Action(f"drv.{key.lower()}", S, f"Sterowniki {key}", _mgmt(key),
                  [Param("install", "Zainstaluj brakujące narzędzie", "bool", False)],
                  status=FULL, covers=[item], module="drivers.linux.driver_management_info, drivers.windows")


ACTIONS = [
    Action("drv.install", S, "Instalacja sterowników USB (udev/grupy)", _install,
           [Param("group", "Grupa", default="plugdev"), Param("groups", "Dodaj użytkownika do plugdev/dialout", "bool", True),
            Param("stop_mm", "Zatrzymaj ModemManager", "bool", False), Param("disable_mm", "…i wyłącz na stałe", "bool", False)],
           dangerous=True, status=FULL, description="Wymaga uprawnień administratora (pkexec). Windows: instrukcje.",
           covers=["Instalacja sterowników USB."], module="drivers.linux, drivers.windows"),
    Action("drv.update", S, "Aktualizacja sterowników USB (reguły)", _update,
           [Param("apply", "Zastosuj nową wersję reguł", "bool", False), Param("group", "Grupa", default="plugdev")],
           dangerous=True, status=FULL, covers=["Aktualizacja sterowników USB."], module="drivers.linux"),
    Action("drv.verify", S, "Weryfikacja sterowników", _verify, status=FULL, covers=["Weryfikacja sterowników."],
           module="drivers.linux.verify_drivers"),
    Action("drv.conflicts", S, "Wykrywanie konfliktów (ModemManager, moduły)", _conflicts, status=FULL,
           covers=["Wykrywanie konfliktów sterowników."], module="drivers.linux.detect_conflicts"),
    _mgmt_action("ADB", "Zarządzanie sterownikami ADB."),
    _mgmt_action("Fastboot", "Zarządzanie sterownikami Fastboot."),
    _mgmt_action("Qualcomm", "Zarządzanie sterownikami Qualcomm."),
    _mgmt_action("MediaTek", "Zarządzanie sterownikami MediaTek."),
    _mgmt_action("Unisoc", "Zarządzanie sterownikami Unisoc."),
    Action("drv.libs", S, "Instalacja wymaganych bibliotek systemowych", _libs,
           [Param("packages", "Pakiety (puste = pełny zestaw)")], dangerous=True, status=FULL,
           covers=["Instalacja wymaganych bibliotek systemowych."], module="drivers.linux.install_system_packages"),
    Action("drv.com", S, "Diagnostyka portów COM / ttyUSB / ttyACM", _com, status=HARDWARE,
           covers=["Diagnostyka portów COM."], module="protocols.serial_ports"),
    Action("drv.usb", S, "Diagnostyka portów USB", _usb, status=HARDWARE, covers=["Diagnostyka portów USB."],
           module="protocols.usb_detect"),
    Action("drv.conns", S, "Konfiguracja połączeń (ADB TCP / szeregowe)", _conns,
           [Param("op", "Operacja", "choice", "lista", ["lista", "zapisz", "usuń", "połącz", "włącz ADB TCP"]),
            Param("name", "Nazwa"), Param("kind", "Typ", "choice", "adb_tcp", ["adb_tcp", "serial"]),
            Param("address", "Adres (IP:port lub /dev/ttyUSB0)"), Param("port", "Port TCP", "int", 5555)],
           status=DEVICE, covers=["Zarządzanie konfiguracją połączeń."], module="drivers.connections"),
]
