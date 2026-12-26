"""Identyfikacja i diagnostyka urządzenia Android przez ADB.

Funkcje parse_* są czyste (testowane na danych syntetycznych); collect_* wymagają urządzenia.
"""
from __future__ import annotations

import re
from typing import Any

from gsm_toolkit.protocols.adb import Adb


# ---------------------------------------------------------------- parsery ---
def parse_battery(text: str) -> dict[str, Any]:
    kv = {}
    for line in text.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            kv[k.strip()] = v.strip()
    health = {"1": "nieznany", "2": "dobry", "3": "przegrzanie", "4": "uszkodzona", "5": "przepięcie",
              "6": "błąd", "7": "zimna"}
    status = {"1": "nieznany", "2": "ładowanie", "3": "rozładowywanie", "4": "nie ładuje", "5": "pełna"}
    plugged = []
    for src in ("AC", "USB", "Wireless", "Dock"):
        if kv.get(f"{src} powered") == "true":
            plugged.append(src)
    temp = kv.get("temperature")
    return {
        "poziom_%": int(kv["level"]) if kv.get("level", "").isdigit() else None,
        "stan_ładowania": status.get(kv.get("status", ""), kv.get("status", "")),
        "zasilanie": ", ".join(plugged) or "brak",
        "kondycja": health.get(kv.get("health", ""), kv.get("health", "")),
        "temperatura_C": int(temp) / 10 if temp and temp.lstrip("-").isdigit() else None,
        "napięcie_mV": int(kv["voltage"]) if kv.get("voltage", "").isdigit() else None,
        "technologia": kv.get("technology", ""),
        "cykle": kv.get("Charge counter", kv.get("cycle count", "")),
        "obecna": kv.get("present", ""),
    }


def parse_meminfo(text: str) -> dict[str, int]:
    out = {}
    for m in re.finditer(r"^(\w+):\s+(\d+) kB", text, re.M):
        out[m.group(1)] = int(m.group(2)) * 1024
    return out


def parse_df(text: str) -> list[dict]:
    rows = []
    lines = text.strip().splitlines()
    for line in lines[1:]:
        parts = line.split()
        if len(parts) >= 6 and parts[1].isdigit():
            rows.append({"system_plików": parts[0], "rozmiar": int(parts[1]) * 1024, "zajęte": int(parts[2]) * 1024,
                         "wolne": int(parts[3]) * 1024, "użycie": parts[4], "punkt": parts[5]})
    return rows


def parse_wm_size(text: str) -> str:
    m = re.findall(r"(?:Physical|Override) size:\s*(\d+x\d+)", text)
    return m[-1] if m else ""


def parse_wm_density(text: str) -> str:
    m = re.findall(r"(?:Physical|Override) density:\s*(\d+)", text)
    return m[-1] if m else ""


def parse_service_call_string(text: str) -> str:
    """Dekoduje String16 z wyjścia `service call` (Parcel w hex, little-endian)."""
    words = re.findall(r"0x[0-9a-fA-F]+:\s+((?:[0-9a-fA-F]{8}\s+){1,4})", text)
    raw = b""
    for group in words:
        for w in group.split():
            raw += int(w, 16).to_bytes(4, "little")
    if len(raw) < 8:
        return ""
    status = int.from_bytes(raw[0:4], "little", signed=True)
    length = int.from_bytes(raw[4:8], "little", signed=True)
    if status != 0 or length <= 0:
        return ""
    return raw[8:8 + length * 2].decode("utf-16-le", "replace")


def luhn_ok(num: str) -> bool:
    if not num.isdigit():
        return False
    total = 0
    for i, ch in enumerate(reversed(num)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def parse_partitions_byname(text: str) -> list[dict]:
    out = []
    for m in re.finditer(r"\s([\w\-.]+)\s+->\s+(/dev/block/\S+)", text):
        out.append({"nazwa": m.group(1), "urządzenie": m.group(2)})
    return out


def parse_proc_partitions(text: str) -> dict[str, int]:
    out = {}
    for line in text.splitlines():
        p = line.split()
        if len(p) == 4 and p[2].isdigit():
            out[p[3]] = int(p[2]) * 1024
    return out


def parse_mounts(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        p = line.split()
        if len(p) >= 4 and p[1].startswith("/"):
            if p[2] in ("ext4", "f2fs", "erofs", "vfat", "exfat", "fuse", "sdcardfs", "squashfs"):
                out.append({"urządzenie": p[0], "punkt": p[1], "typ": p[2], "opcje": p[3].split(",")[0]})
    return out


def parse_cpuinfo(text: str) -> dict:
    info: dict = {}
    cores = 0
    for line in text.splitlines():
        if ":" not in line:
            continue
        k, v = (s.strip() for s in line.split(":", 1))
        if k == "processor":
            cores += 1
        elif k in ("Hardware", "model name", "CPU implementer", "CPU part", "Features") and k not in info:
            info[k] = v
    info["rdzenie"] = cores
    return info


# ----------------------------------------------------------- kolekcjonery ---
PROP_MAP = {
    "producent": "ro.product.manufacturer", "marka": "ro.product.brand", "model": "ro.product.model",
    "urządzenie": "ro.product.device", "nazwa": "ro.product.name", "numer seryjny": "ro.serialno",
    "Android": "ro.build.version.release", "SDK": "ro.build.version.sdk",
    "firmware (build)": "ro.build.display.id", "fingerprint": "ro.build.fingerprint",
    "incremental": "ro.build.version.incremental", "bootloader": "ro.bootloader",
    "baseband (modem)": "gsm.version.baseband", "platforma": "ro.board.platform", "hardware": "ro.hardware",
    "chipset": "ro.soc.model", "producent SoC": "ro.soc.manufacturer", "ABI": "ro.product.cpu.abi",
    "ABI lista": "ro.product.cpu.abilist", "poprawki bezpieczeństwa": "ro.build.version.security_patch",
    "stan bootloadera": "ro.boot.verifiedbootstate", "flash.locked": "ro.boot.flash.locked",
    "vbmeta": "ro.boot.vbmeta.device_state", "szyfrowanie": "ro.crypto.state", "typ szyfrowania": "ro.crypto.type",
    "SELinux": "ro.boot.selinux", "debuggable": "ro.debuggable", "build type": "ro.build.type",
    "slot A/B": "ro.boot.slot_suffix", "dynamic partitions": "ro.boot.dynamic_partitions",
    "operator (SIM)": "gsm.sim.operator.alpha", "stan SIM": "gsm.sim.state", "kraj SIM": "gsm.sim.operator.iso-country",
    "operator (sieć)": "gsm.operator.alpha", "typ sieci": "gsm.network.type", "roaming": "gsm.operator.isroaming",
    "CSC (Samsung)": "ro.csc.sales_code", "język": "persist.sys.locale",
}


def collect_props(adb: Adb) -> tuple[dict[str, str], dict[str, str]]:
    props = adb.getprop()
    assert isinstance(props, dict)
    named = {label: props.get(key, "") for label, key in PROP_MAP.items()}
    if not named["numer seryjny"]:
        named["numer seryjny"] = props.get("ro.boot.serialno", adb.serial or "")
    if not named["chipset"]:
        named["chipset"] = props.get("ro.chipname", props.get("ro.mediatek.platform", ""))
    return named, props


def read_imei(adb: Adb) -> dict:
    """IMEI przez `service call iphonesubinfo` (działa zwykle do Androida 10 lub z uprawnieniami).

    Tylko ODCZYT. Zmiana IMEI nie jest i nie będzie obsługiwana.
    """
    sdk = int((adb.getprop("ro.build.version.sdk") or "0").strip() or 0)
    results = {}
    codes = [1, 4] if sdk < 30 else [1, 3, 4]
    for slot in (0, 1):
        for code in codes:
            cmd = f"service call iphonesubinfo {code}" if slot == 0 else f"service call iphonesubinfo {code} i32 {slot}"
            if sdk >= 30:
                cmd += " s16 com.android.shell"
            val = parse_service_call_string(adb.shell(cmd))
            if val.isdigit() and len(val) in (14, 15):
                results[f"IMEI{slot + 1}"] = val + ("" if luhn_ok(val) else " (błędna suma Luhn)")
                break
    if not results:
        results["IMEI"] = "niedostępny (Android 10+ ogranicza dostęp; wybierz *#06# na telefonie)"
    return results


def collect_all(adb: Adb) -> dict[str, Any]:
    named, props = collect_props(adb)
    mem = parse_meminfo(adb.shell("cat /proc/meminfo"))
    wm = adb.shell("wm size")
    info: dict[str, Any] = {
        "Identyfikacja": {k: named[k] for k in ("producent", "marka", "model", "urządzenie", "nazwa", "numer seryjny")},
        "IMEI": read_imei(adb),
        "System": {k: named[k] for k in ("Android", "SDK", "firmware (build)", "incremental", "fingerprint", "build type", "język")},
        "Bootloader": {k: named[k] for k in ("bootloader", "stan bootloadera", "flash.locked", "vbmeta", "slot A/B")},
        "Procesor": {**{k: named[k] for k in ("platforma", "hardware", "chipset", "producent SoC", "ABI", "ABI lista")},
                     **parse_cpuinfo(adb.shell("cat /proc/cpuinfo"))},
        "RAM": {"całkowita": mem.get("MemTotal", 0), "dostępna": mem.get("MemAvailable", 0), "swap": mem.get("SwapTotal", 0)},
        "Pamięć wewnętrzna": parse_df(adb.shell("df -k /data /system /sdcard 2>/dev/null")),
        "Bateria": parse_battery(adb.shell("dumpsys battery")),
        "Ekran": {"rozdzielczość": parse_wm_size(wm), "gęstość_dpi": parse_wm_density(adb.shell("wm density")),
                  "jasność": adb.shell("settings get system screen_brightness"),
                  "odświeżanie": adb.shell("dumpsys display | grep -m1 -o 'fps=[0-9.]*'")},
        "Sieć komórkowa": {k: named[k] for k in ("operator (sieć)", "typ sieci", "roaming", "baseband (modem)")},
        "SIM": {k: named[k] for k in ("stan SIM", "operator (SIM)", "kraj SIM")},
        "Zabezpieczenia": {k: named[k] for k in ("poprawki bezpieczeństwa", "szyfrowanie", "typ szyfrowania", "SELinux", "debuggable")}
                          | {"SELinux (getenforce)": adb.shell("getenforce")},
        "Root": adb.is_root(),
        "Partycje": parse_partitions_byname(adb.shell("ls -l /dev/block/by-name/ 2>/dev/null || ls -l /dev/block/bootdevice/by-name/")),
        "Systemy plików": parse_mounts(adb.shell("cat /proc/mounts")),
        "Samsung": {"CSC": named["CSC (Samsung)"]} if named["CSC (Samsung)"] else {},
    }
    return info


def summary(adb: Adb) -> dict[str, str]:
    """Skrót do panelu urządzenia (szybki odczyt)."""
    p = adb.getprop()
    assert isinstance(p, dict)
    bat = parse_battery(adb.shell("dumpsys battery"))
    return {"producent": p.get("ro.product.manufacturer", ""), "model": p.get("ro.product.model", ""),
            "android": p.get("ro.build.version.release", ""), "chipset": p.get("ro.soc.model") or p.get("ro.board.platform", ""),
            "bateria": f"{bat['poziom_%']}% {bat['temperatura_C']}°C" if bat["poziom_%"] is not None else "",
            "patch": p.get("ro.build.version.security_patch", ""), "serial": adb.serial or p.get("ro.serialno", "")}


def adb_diagnostics(adb: Adb) -> dict:
    """Diagnostyka komunikacji ADB i wykrywanie błędów komunikacji."""
    res: dict = {}
    try:
        res["wersja adb"] = adb.raw("version", timeout=10).splitlines()[0]
        devs = adb.devices()
        res["urządzenia"] = [d.__dict__ for d in devs]
        problems = []
        for d in devs:
            if d.state == "unauthorized":
                problems.append(f"{d.serial}: nieautoryzowane — zaakceptuj klucz RSA na ekranie telefonu.")
            elif d.state == "offline":
                problems.append(f"{d.serial}: offline — odłącz/podłącz kabel, `adb kill-server`.")
            elif d.state == "no":
                problems.append(f"{d.serial}: brak uprawnień — zainstaluj reguły udev.")
        if not devs:
            problems.append("Brak urządzeń ADB: włącz debugowanie USB (Opcje programisty), sprawdź kabel danych i reguły udev.")
        if devs and adb.serial:
            echo = adb.shell("echo gsm-ok", timeout=10)
            if echo != "gsm-ok":
                problems.append(f"Błąd komunikacji: odpowiedź powłoki '{echo[:80]}'")
        res["problemy"] = problems or ["Komunikacja ADB poprawna"]
    except Exception as e:  # celowo szeroko: to diagnostyka
        res["błąd"] = str(e)
    return res
