"""Rozpoznawanie oficjalnych linków i nazw paczek firmware Xiaomi oraz Motoroli (bez pobierania z mirrorów)."""
from __future__ import annotations

import re
from urllib.parse import unquote, urlparse

XIAOMI_HOSTS = ("bigota.d.miui.com", "hugeota.d.miui.com", "ultimateota.d.miui.com", "cdnorg.d.miui.com",
                "bn.d.miui.com", "cdn-ota.azureedge.net", "bkt-sgp-miui-ota-update-alisgp.oss-ap-southeast-1.aliyuncs.com")
MOTOROLA_SUFFIXES = (".lenovo.com", ".motorola.com", ".motorola.net")

_MI_FASTBOOT = re.compile(r"^(?P<codename>[a-z0-9_]+?)_(?P<region>[a-z_]+?)_images_(?P<version>(?:V\d+(?:\.\d+){3}|OS\d+(?:\.\d+){3})"
                          r"\.[A-Z0-9]+)_(?P<date>\d{8})\.\d{4}\.\d{2}_(?P<android>\d+(?:\.\d+)?)_(?P<rest>.+?)\.tgz$", re.I)
_MI_RECOVERY = re.compile(r"^miui_(?P<device>[A-Za-z0-9]+?)_(?P<version>(?:V\d+(?:\.\d+){3}|OS\d+(?:\.\d+){3})\.[A-Z0-9]+"
                          r"|\d+\.\d+\.\d+)_(?P<md5>[0-9a-f]{10})_(?P<android>\d+(?:\.\d+)?)\.zip$", re.I)
_MI_REGIONS = {"MI": "Global", "EU": "Europa (EEA)", "CN": "Chiny", "IN": "Indie", "RU": "Rosja", "ID": "Indonezja",
               "TR": "Turcja", "TW": "Tajwan", "JP": "Japonia", "KR": "Korea", "LM": "Ameryka Łacińska"}

_MOTO = re.compile(r"^(?P<model>XT\d{4}(?:-\d+)?)_(?P<codename>[A-Z0-9]+)_(?P<channel>[A-Z0-9]+)_(?P<android>\d+)_"
                   r"(?P<build>[A-Z0-9.\-]+?)_(?P<rest>.*?)(?:\.xml)?\.zip$", re.I)


def _mi_region(version: str) -> str:
    m = re.search(r"\.[A-Z0-9]{3}([A-Z]{2})[A-Z]{2}$", version.upper())
    return _MI_REGIONS.get(m.group(1), m.group(1)) if m else ""


def recognize_xiaomi(name: str) -> dict | None:
    m = _MI_FASTBOOT.match(name)
    if m:
        return {"producent": "Xiaomi", "typ": "Fastboot ROM (.tgz)", "codename": m["codename"],
                "region_pakietu": m["region"], "wersja": m["version"], "region_wersji": _mi_region(m["version"]),
                "android": m["android"], "data": m["date"]}
    m = _MI_RECOVERY.match(name)
    if m:
        return {"producent": "Xiaomi", "typ": "Recovery ROM (.zip, payload.bin)", "urządzenie": m["device"],
                "wersja": m["version"], "region_wersji": _mi_region(m["version"]), "md5_prefiks": m["md5"],
                "android": m["android"]}
    return None


def recognize_motorola(name: str) -> dict | None:
    m = _MOTO.match(name)
    if not m:
        return None
    return {"producent": "Motorola", "typ": "Fastboot (flashfile.xml)", "model": m["model"].upper(),
            "codename": m["codename"].lower(), "kanał": m["channel"].upper(), "android": m["android"],
            "build": m["build"], "subsidy": "DEFAULT" if "subsidy-DEFAULT" in m["rest"] else m["rest"]}


def recognize_link(url: str) -> dict:
    """Ocena linku: czy host jest oficjalnym serwerem producenta oraz dane z nazwy pliku."""
    u = urlparse(url.strip())
    host = (u.hostname or "").lower()
    name = unquote(u.path.rstrip("/").split("/")[-1]) if u.path else unquote(url.strip())
    res: dict = {"host": host or "-", "plik": name}
    info = recognize_xiaomi(name) or recognize_motorola(name)
    if host in XIAOMI_HOSTS:
        res["oficjalny"], res["źródło"] = True, "serwer OTA Xiaomi"
    elif any(host == s[1:] or host.endswith(s) for s in MOTOROLA_SUFFIXES):
        res["oficjalny"], res["źródło"] = True, "serwer Lenovo/Motorola (LMSA/RSD)"
    else:
        res["oficjalny"] = False
        res["źródło"] = "nieoficjalny lub nieznany host — zweryfikuj sumę kontrolną przed użyciem" if host else "sama nazwa pliku"
    if u.scheme == "http" and res["oficjalny"]:
        res["uwagi"] = "link HTTP bez szyfrowania — sprawdź sumę kontrolną"
    res["paczka"] = info or "nie rozpoznano nazwy paczki"
    return res
