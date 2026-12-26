"""System programu i administracja (bez zarządzania licencjami — na życzenie użytkownika)."""
from __future__ import annotations

import json

from gsm_toolkit.actions.base import FULL, Action, Param, RunCtx

S = "admin"


def _devices(c: RunCtx):
    from gsm_toolkit.core.database import get_db
    return get_db().devices()


def _ops(c: RunCtx):
    from gsm_toolkit.core.database import get_db
    return get_db().operations(int(c.p("limit", 200)), c.p("serial") or None)


def _logs(c: RunCtx):
    from gsm_toolkit.core.paths import log_dir
    files = sorted(log_dir().glob("gsm_toolkit.log*"))
    main = log_dir() / "gsm_toolkit.log"
    tail = main.read_text(encoding="utf-8", errors="replace").splitlines()[-int(c.p("lines", 200)):] if main.exists() else []
    return {"katalog": str(log_dir()), "pliki (rotacja 10×2 MB)": [f.name for f in files], "ostatnie_wpisy": "\n".join(tail)}


def _export(c: RunCtx):
    from gsm_toolkit.core.database import get_db
    from gsm_toolkit.core.reports import Report
    db = get_db()
    r = Report("Historia urządzeń i operacji", "historia")
    r.add("Urządzenia", db.devices() or ["(brak)"])
    r.add("Operacje", db.operations(int(c.p("limit", 500))) or ["(brak)"])
    fmt = c.p("fmt", "html")
    return {"zapisano": str(r.save(fmt, c.path("out") if c.p("out") else None))}


def _update_check(c: RunCtx):
    from gsm_toolkit import GITHUB_REPO, __version__
    from gsm_toolkit.core.config import get_config
    from gsm_toolkit.core.updater import check_for_update
    if c.p("on_start") is not None:
        get_config().set("check_updates_on_start", bool(c.p("on_start")))
    return check_for_update(c.p("repo", GITHUB_REPO), __version__)


def _models(c: RunCtx):
    from gsm_toolkit.core.updater import lookup_model, update_model_db
    n = update_model_db(c.p("source") or None)
    res = {"zaktualizowano_rekordów": n}
    if c.p("lookup"):
        res["wyszukiwanie"] = lookup_model(c.p("lookup")) or "brak w bazie"
    return res


def _fwdb(c: RunCtx):
    from gsm_toolkit.core.updater import update_firmware_db
    return {"zaktualizowano_rekordów": update_firmware_db(c.p("source") or None)}


def _users(c: RunCtx):
    from gsm_toolkit.core.users import UserManager
    um = UserManager()
    op, name = c.p("op", "lista"), c.p("username", "")
    if op == "dodaj":
        um.create(name, c.p("password", ""), c.p("role", "technik"))
    elif op == "zmień hasło":
        um.change_password(name, c.p("password", ""))
    elif op == "dezaktywuj":
        um.set_active(name, False)
    elif op == "aktywuj":
        um.set_active(name, True)
    elif op == "usuń":
        um.delete(name)
    elif op == "sprawdź hasło":
        return {"poprawne": um.verify(name, c.p("password", "")) is not None}
    return um.list()


def _profiles(c: RunCtx):
    from gsm_toolkit.core.config import get_config
    from gsm_toolkit.core.profiles import ProfileManager
    pm = ProfileManager()
    op, name = c.p("op", "lista"), c.p("name", "")
    if op == "zapisz":
        data = json.loads(c.p("data") or "{}")
        pm.save(name, data)
    elif op == "usuń":
        pm.delete(name)
    elif op == "zastosuj":
        return pm.apply(name, get_config())
    elif op == "pokaż":
        return pm.get(name)
    return pm.list()


def _plugins(c: RunCtx):
    from gsm_toolkit.actions import set_plugin_actions
    from gsm_toolkit.core.plugins import PluginRegistry
    reg = PluginRegistry()
    infos = reg.discover()
    set_plugin_actions(reg.actions)
    return {"wtyczki": [{**{k: v for k, v in i.__dict__.items() if k != "actions"},
                         "akcje": [getattr(a, "title", str(a)) for a in i.actions]} for i in infos],
            "akcje_z_wtyczek": [a.title for a in reg.actions]}


def _modules(c: RunCtx):
    from gsm_toolkit.core.plugins import discover_modules
    from gsm_toolkit.core.tools import tool_status
    return {"moduły": discover_modules(), "narzędzia_zewnętrzne": tool_status()}


def _ui(c: RunCtx):
    from gsm_toolkit.core.config import get_config
    cfg = get_config()
    for k in ("theme", "font_size", "device_poll_interval_ms", "sidebar_compact", "dry_run", "auto_backup", "log_level"):
        v = c.p(k)
        if v is not None:
            cfg.set(k, v, save=False)
    cfg.save()
    return {k: cfg.get(k) for k in ("theme", "font_size", "device_poll_interval_ms", "sidebar_compact", "dry_run",
                                    "auto_backup", "log_level")}


def _lang(c: RunCtx):
    from gsm_toolkit.core.config import get_config
    from gsm_toolkit.core.i18n import SUPPORTED, set_language, tr
    lang = c.p("language", "pl")
    get_config().set("language", lang)
    set_language(lang)
    return {"język": SUPPORTED.get(lang, lang), "przykład": tr("Identyfikacja i diagnostyka"),
            "uwaga": tr("Pełne przełączenie języka interfejsu nastąpi po ponownym uruchomieniu.")}


def _notify(c: RunCtx):
    from gsm_toolkit.core.notifications import bus
    n = bus.notify(c.p("title", "GSM Toolkit"), c.p("message", "Test powiadomienia"), c.p("level", "info"))
    return n.__dict__


def _crash(c: RunCtx):
    import platform
    import sys

    from gsm_toolkit import __version__
    from gsm_toolkit.core.paths import log_dir
    from gsm_toolkit.core.tools import tool_status
    crash = log_dir() / "crash_last.txt"
    log = log_dir() / "gsm_toolkit.log"
    errors = [ln for ln in (log.read_text(encoding="utf-8", errors="replace").splitlines() if log.exists() else [])
              if "[ERROR]" in ln or "[CRITICAL]" in ln][-50:]
    try:
        import PySide6
        qt = PySide6.__version__
    except ImportError:
        qt = "brak"
    return {"wersja": __version__, "python": sys.version.split()[0], "system": platform.platform(), "PySide6": qt,
            "ostatni_crash": crash.read_text(encoding="utf-8") if crash.exists() else "brak",
            "ostatnie_błędy_w_logu": errors or ["brak"],
            "brakujące_narzędzia": [t["narzędzie"] for t in tool_status() if not t["dostępne"]]}


def _autosave(c: RunCtx):
    from gsm_toolkit.core.config import get_config
    from gsm_toolkit.core.paths import log_dir
    cfg = get_config()
    if c.p("level"):
        cfg.set("log_level", c.p("level"))
        from gsm_toolkit.core.logging_setup import setup_logging
        setup_logging(c.p("level"))
    return {"autozapis": "włączony zawsze (RotatingFileHandler 2 MB × 10 plików)", "katalog": str(log_dir()),
            "poziom": cfg.get("log_level"), "historia_operacji": "każda akcja zapisywana w SQLite (tabela operations)"}


def _repair_report(c: RunCtx):
    from gsm_toolkit.core.database import get_db
    from gsm_toolkit.core.reports import full_repair_report
    db = get_db()
    serial = c.p("serial") or c.serial or ""
    dev = next((d for d in db.devices() if d.get("serial") == serial), dict(c.device) or {"serial": serial})
    ops = db.operations(500, serial or None)
    diags = [o for o in ops if str(o.get("action", "")).startswith("svc.")]
    r = full_repair_report(dev, diags, ops, c.p("notes", ""))
    return {"zapisano": str(r.save(c.p("fmt", "html"), c.path("out") if c.p("out") else None)), "operacji": len(ops)}


FMT = Param("fmt", "Format", "choice", "html", ["html", "json", "pdf"])

ACTIONS = [
    Action("adm.devices", S, "Historia podłączonych urządzeń", _devices, status=FULL,
           covers=["Historia podłączonych urządzeń."], module="core.database"),
    Action("adm.ops", S, "Historia wykonanych operacji", _ops,
           [Param("limit", "Limit", "int", 200), Param("serial", "Tylko urządzenie (serial)")], status=FULL,
           covers=["Historia wykonanych operacji."], module="core.database"),
    Action("adm.logs", S, "Logi programu", _logs, [Param("lines", "Ostatnie linie", "int", 200)], status=FULL,
           covers=["Rejestrowanie logów."], module="core.logging_setup"),
    Action("adm.export", S, "Eksport raportów (historia)", _export,
           [FMT, Param("limit", "Limit operacji", "int", 500), Param("out", "Plik (opcjonalnie)", "save")], status=FULL,
           description="HTML/JSON; PDF przez Qt (QTextDocument).", covers=["Eksportowanie raportów."], module="core.reports"),
    Action("adm.update", S, "Sprawdzanie aktualizacji programu", _update_check,
           [Param("repo", "Repozytorium GitHub", default="solaris156/gsm-toolkit"),
            Param("on_start", "Sprawdzaj przy starcie", "bool", False)], status=FULL,
           description="GitHub Releases API (prywatne repo wymaga tokenu w zmiennej GITHUB_TOKEN).",
           covers=["Automatyczne aktualizacje programu."], module="core.updater.check_for_update"),
    Action("adm.models", S, "Aktualizacja bazy modeli", _models,
           [Param("source", "Źródło (URL/plik JSON, puste = wbudowane)"), Param("lookup", "Wyszukaj model")], status=FULL,
           covers=["Aktualizowanie baz modeli."], module="core.updater.update_model_db"),
    Action("adm.fwdb", S, "Aktualizacja bazy firmware", _fwdb,
           [Param("source", "Źródło (URL/plik JSON, puste = wbudowane)")], status=FULL,
           covers=["Aktualizowanie baz firmware."], module="core.updater.update_firmware_db"),
    Action("adm.users", S, "Konta użytkowników", _users,
           [Param("op", "Operacja", "choice", "lista", ["lista", "dodaj", "zmień hasło", "aktywuj", "dezaktywuj", "usuń",
                                                       "sprawdź hasło"]),
            Param("username", "Login"), Param("password", "Hasło", "password"),
            Param("role", "Rola", "choice", "technik", ["technik", "admin", "podgląd"])], status=FULL,
           description="Hasła: PBKDF2-SHA256 z solą.", covers=["Zarządzanie kontami użytkowników."], module="core.users"),
    Action("adm.profiles", S, "Profile serwisowe", _profiles,
           [Param("op", "Operacja", "choice", "lista", ["lista", "pokaż", "zapisz", "zastosuj", "usuń"]),
            Param("name", "Nazwa profilu"),
            Param("data", "Dane (JSON)", "multiline", placeholder='{"dry_run": false, "auto_backup": true}')], status=FULL,
           covers=["Zarządzanie profilami serwisowymi."], module="core.profiles"),
    Action("adm.plugins", S, "System wtyczek", _plugins, status=FULL,
           description="Wtyczki .py z ~/.local/share/gsm-toolkit/plugins oraz gsm_toolkit/plugins.",
           covers=["System wtyczek."], module="core.plugins"),
    Action("adm.modules", S, "Wykrywanie dostępnych modułów i narzędzi", _modules, status=FULL,
           covers=["Automatyczne wykrywanie dostępnych modułów."], module="core.plugins.discover_modules, core.tools"),
    Action("adm.ui", S, "Konfiguracja interfejsu", _ui,
           [Param("theme", "Motyw", "choice", "dark", ["dark", "light"]), Param("font_size", "Rozmiar czcionki", "int", 10),
            Param("device_poll_interval_ms", "Odświeżanie urządzeń [ms]", "int", 3000),
            Param("sidebar_compact", "Kompaktowy pasek boczny", "bool", False),
            Param("dry_run", "Domyślnie dry-run", "bool", True), Param("auto_backup", "Automatyczna kopia", "bool", True)],
           status=FULL, covers=["Konfiguracja interfejsu."], module="core.config, gui.theme"),
    Action("adm.lang", S, "Język interfejsu", _lang, [Param("language", "Język", "choice", "pl", ["pl", "en"])],
           status=FULL, covers=["Wielojęzyczny interfejs."], module="core.i18n"),
    Action("adm.notify", S, "Powiadomienia (test)", _notify,
           [Param("title", "Tytuł", default="GSM Toolkit"), Param("message", "Treść", default="Test powiadomienia"),
            Param("level", "Poziom", "choice", "info", ["info", "success", "warning", "error"])], status=FULL,
           covers=["System powiadomień."], module="core.notifications"),
    Action("adm.crash", S, "Diagnostyka błędów programu", _crash, status=FULL,
           covers=["Diagnostyka błędów programu."], module="core.logging_setup (excepthook, crash_last.txt)"),
    Action("adm.autosave", S, "Automatyczne zapisywanie logów", _autosave,
           [Param("level", "Poziom logowania", "choice", "", ["", "DEBUG", "INFO", "WARNING", "ERROR"])], status=FULL,
           covers=["Automatyczne zapisywanie logów."], module="core.logging_setup"),
    Action("adm.repair_report", S, "Pełny raport naprawy", _repair_report,
           [Param("serial", "Numer seryjny (puste = bieżące urządzenie)"), Param("notes", "Notatki technika", "multiline"),
            FMT, Param("out", "Plik (opcjonalnie)", "save")], status=FULL,
           covers=["Eksportowanie pełnego raportu naprawy."], module="core.reports.full_repair_report"),
]
