"""Symulator modemu Qualcomm DIAG (HDLC + CRC-16/X.25) z magazynem NV i ramkami asynchronicznymi."""
import struct

from gsm_toolkit.protocols.diag import hdlc_decode, hdlc_encode
from gsm_toolkit.protocols.native.transport import LoopbackDevice

ESN = 0x80ABCDEF


class DiagSim(LoopbackDevice):
    def __init__(self, nv=None, async_noise=True):
        super().__init__()
        self.nv = nv if nv is not None else {0: struct.pack("<I", ESN), 10: b"\x04", 441: b"\xff\xff", 6873: b"\x01\x02"}
        self.async_noise = async_noise
        self.requests = []
        self.buf = bytearray()

    def _send(self, payload):
        self.respond(hdlc_encode(payload))

    def on_host_write(self, data):
        self.buf += data
        while (i := self.buf.find(0x7E)) >= 0:
            frame = bytes(self.buf[:i + 1])
            del self.buf[:i + 1]
            self._handle(hdlc_decode(frame))

    def _handle(self, req):
        self.requests.append(req[0])
        if self.async_noise:
            self._send(b"\x10\x00\x12\x00" + b"L" * 8)        # spontaniczna ramka logu
        cmd = req[0]
        if cmd == 0x00:
            self._send(b"\x00" + b"Dec 01 2026".ljust(11, b"\0") + b"12:00:00" + b"Dec 02 2026".ljust(11, b"\0")
                       + b"13:00:00" + b"SIMMODEM" + b"\0" * 8)
        elif cmd == 0x01:
            self._send(struct.pack("<BI", 1, ESN))
        elif cmd == 0x0C:
            p = bytearray(60)
            p[0] = 0x0C
            struct.pack_into("<I", p, 4, ESN)
            struct.pack_into("<H", p, 8, 3)
            struct.pack_into("<H", p, 39, 4145)
            self._send(bytes(p))
        elif cmd == 0x7C:
            self._send(b"\x7c" + b"\0" * 11 + b"MPSS.SIM.1.0\0")
        elif cmd == 0x26:
            item = struct.unpack_from("<H", req, 1)[0]
            data, st = (self.nv[item], 0) if item in self.nv else (b"", 5)
            self._send(struct.pack("<BH", 0x26, item) + data.ljust(128, b"\0") + struct.pack("<H", st))
        elif cmd == 0x27:
            self._send(b"\x13" + req[:8])                         # zapis nieobsługiwany w symulatorze
        else:
            self._send(b"\x13" + req[:8])
