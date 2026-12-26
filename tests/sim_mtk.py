"""Symulator MediaTek BROM/Preloader zgodny z protokołem (echo komend, big-endian)."""
import struct

from gsm_toolkit.protocols.native.transport import LoopbackDevice


class MtkSim(LoopbackDevice):
    def __init__(self, hw_code=0x0766, preloader=False, target_config=0x05, noise=b"READY",
                 meid=bytes(range(16)), socid=bytes(range(32))):
        super().__init__()
        self.hw_code, self.preloader, self.cfg = hw_code, preloader, target_config
        self.meid, self.socid = meid, socid
        self.hs = 0
        self.noise = noise
        self.log = []

    def on_host_write(self, data):
        for b in data:
            self._byte(b)

    def _byte(self, b):
        seq = (0xA0, 0x0A, 0x50, 0x05)
        if self.hs < 4:
            if self.noise:                      # preloader wysyła najpierw "READY"
                self.respond(self.noise)
                self.noise = b""
                return
            if b == seq[self.hs]:
                self.respond(bytes([~b & 0xFF]))
                self.hs += 1
            else:
                self.hs = 0
                self.respond(b"\x00")
            return
        self.log.append(b)
        if b == 0xFD:
            self.respond(bytes([b]) + struct.pack(">HH", self.hw_code, 0))
        elif b == 0xFC:
            self.respond(bytes([b]) + struct.pack(">4H", 0x8A00, 0xCA00, 0x0000, 0))
        elif b == 0xFE:
            self.respond(b"\x02" if self.preloader else b"\xfe")
        elif b == 0xFF:
            self.respond(b"\x05")
        elif b == 0xD8:
            self.respond(bytes([b]) + struct.pack(">IH", self.cfg, 0))
        elif b in (0xE1, 0xE7):
            blob = self.meid if b == 0xE1 else self.socid
            self.respond(bytes([b]) + struct.pack(">I", len(blob)) + blob + struct.pack(">H", 0))
        else:
            self.respond(bytes([b]) + struct.pack(">H", 0x1D0C))
