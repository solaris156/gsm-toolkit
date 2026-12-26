"""Natywny klient MediaTek BROM/Preloader (port szeregowy CDC-ACM 0E8D:0003 / 0E8D:2000).

Tylko identyfikacja: handshake, HW code / sub code / wersje, target config (SBC/SLA/DAA), ME ID, SoC ID.
Operacje z Download Agentem (odczyt/zapis pamięci) pozostają w mtkclient.
"""
from __future__ import annotations

import struct

from gsm_toolkit.platforms.mediatek import chipset_from_hwcode
from gsm_toolkit.protocols.native.transport import Transport, TransportError

MTK_VID = 0x0E8D
PID_BROM, PID_PRELOADER = 0x0003, 0x2000
HANDSHAKE = bytes([0xA0, 0x0A, 0x50, 0x05])

CMD_GET_HW_SW_VER = 0xFC
CMD_GET_HW_CODE = 0xFD
CMD_GET_BL_VER = 0xFE
CMD_GET_VERSION = 0xFF
CMD_GET_TARGET_CONFIG = 0xD8
CMD_GET_ME_ID = 0xE1
CMD_GET_SOC_ID = 0xE7

TARGET_BITS = {"SBC (Secure Boot)": 0x01, "SLA (autoryzacja)": 0x02, "DAA (autoryzacja DA)": 0x04,
               "SW JTAG": 0x06, "EPP": 0x08, "certyfikat root": 0x10, "mem_read zablokowany": 0x20,
               "mem_write zablokowany": 0x40, "cmd_c8 zablokowany": 0x80}


class MtkBromError(TransportError):
    pass


def decode_target_config(cfg: int) -> dict:
    return {name: bool(cfg & bit) for name, bit in TARGET_BITS.items()}


class MtkBrom:
    def __init__(self, transport: Transport, log=None):
        self.t = transport
        self.log = log or (lambda s: None)

    def handshake(self, tries: int = 50) -> None:
        """Sekwencja A0 0A 50 05; urządzenie odpowiada negacją bitową każdego bajtu."""
        i = 0
        for _ in range(tries):
            b = HANDSHAKE[i]
            self.t.write(bytes([b]))
            r = self.t.read(1, 0.5)
            if r and r[-1] == (~b & 0xFF):
                i += 1
                if i == len(HANDSHAKE):
                    self.log("MTK: handshake OK")
                    return
            else:
                i = 0          # resynchronizacja (np. komunikat READY z preloadera)
                while self.t.read(4096, 0.05):
                    pass
        raise MtkBromError("Brak odpowiedzi na handshake BROM/Preloader (A0 0A 50 05)")

    def _echo(self, data: bytes) -> None:
        self.t.write(data)
        r = self.t.read_exact(len(data), 2.0)
        if r != data:
            raise MtkBromError(f"Błędne echo: wysłano {data.hex()}, odebrano {r.hex()}")

    def _u16(self) -> int:
        return struct.unpack(">H", self.t.read_exact(2, 2.0))[0]

    def _u32(self) -> int:
        return struct.unpack(">I", self.t.read_exact(4, 2.0))[0]

    def hw_code(self) -> tuple[int, int]:
        self._echo(bytes([CMD_GET_HW_CODE]))
        return self._u16(), self._u16()          # hw_code, status

    def hw_sw_ver(self) -> dict:
        self._echo(bytes([CMD_GET_HW_SW_VER]))
        sub, hwv, swv, st = struct.unpack(">4H", self.t.read_exact(8, 2.0))
        return {"hw_subcode": f"0x{sub:04x}", "hw_ver": f"0x{hwv:04x}", "sw_ver": f"0x{swv:04x}", "status": st}

    def bl_ver(self) -> int | None:
        """None = BootROM (echo 0xFE), inaczej wersja preloadera."""
        self.t.write(bytes([CMD_GET_BL_VER]))
        b = self.t.read_exact(1, 2.0)[0]
        return None if b == CMD_GET_BL_VER else b

    def brom_version(self) -> int:
        self.t.write(bytes([CMD_GET_VERSION]))
        return self.t.read_exact(1, 2.0)[0]

    def target_config(self) -> dict:
        self._echo(bytes([CMD_GET_TARGET_CONFIG]))
        cfg, st = self._u32(), self._u16()
        if st > 0xFF:
            return {"status": f"0x{st:04x}", "uwagi": "target config niedostępny (stary BROM/preloader)"}
        return {"raw": f"0x{cfg:08x}", **decode_target_config(cfg)}

    def _blob(self, cmd: int) -> str | None:
        self._echo(bytes([cmd]))
        n = self._u32()
        if n > 64:
            raise MtkBromError(f"Nieprawidłowa długość identyfikatora: {n}")
        data = self.t.read_exact(n, 2.0) if n else b""
        st = self._u16()
        return data.hex() if st == 0 and data else None

    def meid(self) -> str | None:
        return self._blob(CMD_GET_ME_ID)

    def socid(self) -> str | None:
        return self._blob(CMD_GET_SOC_ID)

    def info(self) -> dict:
        self.handshake()
        code, _ = self.hw_code()
        res: dict = {"hw_code": f"0x{code:04x}", "chipset": chipset_from_hwcode(code)}
        res.update(self.hw_sw_ver())
        res.pop("status", None)
        bl = self.bl_ver()
        res["tryb"] = "BROM" if bl is None else "Preloader"
        if bl is not None:
            res["wersja_preloadera"] = bl
        res["wersja_brom"] = f"0x{self.brom_version():02x}"
        res["target_config"] = self.target_config()
        res["me_id"] = self.meid() or "niedostępne"
        res["soc_id"] = self.socid() or "niedostępne"
        return res


def open_mtk_transport(port: str | None = None) -> Transport:
    from gsm_toolkit.protocols.native.transport import SerialTransport
    from gsm_toolkit.protocols.serial_ports import find_port
    port = port or find_port(MTK_VID, PID_BROM) or find_port(MTK_VID, PID_PRELOADER) or find_port(MTK_VID)
    if not port:
        raise TransportError("Nie znaleziono portu MediaTek (0E8D:0003 BROM / 0E8D:2000 Preloader). "
                             "Podłącz wyłączony telefon (ew. z przyciskiem głośności).")
    return SerialTransport(port, 115200)
