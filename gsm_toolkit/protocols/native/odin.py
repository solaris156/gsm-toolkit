"""Natywny protokół Samsung Odin/LOKE (Download Mode, USB 04E8:685D) — tylko odczyt.

Zakres: opcjonalne zapytanie DVIF (informacje o urządzeniu), handshake ODIN -> LOKE, sesja, typ urządzenia,
pobranie PIT (dump w częściach po 500 B), zakończenie sesji / restart. Flashowanie pozostaje w heimdall/odin4.
Pakiety sterujące: 1024 B (u32 LE typ, u32 LE żądanie, argumenty); odpowiedzi: 8 B (u32 typ, u32 wynik).
"""
from __future__ import annotations

import re
import struct

from gsm_toolkit.protocols.native.transport import Transport, TransportError

SAMSUNG_VID, DOWNLOAD_PID = 0x04E8, 0x685D
PACKET_SIZE = 1024
PIT_PART = 500

T_SESSION, T_PIT, T_FILE, T_END = 0x64, 0x65, 0x66, 0x67
S_BEGIN, S_DEVICE_TYPE = 0, 1
P_DUMP, P_PART, P_END = 1, 2, 3
E_END, E_REBOOT = 0, 1


class OdinError(TransportError):
    pass


def control_packet(kind: int, request: int, *args: int) -> bytes:
    return struct.pack(f"<II{len(args)}I", kind, request, *args).ljust(PACKET_SIZE, b"\0")


def parse_dvif(text: str) -> dict:
    """Odpowiedź DVIF: '@#klucz=wartość;...#@'."""
    m = re.search(r"@#(.*?)#@", text, re.S)
    body = m.group(1) if m else text
    out = {}
    for part in body.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


class OdinClient:
    def __init__(self, transport: Transport, log=None):
        self.t = transport
        self.log = log or (lambda s: None)
        self.session = False

    def dvif(self) -> dict:
        self.t.write(b"DVIF")
        raw = self.t.read(1024, 2.0)
        return parse_dvif(raw.decode("ascii", "replace")) if raw else {}

    def handshake(self) -> None:
        self.t.write(b"ODIN")
        r = self.t.read_exact(4, 5.0)
        if r != b"LOKE":
            raise OdinError(f"Zła odpowiedź na handshake ODIN: {r!r} (oczekiwano b'LOKE')")
        self.log("Odin: handshake ODIN/LOKE OK")

    def _control(self, kind: int, request: int, *args: int) -> int:
        self.t.write(control_packet(kind, request, *args))
        r = self.t.read_exact(8, 10.0)
        rkind, result = struct.unpack("<II", r)
        if rkind != kind:
            raise OdinError(f"Odpowiedź typu 0x{rkind:02x} zamiast 0x{kind:02x} (wynik {result})")
        return result

    def begin_session(self) -> dict:
        res = self._control(T_SESSION, S_BEGIN, 0)
        self.session = True
        # wynik != 0 oznacza protokół z obsługą większych części pliku (Odin 3.x+ / urządzenia od ok. 2014)
        return {"protokół": "v2+" if res else "v1", "wynik_sesji": res}

    def device_type(self) -> int:
        return self._control(T_SESSION, S_DEVICE_TYPE)

    def dump_pit(self, progress=None) -> bytes:
        size = self._control(T_PIT, P_DUMP)
        if not 0 < size <= 1 << 20:
            raise OdinError(f"Nieprawidłowy rozmiar PIT: {size}")
        data = bytearray()
        parts = (size + PIT_PART - 1) // PIT_PART
        for i in range(parts):
            self.t.write(control_packet(T_PIT, P_PART, i))
            want = min(PIT_PART, size - len(data))
            data += self.t.read_exact(want, 10.0)
            if progress:
                progress(len(data), size)
        self._control(T_PIT, P_END)
        return bytes(data)

    def end_session(self, reboot: bool = False) -> None:
        if self.session:
            self._control(T_END, E_END)
            if reboot:
                self._control(T_END, E_REBOOT)
            self.session = False

    def read_info(self, with_pit: bool = True, dvif: bool = False, progress=None) -> dict:
        res: dict = {}
        if dvif:
            res["dvif"] = self.dvif() or "brak odpowiedzi"
        self.handshake()
        res.update(self.begin_session())
        try:
            res["typ_urządzenia"] = self.device_type()
            if with_pit:
                from gsm_toolkit.platforms.samsung import analyze_pit, parse_pit
                pit_raw = self.dump_pit(progress)
                pit = parse_pit(pit_raw)
                res["pit"] = pit.to_dict()
                res["analiza_pit"] = analyze_pit(pit)
                res["_pit_raw"] = pit_raw
        finally:
            self.end_session()
        return res


def open_odin_transport() -> Transport:
    from gsm_toolkit.protocols.native.transport import UsbBulkTransport
    return UsbBulkTransport(SAMSUNG_VID, DOWNLOAD_PID)
