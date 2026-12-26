"""Zarządzanie konfiguracją połączeń: zapisane połączenia ADB TCP/IP, domyślne ścieżki narzędzi, port DIAG/META."""
from __future__ import annotations

import re

from gsm_toolkit.core.config import get_config


def list_connections() -> list[dict]:
    return list(get_config().get("connections", []) or [])


def save_connection(name: str, kind: str, address: str, options: dict | None = None) -> None:
    if kind == "adb_tcp" and not re.fullmatch(r"[\w.\-]+(:\d{1,5})?", address):
        raise ValueError("Adres ADB TCP musi mieć postać host[:port], np. 192.168.1.20:5555")
    conns = [c for c in list_connections() if c.get("name") != name]
    conns.append({"name": name, "kind": kind, "address": address, "options": options or {}})
    get_config().set("connections", conns)


def delete_connection(name: str) -> None:
    get_config().set("connections", [c for c in list_connections() if c.get("name") != name])


def connect(name: str) -> str:
    c = next((c for c in list_connections() if c.get("name") == name), None)
    if not c:
        raise KeyError(f"Brak połączenia '{name}'")
    if c["kind"] == "adb_tcp":
        from gsm_toolkit.protocols.adb import Adb
        return Adb().connect(c["address"])
    if c["kind"] == "serial":
        from gsm_toolkit.protocols.serial_ports import open_port
        p = open_port(c["address"], int(c.get("options", {}).get("baudrate", 115200)))
        p.close()
        return f"Port {c['address']} otwarty poprawnie"
    raise ValueError(f"Nieznany typ połączenia: {c['kind']}")


def enable_adb_tcp(serial: str | None, port: int = 5555) -> str:
    """Przełącza urządzenie podłączone po USB na ADB przez sieć (adb tcpip)."""
    from gsm_toolkit.protocols.adb import Adb
    a = Adb(serial)
    ip = re.search(r"inet (\d+\.\d+\.\d+\.\d+)/\d+.*wlan", a.shell("ip -f inet addr show wlan0 2>/dev/null; ip addr 2>/dev/null"))
    out = a.raw("tcpip", str(port))
    return out + (f"\nPołącz: {ip.group(1)}:{port}" if ip else "")
