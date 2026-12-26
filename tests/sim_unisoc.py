"""Symulator Unisoc BootROM -> FDL1 -> FDL2 (protokół BSL, ramki HDLC)."""
import struct

from gsm_toolkit.protocols.native.transport import LoopbackDevice
from gsm_toolkit.protocols.native.unisoc_bsl import (HDLC_FLAG, crc16_bsl, decode_frame, encode_frame,
                                                    fdl_checksum)


class UnisocSim(LoopbackDevice):
    def __init__(self, bootrom="SPRD3", fdl1_ver="Spreadtrum Boot Block version 1.1", reject_addr=None):
        super().__init__()
        self.stage = "bootrom"
        self.vers = {"bootrom": bootrom, "fdl1": fdl1_ver}
        self.connected = False
        self.loads = []          # (addr, data)
        self.cur = None
        self.inbuf = bytearray()
        self.reject_addr = reject_addr
        self.frames = []

    def _mode(self):
        return "crc" if self.stage == "bootrom" else "checksum"

    def _reply(self, cmd, payload=b""):
        self.respond(encode_frame(cmd, payload, self._mode()))

    def on_host_write(self, data):
        if data == bytes([HDLC_FLAG]) and not self.inbuf:
            if self.stage in self.vers:
                self._reply(0x81, self.vers[self.stage].encode() + b"\0")
            return
        self.inbuf += data
        while True:
            if self.inbuf[:1] != bytes([HDLC_FLAG]):
                return
            stop = self.inbuf.find(HDLC_FLAG, 1)
            if stop < 0:
                return
            frame = bytes(self.inbuf[1:stop])
            del self.inbuf[:stop + 1]
            raw_body_ok = True
            cmd, payload = decode_frame(frame)
            # weryfikacja właściwego rodzaju sumy dla etapu
            from gsm_toolkit.protocols.native.unisoc_bsl import unescape
            raw = unescape(frame)
            want = crc16_bsl(raw[:-2]) if self._mode() == "crc" else fdl_checksum(raw[:-2])
            raw_body_ok = struct.unpack(">H", raw[-2:])[0] == want
            self.frames.append(cmd)
            self._handle(cmd, payload, raw_body_ok)

    def _handle(self, cmd, payload, ok):
        if not ok:
            return self._reply(0x8B)
        if cmd == 0x00:
            self.connected = True
            return self._reply(0x80)
        if not self.connected:
            return self._reply(0x86)
        if cmd == 0x01:
            addr, size = struct.unpack(">II", payload)
            if addr == self.reject_addr:
                return self._reply(0x89)
            self.cur = [addr, size, bytearray()]
        elif cmd == 0x02:
            self.cur[2] += payload
        elif cmd == 0x03:
            if len(self.cur[2]) != self.cur[1]:
                return self._reply(0x8A)
            self.loads.append((self.cur[0], bytes(self.cur[2])))
        elif cmd == 0x04:
            self._reply(0x80)
            self.connected = False
            self.stage = {"bootrom": "fdl1", "fdl1": "fdl2"}[self.stage]
            return
        elif cmd == 0x05:
            pass
        else:
            return self._reply(0x83)
        self._reply(0x80)
