"""Natywny klient Unisoc/Spreadtrum BootROM/FDL (protokół BSL, ramki HDLC 0x7E) przez USB 1782:4D00.

Zakres: CHECK_BAUD -> wersja BootROM, CONNECT, wysyłanie i uruchamianie FDL1/FDL2 (np. z pliku PAC),
rozpoznanie chipsetu z ciągu wersji. Odczyt/zapis partycji przez FDL2 pozostaje w spd_dump.
"""
from __future__ import annotations

import struct
from pathlib import Path

from gsm_toolkit.protocols.native.transport import Transport, TransportError

SPD_VID, SPD_PID = 0x1782, 0x4D00
HDLC_FLAG, HDLC_ESC = 0x7E, 0x7D

CMD_CONNECT, CMD_START_DATA, CMD_MIDST_DATA, CMD_END_DATA, CMD_EXEC_DATA = 0x00, 0x01, 0x02, 0x03, 0x04
CMD_NORMAL_RESET = 0x05
REP_ACK, REP_VER = 0x80, 0x81
REP_NAMES = {0x82: "nieprawidłowa komenda", 0x83: "nieznana komenda", 0x84: "błąd operacji",
             0x85: "nieobsługiwana prędkość", 0x86: "pobieranie nie rozpoczęte", 0x87: "pobieranie powtórzone",
             0x88: "pobieranie zakończone przedwcześnie", 0x89: "zły adres", 0x8A: "zły rozmiar",
             0x8B: "błąd weryfikacji", 0x8C: "brak weryfikacji"}

FDL1_DEFAULT_ADDR, FDL2_DEFAULT_ADDR = 0x5000, 0x9EFFFE00


class BslError(TransportError):
    pass


def crc16_bsl(data: bytes, crc: int = 0) -> int:
    """CRC-16 BootROM (wielomian 0x1021, init 0, bez odbicia — CRC-16/XMODEM)."""
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else crc << 1
            crc &= 0xFFFF
    return crc


def fdl_checksum(data: bytes) -> int:
    """Suma kontrolna FDL (jak spd_checksum): suma słów 16-bit LE, złożenie, negacja, zamiana bajtów."""
    s = sum(data[i] | (data[i + 1] << 8) for i in range(0, len(data) - 1, 2))
    if len(data) & 1:
        s += data[-1]
    s = (s >> 16) + (s & 0xFFFF)
    s += s >> 16
    s = ~s & 0xFFFF
    return ((s >> 8) | (s << 8)) & 0xFFFF


def escape(data: bytes) -> bytes:
    out = bytearray()
    for b in data:
        if b in (HDLC_FLAG, HDLC_ESC):
            out += bytes([HDLC_ESC, b ^ 0x20])
        else:
            out.append(b)
    return bytes(out)


def unescape(data: bytes) -> bytes:
    out, it = bytearray(), iter(data)
    for b in it:
        out.append((next(it, 0) ^ 0x20) if b == HDLC_ESC else b)
    return bytes(out)


def encode_frame(cmd: int, payload: bytes = b"", mode: str = "crc") -> bytes:
    body = struct.pack(">HH", cmd, len(payload)) + payload
    chk = crc16_bsl(body) if mode == "crc" else fdl_checksum(body)
    return bytes([HDLC_FLAG]) + escape(body + struct.pack(">H", chk)) + bytes([HDLC_FLAG])


def decode_frame(frame: bytes, mode: str = "crc") -> tuple[int, bytes]:
    """frame bez flag 0x7E; zwraca (typ, dane). Akceptuje oba rodzaje sumy (BootROM i FDL)."""
    raw = unescape(frame)
    if len(raw) < 6:
        raise BslError(f"Za krótka ramka BSL ({len(raw)} B)")
    cmd, ln = struct.unpack(">HH", raw[:4])
    if len(raw) != 6 + ln:
        raise BslError(f"Zła długość ramki BSL: nagłówek {ln}, dane {len(raw) - 6}")
    body, chk = raw[:-2], struct.unpack(">H", raw[-2:])[0]
    if chk not in (crc16_bsl(body), fdl_checksum(body)):
        raise BslError("Błędna suma kontrolna ramki BSL")
    return cmd, raw[4:-2]


class BslClient:
    def __init__(self, transport: Transport, log=None, chunk: int = 528):
        self.t = transport
        self.log = log or (lambda s: None)
        self.mode = "crc"          # BootROM: CRC16; po uruchomieniu FDL1: suma kontrolna FDL
        self.chunk = chunk
        self._buf = bytearray()

    def read_frame(self, timeout: float = 5.0) -> tuple[int, bytes]:
        import time
        end = time.monotonic() + timeout
        while True:
            while self._buf[:1] == bytes([HDLC_FLAG]) and len(self._buf) > 1 and self._buf[1] == HDLC_FLAG:
                del self._buf[0]
            if self._buf[:1] == bytes([HDLC_FLAG]):
                stop = self._buf.find(HDLC_FLAG, 1)
                if stop > 1:
                    frame = bytes(self._buf[1:stop])
                    del self._buf[:stop + 1]
                    return decode_frame(frame)
            elif self._buf:
                start = self._buf.find(HDLC_FLAG)
                del self._buf[:start if start >= 0 else len(self._buf)]
                continue
            left = end - time.monotonic()
            if left <= 0:
                raise BslError("Przekroczony czas oczekiwania na ramkę BSL")
            self._buf += self.t.read(4096, min(left, 1.0))

    def send(self, cmd: int, payload: bytes = b"") -> None:
        self.t.write(encode_frame(cmd, payload, self.mode))

    def expect_ack(self, what: str) -> None:
        cmd, data = self.read_frame()
        if cmd != REP_ACK:
            raise BslError(f"{what}: odpowiedź 0x{cmd:02x} ({REP_NAMES.get(cmd, 'nieznana')})")

    def check_baud(self, tries: int = 5) -> str:
        """Wysyła 0x7E aż urządzenie odpowie ramką REP_VER (wersja BootROM/FDL)."""
        for _ in range(tries):
            self.t.write(bytes([HDLC_FLAG]))
            try:
                cmd, data = self.read_frame(1.0)
            except BslError:
                continue
            if cmd == REP_VER:
                ver = data.split(b"\0")[0].decode("ascii", "replace")
                self.log(f"Unisoc: wersja {ver}")
                return ver
        raise BslError("Brak odpowiedzi REP_VER (urządzenie nie jest w trybie Download?)")

    def connect(self) -> None:
        self.send(CMD_CONNECT)
        self.expect_ack("CONNECT")

    def send_data(self, data: bytes, addr: int, progress=None) -> None:
        self.send(CMD_START_DATA, struct.pack(">II", addr, len(data)))
        self.expect_ack("START_DATA")
        for off in range(0, len(data), self.chunk):
            self.send(CMD_MIDST_DATA, data[off:off + self.chunk])
            self.expect_ack(f"MIDST_DATA @0x{off:x}")
            if progress:
                progress(min(off + self.chunk, len(data)), len(data))
        self.send(CMD_END_DATA)
        self.expect_ack("END_DATA")

    def exec_data(self) -> None:
        self.send(CMD_EXEC_DATA)
        self.expect_ack("EXEC_DATA")

    def load_fdl(self, fdl1: bytes, fdl2: bytes | None = None, addr1: int = FDL1_DEFAULT_ADDR,
                 addr2: int = FDL2_DEFAULT_ADDR, progress=None) -> dict:
        res = {"bootrom": self.check_baud()}
        self.connect()
        self.send_data(fdl1, addr1, progress)
        self.exec_data()
        self.mode = "checksum"
        res["fdl1"] = self.check_baud()
        self.connect()
        res["fdl1_adres"] = hex(addr1)
        if fdl2 is not None:
            self.chunk = max(self.chunk, 2048)
            self.send_data(fdl2, addr2, progress)
            self.exec_data()
            res["fdl2"] = "uruchomiony"
            res["fdl2_adres"] = hex(addr2)
        return res

    def reset(self) -> None:
        self.send(CMD_NORMAL_RESET)
        self.expect_ack("NORMAL_RESET")


def fdl_from_pac(pac_path: str | Path) -> dict:
    """Wyciąga FDL1/FDL2 (dane + adresy) z pliku PAC bez zapisu na dysk."""
    from gsm_toolkit.firmware.pac import PacFile
    pac = PacFile(pac_path)
    out = {"produkt": pac.product}
    for key, ids, default in (("fdl1", ("FDL", "FDL1"), FDL1_DEFAULT_ADDR), ("fdl2", ("FDL2",), FDL2_DEFAULT_ADDR)):
        e = next((x for x in (pac.find(i) for i in ids) if x), None)
        if not e or not e.size:
            raise ValueError(f"PAC nie zawiera {key.upper()}")
        with open(pac.path, "rb") as f:
            f.seek(e.data_offset)
            data = f.read(e.size)
        if len(data) != e.size:
            raise ValueError(f"Ucięte dane {key.upper()} w PAC")
        out[key] = data
        out[key + "_addr"] = next((a for a in e.addresses if a), default)
    return out


def bootrom_info(client: BslClient) -> dict:
    from gsm_toolkit.platforms.unisoc import chipset_from_string
    ver = client.check_baud()
    return {"bootrom": ver, "chipset": chipset_from_string(ver),
            "protokół": "BSL (BootROM SPRD" + ver.split("SPRD")[-1][:1] + ")" if "SPRD" in ver else "BSL"}


def open_spd_transport() -> Transport:
    from gsm_toolkit.protocols.native.transport import UsbBulkTransport
    return UsbBulkTransport(SPD_VID, SPD_PID)
