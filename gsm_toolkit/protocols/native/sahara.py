"""Qualcomm Sahara (EDL 9008): handshake, tryb poleceń (serial/HWID/PK hash/SBL), wysyłanie programmera.

Na podstawie publicznej dokumentacji protokołu (80-N1008-1) i implementacji open-source (bkerler/edl).
"""
from __future__ import annotations

import struct
from pathlib import Path

from gsm_toolkit.platforms.qualcomm import chipset_from_hwid
from gsm_toolkit.protocols.native.transport import Transport, TransportError

HELLO, HELLO_RESP, READ_DATA, END_IMAGE_TX, DONE, DONE_RESP, RESET, RESET_RESP = 1, 2, 3, 4, 5, 6, 7, 8
CMD_READY, CMD_SWITCH_MODE, CMD_EXEC, CMD_EXEC_RESP, CMD_EXEC_DATA = 0xB, 0xC, 0xD, 0xE, 0xF
READ_DATA_64 = 0x12
MODE_IMAGE_TX_PENDING, MODE_IMAGE_TX_COMPLETE, MODE_MEMORY_DEBUG, MODE_COMMAND = 0, 1, 2, 3
EXEC_SERIAL, EXEC_HWID, EXEC_PK_HASH, EXEC_SBL_VERSION = 1, 2, 3, 7
STATUS_TEXT = {0: "OK", 1: "nieprawidłowe polecenie", 2: "błąd protokołu", 3: "nieprawidłowy nagłówek",
               0x0B: "błąd uwierzytelnienia obrazu (podpis/PK hash niezgodny)", 0x1B: "przekroczony czas"}


class SaharaError(TransportError):
    pass


def pack_hello_resp(mode: int, version: int = 2, version_min: int = 1, status: int = 0) -> bytes:
    return struct.pack("<6I", HELLO_RESP, 0x30, version, version_min, status, mode) + b"\0" * 24


class SaharaClient:
    def __init__(self, transport: Transport, log=None):
        self.t = transport
        self.log = log or (lambda s: None)
        self.hello: dict = {}

    # -- pakiety --
    def _recv(self, timeout: float = 5.0) -> tuple[int, bytes]:
        hdr = self.t.read_exact(8, timeout)
        cmd, length = struct.unpack("<II", hdr)
        if length < 8 or length > 0x1000:
            raise SaharaError(f"Nieprawidłowa długość pakietu Sahara: {length}")
        body = self.t.read_exact(length - 8, timeout) if length > 8 else b""
        return cmd, body

    def _expect(self, want: int, timeout: float = 5.0) -> bytes:
        cmd, body = self._recv(timeout)
        if cmd == END_IMAGE_TX and want != END_IMAGE_TX:
            _img, status = struct.unpack_from("<II", body)
            raise SaharaError(f"Urządzenie zakończyło transfer: {STATUS_TEXT.get(status, hex(status))}")
        if cmd != want:
            raise SaharaError(f"Oczekiwano pakietu 0x{want:x}, otrzymano 0x{cmd:x}")
        return body

    def _send(self, cmd: int, payload: bytes = b"") -> None:
        self.t.write(struct.pack("<II", cmd, 8 + len(payload)) + payload)

    # -- handshake --
    def connect(self, timeout: float = 5.0) -> dict:
        body = self._expect(HELLO, timeout)
        ver, ver_min, max_len, mode = struct.unpack_from("<4I", body)
        self.hello = {"version": ver, "version_min": ver_min, "max_cmd_len": max_len, "mode": mode}
        self.log(f"Sahara HELLO: wersja {ver}, tryb {mode}")
        return self.hello

    def _exec(self, client_cmd: int) -> bytes:
        self._send(CMD_EXEC, struct.pack("<I", client_cmd))
        body = self._expect(CMD_EXEC_RESP)
        rc, length = struct.unpack_from("<II", body)
        if rc != client_cmd:
            raise SaharaError("Niezgodna odpowiedź CMD_EXEC")
        self._send(CMD_EXEC_DATA, struct.pack("<I", client_cmd))
        return self.t.read_exact(length) if length else b""

    def command_mode_info(self) -> dict:
        """Wejście w tryb poleceń, odczyt identyfikatorów, powrót do trybu przesyłania obrazu."""
        if not self.hello:
            self.connect()
        self.t.write(pack_hello_resp(MODE_COMMAND, version=min(self.hello.get("version", 2), 2)))
        cmd, body = self._recv()
        if cmd == END_IMAGE_TX or cmd == READ_DATA or cmd == READ_DATA_64:
            raise SaharaError("Urządzenie nie obsługuje trybu poleceń (Sahara v3 / już w transferze)")
        if cmd != CMD_READY:
            raise SaharaError(f"Oczekiwano CMD_READY, otrzymano 0x{cmd:x}")
        info: dict = {}
        serial = self._exec(EXEC_SERIAL)
        info["serial"] = f"0x{struct.unpack('<I', serial[:4])[0]:08x}"
        hw = self._exec(EXEC_HWID)
        hwid = struct.unpack("<Q", hw[:8])[0]
        info["hwid"] = f"0x{hwid:016x}"
        info["msm_id"] = f"0x{(hwid >> 32) & 0xFFFFFFFF:08x}"
        info["oem_id"] = f"0x{(hwid >> 16) & 0xFFFF:04x}"
        info["model_id"] = f"0x{hwid & 0xFFFF:04x}"
        pk = self._exec(EXEC_PK_HASH)
        n = 48 if len(pk) >= 96 and pk[:48] == pk[48:96] or len(pk) == 48 else 32
        info["pk_hash"] = pk[:n].hex()
        try:
            sbl = self._exec(EXEC_SBL_VERSION)
            info["sbl_version"] = f"0x{struct.unpack('<I', sbl[:4])[0]:08x}"
        except SaharaError:
            pass
        info["chipset"] = chipset_from_hwid(info["msm_id"])
        self._send(CMD_SWITCH_MODE, struct.pack("<I", MODE_IMAGE_TX_PENDING))
        self.hello = {}
        self.connect()
        return info

    def upload_loader(self, loader: Path | bytes, progress=None) -> dict:
        """Przesyła programmer (firehose) na żądania READ_DATA/READ_DATA_64."""
        data = loader if isinstance(loader, (bytes, bytearray)) else Path(loader).read_bytes()
        if not self.hello:
            self.connect()
        self.t.write(pack_hello_resp(MODE_IMAGE_TX_PENDING, version=min(self.hello.get("version", 2), 2)))
        sent = 0
        while True:
            cmd, body = self._recv(10)
            if cmd == READ_DATA:
                image_id, off, length = struct.unpack_from("<3I", body)
            elif cmd == READ_DATA_64:
                image_id, off, length = struct.unpack_from("<3Q", body)
            elif cmd == END_IMAGE_TX:
                image_id, status = struct.unpack_from("<II", body)
                if status != 0:
                    raise SaharaError(f"Programmer odrzucony: {STATUS_TEXT.get(status, hex(status))}")
                break
            else:
                raise SaharaError(f"Nieoczekiwany pakiet 0x{cmd:x} podczas przesyłania loadera")
            if off + length > len(data):
                raise SaharaError("Urządzenie żąda danych poza plikiem programmera (zły loader?)")
            self.t.write(bytes(data[off:off + length]))
            sent += length
            if progress:
                progress(min(off + length, len(data)), len(data))
        self._send(DONE)
        body = self._expect(DONE_RESP)
        status = struct.unpack_from("<I", body)[0]
        self.log(f"Programmer przesłany ({sent} B), image_id={image_id}")
        return {"image_id": image_id, "wysłano_B": sent, "status": "complete" if status == 1 else "pending"}

    def reset(self) -> None:
        self._send(RESET)
        self._expect(RESET_RESP)
