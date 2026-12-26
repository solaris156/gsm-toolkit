"""ADB i zarządzanie Androidem."""
from __future__ import annotations

from pathlib import Path

from gsm_toolkit.actions.base import DEVICE, Action, Param, RunCtx, out_dir
from gsm_toolkit.android import system
from gsm_toolkit.android.apps import AppManager, filter_packages

S = "adb"
PKG = Param("package", "Pakiet", required=True, placeholder="com.example.app")


def _am(c: RunCtx) -> AppManager:
    return AppManager(c.adb)


def _install(c: RunCtx):
    files = [Path(f) for f in (c.p("apks") or [])]
    if not files:
        raise ValueError("Wybierz plik(i) APK/XAPK/APKS")
    am = _am(c)
    grant = bool(c.p("grant", False))
    if len(files) == 1 and files[0].suffix.lower() in (".xapk", ".apks", ".apkm"):
        return am.install_xapk(files[0], c.op, grant)
    return am.install(files, c.op, grant)


def _list(c: RunCtx):
    pk = filter_packages(_am(c).list(), c.p("query", ""), c.p("kind", "all"), c.p("state", "all"))
    return [p.to_dict() for p in pk]


def _uninstall(c: RunCtx):
    return _am(c).uninstall(c.p("package"), c.op, bool(c.p("keep_data", False)), bool(c.p("system_user0", False)))


def _perm(c: RunCtx):
    am = _am(c)
    pkg, perm = c.p("package"), c.p("permission")
    if not perm:
        info = am.info(pkg)
        return {"uprawnienia": info.get("uprawnienia", info)}
    return (am.grant if c.p("op", "grant") == "grant" else am.revoke)(pkg, perm, c.op)


def _system_apps(c: RunCtx):
    am = _am(c)
    op, pkg = c.p("op", "lista"), c.p("package", "")
    if op == "lista":
        return [p.to_dict() for p in filter_packages(am.list(), kind="system")]
    if op == "wyłącz":
        return am.disable(pkg, c.op)
    if op == "włącz":
        return am.enable(pkg, c.op)
    if op == "odinstaluj dla użytkownika 0":
        return am.uninstall(pkg, c.op, keep_data=True, system_user0=True)
    if op == "przywróć":
        return am.restore_system_app(pkg, c.op)
    raise ValueError(op)


def _multi(c: RunCtx):
    from gsm_toolkit.protocols.adb import Adb
    cmd = c.p("command", "getprop ro.product.model")
    res = []
    for d in Adb().devices():
        if d.state == "device":
            res.append({"serial": d.serial, "model": d.model, "wynik": Adb(d.serial).shell(cmd, timeout=30)[:2000]})
        else:
            res.append({"serial": d.serial, "model": d.model, "wynik": f"stan: {d.state}"})
    return res or "Brak urządzeń ADB"


def _multi_install(c: RunCtx):
    from gsm_toolkit.protocols.adb import Adb
    files = [Path(f) for f in (c.p("apks") or [])]
    out = []
    for d in Adb().devices():
        if d.state != "device":
            continue
        out.append({"serial": d.serial, "wynik": AppManager(Adb(d.serial)).install(files, c.op)})
    return out


def _shell(c: RunCtx):
    cmd = c.p("command", "")
    if not cmd:
        raise ValueError("Podaj polecenie")
    if c.p("mode", "shell") == "shell":
        return c.adb.shell(cmd, timeout=float(c.p("timeout", 60)), on_line=None)
    import shlex
    return c.adb.raw(*shlex.split(cmd), timeout=float(c.p("timeout", 60)), check=False)


ACTIONS = [
    Action("adb.install", S, "Instaluj APK / wiele APK / XAPK (USB)", _install, dangerous=True, needs="adb",
           params=[Param("apks", "Pliki APK/XAPK/APKS", "files", filter="Aplikacje (*.apk *.xapk *.apks *.apkm)", required=True),
                   Param("grant", "Nadaj uprawnienia runtime (-g)", "bool", False)],
           covers=["Instalowanie aplikacji APK.", "Instalowanie wielu plików APK.", "Instalowanie aplikacji XAPK.",
                   "Instalowanie aplikacji przez USB."], module="android.apps.AppManager.install/install_xapk"),
    Action("adb.list", S, "Lista / filtrowanie / wyszukiwanie aplikacji", _list, needs="adb",
           params=[Param("query", "Szukaj", placeholder="np. google"),
                   Param("kind", "Rodzaj", "choice", "all", ["all", "system", "user"]),
                   Param("state", "Stan", "choice", "all", ["all", "enabled", "disabled"])],
           covers=["Odczyt listy aplikacji.", "Filtrowanie aplikacji.", "Wyszukiwanie aplikacji.",
                   "Zarządzanie aplikacjami użytkownika."], module="android.apps"),
    Action("adb.info", S, "Informacje o pakiecie", lambda c: _am(c).info(c.p("package")), needs="adb", params=[PKG],
           covers=["Odczyt informacji o pakietach."], module="android.apps.parse_dumpsys_package"),
    Action("adb.uninstall", S, "Odinstaluj aplikację", _uninstall, dangerous=True, needs="adb",
           params=[PKG, Param("keep_data", "Zachowaj dane (-k)", "bool", False),
                   Param("system_user0", "Systemowa: tylko dla użytkownika 0", "bool", False)],
           covers=["Odinstalowywanie aplikacji.", "Zarządzanie aplikacjami użytkownika."], module="android.apps"),
    Action("adb.enable", S, "Włącz aplikację", lambda c: _am(c).enable(c.p("package"), c.op), dangerous=True, needs="adb",
           params=[PKG], covers=["Włączanie aplikacji."], module="android.apps"),
    Action("adb.disable", S, "Wyłącz aplikację", lambda c: _am(c).disable(c.p("package"), c.op), dangerous=True, needs="adb",
           params=[PKG], covers=["Wyłączanie aplikacji."], module="android.apps"),
    Action("adb.clear_data", S, "Wyczyść dane aplikacji", lambda c: _am(c).clear_data(c.p("package"), c.op), dangerous=True,
           needs="adb", params=[PKG], covers=["Czyszczenie danych aplikacji."], module="android.apps"),
    Action("adb.clear_cache", S, "Wyczyść pamięć podręczną", lambda c: _am(c).clear_cache(c.p("package"), c.op),
           dangerous=True, needs="adb", params=[PKG], covers=["Czyszczenie pamięci podręcznej."], module="android.apps"),
    Action("adb.perms", S, "Uprawnienia aplikacji", _perm, dangerous=True, needs="adb",
           params=[PKG, Param("permission", "Uprawnienie (puste = lista)", placeholder="android.permission.CAMERA"),
                   Param("op", "Operacja", "choice", "grant", ["grant", "revoke"])],
           covers=["Zarządzanie uprawnieniami aplikacji."], module="android.apps.grant/revoke"),
    Action("adb.system_apps", S, "Aplikacje systemowe", _system_apps, dangerous=True, needs="adb",
           params=[Param("op", "Operacja", "choice", "lista", ["lista", "wyłącz", "włącz", "odinstaluj dla użytkownika 0", "przywróć"]),
                   Param("package", "Pakiet")],
           covers=["Zarządzanie aplikacjami systemowymi."], module="android.apps"),
    Action("adb.multi", S, "Wiele urządzeń: polecenie na wszystkich", _multi,
           params=[Param("command", "Polecenie shell", default="getprop ro.product.model")],
           covers=["Zarządzanie wieloma urządzeniami jednocześnie."], module="protocols.adb"),
    Action("adb.multi_install", S, "Wiele urządzeń: instalacja APK", _multi_install, dangerous=True,
           params=[Param("apks", "Pliki APK", "files", filter="APK (*.apk)", required=True)],
           covers=["Zarządzanie wieloma urządzeniami jednocześnie."], module="android.apps"),
    Action("adb.shell", S, "Wykonaj polecenie ADB", _shell, needs="adb",
           description="Polecenia wpisywane ręcznie wykonujesz na własną odpowiedzialność.",
           params=[Param("mode", "Tryb", "choice", "shell", ["shell", "adb"]), Param("command", "Polecenie", required=True),
                   Param("timeout", "Limit czasu [s]", "int", 60)],
           covers=["Wykonywanie poleceń ADB."], module="protocols.adb"),
    Action("adb.logcat", S, "Logcat", lambda c: c.adb.logcat(int(c.p("lines", 2000)), c.p("buffer", "main"), c.p("filter", "")),
           needs="adb", params=[Param("lines", "Linie", "int", 2000),
                                Param("buffer", "Bufor", "choice", "main", ["main", "system", "crash", "events", "radio", "all"]),
                                Param("filter", "Filtr")],
           covers=["Odczyt logcat."], module="protocols.adb.logcat"),
    Action("adb.sysinfo", S, "Informacje systemowe", lambda c: system.system_info(c.adb), needs="adb",
           covers=["Odczyt informacji systemowych."], module="android.system.system_info"),
    Action("adb.settings", S, "Otwórz ustawienia systemowe", lambda c: system.open_settings(c.adb, c.p("name", "Ustawienia główne")),
           needs="adb", params=[Param("name", "Ekran", "choice", "Ustawienia główne", list(system.SETTINGS_INTENTS))],
           covers=["Otwieranie ustawień systemowych.", "Otwieranie ustawień sieciowych."], module="android.system.open_settings"),
    Action("adb.net_settings", S, "Otwórz ustawienia sieciowe", lambda c: system.open_settings(c.adb, c.p("name", "Sieć i internet")),
           needs="adb", params=[Param("name", "Ekran", "choice", "Sieć i internet",
                                      ["Sieć i internet", "Wi-Fi", "Sieć komórkowa", "Dane mobilne", "Bluetooth"])],
           covers=["Otwieranie ustawień sieciowych."], module="android.system.open_settings"),
    Action("adb.locale", S, "Zmień język systemu", lambda c: system.set_locale(c.adb, c.p("locale", "pl-PL"), c.op),
           dangerous=True, needs="adb", params=[Param("locale", "Locale", default="pl-PL", placeholder="pl-PL")],
           covers=["Zmiana języka systemowego."], module="android.system.set_locale"),
    Action("adb.ota", S, "Aktualizacje OTA (stan / automatyczne)", lambda c: system.ota_status(c.adb) if c.p("op", "stan") == "stan"
           else system.set_ota_auto(c.adb, c.p("op") == "włącz automatyczne", c.op), needs="adb",
           params=[Param("op", "Operacja", "choice", "stan", ["stan", "włącz automatyczne", "wyłącz automatyczne"])],
           covers=["Zarządzanie aktualizacjami OTA."], module="android.system.ota_status/set_ota_auto"),
    Action("adb.usb_debug", S, "Włączanie debugowania USB", lambda c: system.enable_usb_debugging(None, c.op),
           description="Instrukcja krok po kroku (wymaga interakcji na telefonie — Android nie pozwala włączyć zdalnie bez ADB).",
           covers=["Włączanie debugowania USB."], module="android.system.enable_usb_debugging"),
    Action("adb.app_backup", S, "Kopia danych aplikacji (APK + dostępne dane)",
           lambda c: {"apk": [str(p) for p in _am(c).pull_apk(c.p("package"), out_dir(c, "outdir", "app_backups"))],
                      "dane": _am(c).backup_app_data(c.p("package"), out_dir(c, "outdir", "app_backups"), c.op)},
           needs="adb", params=[PKG, Param("outdir", "Katalog docelowy", "dir")],
           covers=["Wykonywanie kopii obsługiwanych danych aplikacji."], module="android.apps.pull_apk/backup_app_data"),
]
