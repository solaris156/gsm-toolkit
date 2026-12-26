"""Qualcomm DIAG/QCDM — ramkowanie HDLC, CRC-16/X.25 i podstawowe polecenia (czysty Python).

Implementacja wg publicznej dokumentacji libqcdm (ModemManager). Testowana na danych
syntetycznych; komunikacja z fizycznym modemem NIE była testowana.
Zapis elementów NV związanych z IMEI jest zablokowany (core.safety.FORBIDDEN_NV_ITEMS).
"""
from __future__ import annotations

import json
import struct
import time
from pathlib import Path

from gsm_toolkit.core.safety import FORBIDDEN_NV_ITEMS, ForbiddenOperation, OpContext, check_same_device

CMD_VERSION_INFO = 0x00
CMD_ESN = 0x01
CMD_STATUS = 0x0C
CMD_NV_READ = 0x26
CMD_NV_WRITE = 0x27
CMD_EXT_BUILD_ID = 0x7C
NV_ITEM_SIZE = 128

NV_NAMES = {0: "ESN", 6: "SCM", 10: "Pref mode", 441: "Band class pref", 453: "IMSI 11/12",
            550: "UE IMEI", 946: "Band pref (16-31)", 1877: "RF BC config", 2954: "Band pref (32-63)",
            4548: "WCDMA RRC version", 6828: "IMEI 2", 6873: "LTE band pref"}

_CRC_TABLE = []
for _i in range(256):
    _c = _i
    for _ in range(8):
        _c = (_c >> 1) ^ 0x8408 if _c & 1 else _c >> 1
    _CRC_TABLE.append(_c)


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc = (crc >> 8) ^ _CRC_TABLE[(crc ^ b) & 0xFF]
    return crc ^ 0xFFFF


def hdlc_encode(payload: bytes) -> bytes:
    raw = payload + struct.pack("<H", crc16(payload))
    out = bytearray()
    for b in raw:
        if b in (0x7E, 0x7D):
            out += bytes([0x7D, b ^ 0x20])
        else:
            out.append(b)
    out.append(0x7E)
    return bytes(out)


def hdlc_decode(frame: bytes) -> bytes:
    frame = frame.strip(b"\x7e") if frame.startswith(b"\x7e") else frame.rstrip(b"\x7e")
    out = bytearray()
    esc = False
    for b in frame:
        if esc:
            out.append(b ^ 0x20)
            esc = False
        elif b == 0x7D:
            esc = True
        else:
            out.append(b)
    if len(out) < 3:
        raise ValueError("Ramka DIAG za krótka")
    data, crc = bytes(out[:-2]), struct.unpack("<H", out[-2:])[0]
    if crc16(data) != crc:
        raise ValueError("Błędna suma CRC ramki DIAG")
    return data


def nv_read_request(item: int) -> bytes:
    return struct.pack("<BH", CMD_NV_READ, item) + b"\x00" * NV_ITEM_SIZE + struct.pack("<H", 0)


def parse_nv_response(data: bytes) -> dict:
    if len(data) < 3 or data[0] not in (CMD_NV_READ, CMD_NV_WRITE):
        raise ValueError(f"Nieoczekiwana odpowiedź DIAG: {data[:4].hex()}")
    item = struct.unpack_from("<H", data, 1)[0]
    payload = data[3:3 + NV_ITEM_SIZE]
    status = struct.unpack_from("<H", data, 3 + NV_ITEM_SIZE)[0] if len(data) >= 5 + NV_ITEM_SIZE else -1
    return {"item": item, "name": NV_NAMES.get(item, ""), "status": status, "data": payload.hex()}


def parse_version_info(data: bytes) -> dict:
    if not data or data[0] != CMD_VERSION_INFO or len(data) < 28:
        raise ValueError("Nieprawidłowa odpowiedź VERSION_INFO")
    t = lambda b: b.split(b"\x00")[0].decode("ascii", "replace")  # noqa: E731
    return {"comp_date": t(data[1:12]), "comp_time": t(data[12:20]), "rel_date": t(data[20:31]),
            "rel_time": t(data[31:39]), "model": t(data[39:47]) if len(data) >= 47 else ""}


class DiagPort:
    """Komunikacja DIAG po porcie szeregowym (ttyUSB/COM interfejsu DIAG)."""

    def __init__(self, port: str, baudrate: int = 115200, timeout: float = 2.0):
        from gsm_toolkit.protocols.serial_ports import open_port

        self.ser = open_port(port, baudrate, timeout)

    def close(self) -> None:
        self.ser.close()

    def command(self, payload: bytes) -> bytes:
        self.ser.reset_input_buffer()
        self.ser.write(hdlc_encode(payload))
        buf = bytearray()
        deadline = time.time() + self.ser.timeout + 1
        while time.time() < deadline:
            b = self.ser.read(1)
            if not b:
                continue
            buf += b
            if b == b"\x7e" and len(buf) > 1:
                break
        if not buf:
            raise TimeoutError("Brak odpowiedzi DIAG (sprawdź port i tryb DIAG)")
        return hdlc_decode(bytes(buf))

    def version(self) -> dict:
        return parse_version_info(self.command(bytes([CMD_VERSION_INFO])))

    def build_id(self) -> str:
        r = self.command(bytes([CMD_EXT_BUILD_ID]))
        return r[12:].split(b"\x00")[0].decode("ascii", "replace") if len(r) > 12 else ""

    def nv_read(self, item: int) -> dict:
        return parse_nv_response(self.command(nv_read_request(item)))

    def nv_write(self, item: int, data: bytes, ctx: OpContext) -> dict:
        if item in FORBIDDEN_NV_ITEMS:
            raise ForbiddenOperation(f"Zapis NV {item} ({NV_NAMES.get(item, 'identyfikator')}) jest zablokowany.")
        if not ctx.guard(f"DIAG NV_WRITE {item}"):
            return {"item": item, "dry_run": True}
        req = struct.pack("<BH", CMD_NV_WRITE, item) + data[:NV_ITEM_SIZE].ljust(NV_ITEM_SIZE, b"\x00") + b"\x00\x00"
        return parse_nv_response(self.command(req))


DEFAULT_BACKUP_ITEMS = [0, 6, 10, 441, 946, 1877, 2954, 4548, 6873] + list(range(1000, 1016))


def qcn_backup(port: str, out: Path, device_serial: str, items: list[int] | None = None, ctx: OpContext | None = None) -> Path:
    """Kopia NV (format JSON GSM Toolkit — nie binarny QCN QPST). IMEI pomijamy celowo."""
    dp = DiagPort(port)
    res = []
    try:
        for i, it in enumerate(items or DEFAULT_BACKUP_ITEMS):
            if it in FORBIDDEN_NV_ITEMS:
                continue
            try:
                res.append(dp.nv_read(it))
            except (ValueError, TimeoutError) as e:
                res.append({"item": it, "error": str(e)})
            if ctx:
                ctx.progress(i + 1, len(items or DEFAULT_BACKUP_ITEMS))
    finally:
        dp.close()
    out.write_text(json.dumps({"format": "gsm-toolkit-nv-v1", "device_serial": device_serial, "items": res}, indent=1))
    return out


def qcn_restore(port: str, backup: Path, device_serial: str, ctx: OpContext) -> list[dict]:
    data = json.loads(backup.read_text())
    check_same_device(data, device_serial)
    dp = DiagPort(port)
    out = []
    try:
        for it in data["items"]:
            if "data" not in it or it["item"] in FORBIDDEN_NV_ITEMS or it.get("status") not in (0, None):
                continue
            out.append(dp.nv_write(it["item"], bytes.fromhex(it["data"]), ctx))
    finally:
        dp.close()
    return out


def analyze_nv_backup(path: Path) -> dict:
    """Analiza danych NV z kopii: statusy, puste elementy, nazwy."""
    data = json.loads(Path(path).read_text())
    items = data.get("items", [])
    status_names = {0: "OK", 1: "BUSY", 2: "BADCMD", 3: "FULL", 4: "FAIL", 5: "NOTACTIVE", 6: "BADPARM", 7: "READONLY"}
    rows = []
    for it in items:
        raw = bytes.fromhex(it.get("data", "")) if it.get("data") else b""
        rows.append({"NV": it["item"], "nazwa": NV_NAMES.get(it["item"], ""), "status": status_names.get(it.get("status"), it.get("error", "?")),
                     "puste": raw.strip(b"\x00") == b"", "dane (16B)": raw[:16].hex()})
    return {"urządzenie": data.get("device_serial"), "elementów": len(items),
            "OK": sum(1 for it in items if it.get("status") == 0), "elementy": rows}
