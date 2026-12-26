"""Akcje systemowe Androida: ustawienia, język, OTA, debugowanie USB, logi, kopia konfiguracji."""
from __future__ import annotations

import json
import shlex
import time
from pathlib import Path

from gsm_toolkit.core.safety import OpContext
from gsm_toolkit.protocols.adb import Adb

SETTINGS_INTENTS = {
    "Ustawienia główne": "android.settings.SETTINGS",
    "Sieć i internet": "android.settings.WIRELESS_SETTINGS",
    "Wi-Fi": "android.settings.WIFI_SETTINGS",
    "Sieć komórkowa": "android.settings.NETWORK_OPERATOR_SETTINGS",
    "Dane mobilne": "android.settings.DATA_ROAMING_SETTINGS",
    "Bluetooth": "android.settings.BLUETOOTH_SETTINGS",
    "Język": "android.settings.LOCALE_SETTINGS",
    "Opcje programisty": "android.settings.APPLICATION_DEVELOPMENT_SETTINGS",
    "Informacje o telefonie": "android.settings.DEVICE_INFO_SETTINGS",
    "Aktualizacja systemu": "android.settings.SYSTEM_UPDATE_SETTINGS",
    "Aplikacje": "android.settings.APPLICATION_SETTINGS",
    "Bateria": "android.intent.action.POWER_USAGE_SUMMARY",
    "Pamięć": "android.settings.INTERNAL_STORAGE_SETTINGS",
    "Data i czas": "android.settings.DATE_SETTINGS",
}
OTA_PACKAGES = ["com.google.android.gms/.update.SystemUpdateService", "com.wssyncmldm", "com.sec.android.soagent",
                "com.android.updater", "com.oplus.ota", "com.coloros.sau", "com.huawei.android.hwouc",
                "com.motorola.ccc.ota", "com.bbk.updater", "com.transsion.systemupdate"]
CONFIG_NAMESPACES = ("system", "secure", "global")


def open_settings(adb: Adb, name: str) -> str:
    action = SETTINGS_INTENTS.get(name, name)
    return adb.shell(f"am start -a {shlex.quote(action)}")


def set_locale(adb: Adb, locale: str, ctx: OpContext) -> str:
    """Zmiana języka: Android 13+ `cmd locale`, starsze — persist.sys.locale (root) lub otwarcie ustawień."""
    if not ctx.guard(f"Zmiana języka systemu na {locale}"):
        return "dry-run"
    sdk = int((adb.getprop("ro.build.version.sdk") or "0").strip() or 0)
    if sdk >= 33:
        out = adb.shell(f"cmd locale set-system-locales {shlex.quote(locale)}")
        if "Exception" not in out and "Unknown" not in out:
            return out or "OK"
    try:
        adb.root_shell(f"setprop persist.sys.locale {shlex.quote(locale)} && setprop ctl.restart zygote")
        return "Ustawiono przez setprop (root) — restart interfejsu"
    except PermissionError:
        open_settings(adb, "Język")
        return "Brak uprawnień do zmiany programowej — otwarto ustawienia języka na telefonie."


def ota_status(adb: Adb) -> dict:
    installed = adb.shell("pm list packages").replace("package:", "").split()
    disabled = adb.shell("pm list packages -d").replace("package:", "").split()
    res = {}
    for p in OTA_PACKAGES:
        pkg = p.split("/")[0]
        if pkg in installed:
            res[pkg] = "wyłączona" if pkg in disabled else "włączona"
    res["update_engine"] = adb.shell("getprop init.svc.update_engine") or "-"
    res["auto_update (global)"] = adb.shell("settings get global ota_disable_automatic_update")
    return res


def set_ota_auto(adb: Adb, enabled: bool, ctx: OpContext) -> str:
    if not ctx.guard(f"{'Włączenie' if enabled else 'Wyłączenie'} automatycznych aktualizacji OTA"):
        return "dry-run"
    return adb.shell(f"settings put global ota_disable_automatic_update {0 if enabled else 1}") or "OK"


USB_DEBUG_GUIDE = (
    "Debugowania USB nie można włączyć zdalnie na zablokowanym telefonie (wymóg bezpieczeństwa Androida).\n"
    "1. Ustawienia → Informacje o telefonie → 7× stuknij 'Numer kompilacji'.\n"
    "2. Ustawienia → System → Opcje programisty → Debugowanie USB.\n"
    "3. Podłącz kabel i zaakceptuj klucz RSA komputera.\n"
    "Xiaomi: dodatkowo 'Debugowanie USB (ustawienia zabezpieczeń)'. Samsung: tryb 'Transfer plików'.")


def enable_usb_debugging(adb: Adb | None, ctx: OpContext) -> str:
    """Gdy ADB już działa (np. recovery/ADB przez Wi-Fi) — utrwala ustawienie; w innym wypadku instrukcja."""
    if adb is None or adb.state() != "device":
        return USB_DEBUG_GUIDE
    if not ctx.guard("Ustawienie adb_enabled=1 i development_settings_enabled=1"):
        return "dry-run"
    adb.shell("settings put global development_settings_enabled 1")
    return adb.shell("settings put global adb_enabled 1") or "OK"


def system_info(adb: Adb) -> dict:
    return {"uptime": adb.shell("uptime"), "kernel": adb.shell("uname -a"),
            "procesy (top)": adb.shell("top -b -n 1 -m 10 2>/dev/null | head -20"),
            "usługi": adb.shell("getprop | grep init.svc | head -60")}


def backup_config(adb: Adb, out: Path, device_serial: str) -> Path:
    """Kopia konfiguracji urządzenia: settings system/secure/global + wybrane właściwości + lista pakietów."""
    data = {"format": "gsm-toolkit-config-v1", "device_serial": device_serial, "created": time.time(), "settings": {}}
    for ns in CONFIG_NAMESPACES:
        kv = {}
        for line in adb.shell(f"settings list {ns}", timeout=60).splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                kv[k] = v
        data["settings"][ns] = kv
    data["packages"] = adb.shell("pm list packages -3").replace("package:", "").split()
    data["disabled"] = adb.shell("pm list packages -d").replace("package:", "").split()
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    return out


SAFE_RESTORE_KEYS = {
    "system": {"screen_off_timeout", "screen_brightness", "screen_brightness_mode", "font_scale", "haptic_feedback_enabled",
               "accelerometer_rotation", "time_12_24", "sound_effects_enabled", "dtmf_tone"},
    "secure": {"default_input_method", "enabled_input_methods", "location_mode", "accessibility_enabled"},
    "global": {"auto_time", "auto_time_zone", "stay_on_while_plugged_in", "wifi_sleep_policy", "window_animation_scale",
               "transition_animation_scale", "animator_duration_scale", "ota_disable_automatic_update"},
}


def restore_config(adb: Adb, backup: Path, ctx: OpContext, all_keys: bool = False) -> list[str]:
    """Przywraca ustawienia (domyślnie tylko bezpieczną białą listę kluczy) i stan wyłączonych aplikacji."""
    data = json.loads(backup.read_text(encoding="utf-8"))
    done = []
    for ns, kv in data.get("settings", {}).items():
        for k, v in kv.items():
            if not all_keys and k not in SAFE_RESTORE_KEYS.get(ns, set()):
                continue
            if ctx.guard(f"settings put {ns} {k}"):
                adb.shell(f"settings put {ns} {shlex.quote(k)} {shlex.quote(v)}")
            done.append(f"{ns}/{k}={v}")
    for pkg in data.get("disabled", []):
        if ctx.guard(f"pm disable-user {pkg}"):
            adb.shell(f"pm disable-user --user 0 {shlex.quote(pkg)}")
        done.append(f"disable {pkg}")
    return done


def backup_user_data(adb: Adb, outdir: Path, folders: list[str] | None = None, ctx: OpContext | None = None) -> dict:
    """Kopia dostępnych danych użytkownika z pamięci współdzielonej (/sdcard)."""
    folders = folders or ["DCIM", "Pictures", "Download", "Documents", "Music", "Movies", "Recordings"]
    outdir.mkdir(parents=True, exist_ok=True)
    res = {}
    for i, f in enumerate(folders):
        remote = f"/sdcard/{f}"
        if adb.shell(f"[ -d {shlex.quote(remote)} ] && echo yes") != "yes":
            res[f] = "brak"
            continue
        try:
            adb.pull(remote, outdir, on_line=ctx.log if ctx else None)
            res[f] = "OK"
        except Exception as e:
            res[f] = f"błąd: {e}"
        if ctx:
            ctx.progress(i + 1, len(folders))
    return res


def export_service_logs(adb: Adb, outdir: Path) -> list[Path]:
    """Eksport logów serwisowych: logcat (main/system/crash/radio/events), dmesg, last_kmsg, tombstones (gdy dostępne)."""
    outdir.mkdir(parents=True, exist_ok=True)
    files = []
    for buf in ("main", "system", "crash", "radio", "events"):
        p = outdir / f"logcat_{buf}.txt"
        p.write_text(adb.logcat(5000, buf), encoding="utf-8")
        files.append(p)
    for name, cmd in {"dmesg.txt": "dmesg 2>&1 | tail -3000", "last_kmsg.txt": "cat /proc/last_kmsg /sys/fs/pstore/console-ramoops* 2>&1",
                      "dropbox.txt": "dumpsys dropbox --print 2>&1 | tail -3000", "getprop.txt": "getprop",
                      "recovery_last_log.txt": "cat /cache/recovery/last_log 2>&1", "tombstones.txt": "ls -l /data/tombstones 2>&1"}.items():
        p = outdir / name
        p.write_text(adb.shell(cmd, timeout=120), encoding="utf-8")
        files.append(p)
    return files
