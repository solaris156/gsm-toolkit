"""Symulator Samsung Download Mode (Odin/LOKE): sesja, typ urządzenia, dump PIT, koniec sesji."""
import struct

from gsm_toolkit.platforms.samsung import build_pit
from gsm_toolkit.protocols.native.transport import LoopbackDevice

PIT = build_pit([
    {"identifier": 1, "partition_name": "BOOT", "flash_filename": "boot.img", "block_size_or_offset": 0x2000,
     "block_count": 0x4000},
    {"identifier": 2, "partition_name": "RECOVERY", "flash_filename": "recovery.img",
     "block_size_or_offset": 0x6000, "block_count": 0x4000},
    {"identifier": 3, "partition_name": "SUPER", "flash_filename": "super.img", "block_size_or_offset": 0xA000,
     "block_count": 0x80000},
] * 12)


class OdinSim(LoopbackDevice):
    def __init__(self, pit=PIT, session_result=1, dvif=True):
        super().__init__()
        self.pit, self.session_result, self.dvif = pit, session_result, dvif
        self.state = "init"
        self.requests = []
        self.reboots = 0

    def on_host_write(self, data):
        if self.state == "init":
            if data == b"DVIF":
                if self.dvif:
                    self.respond(b"@#capa=1;product=SM-A525F;model=SM-A525F;fwver=A525FXXU4CWA1;sales=XEO;#@")
                return
            if data == b"ODIN":
                self.respond(b"LOKE")
                self.state = "ready"
            return
        assert len(data) == 1024, "pakiety sterujące mają 1024 B"
        kind, req, arg = struct.unpack_from("<III", data)
        self.requests.append((kind, req))
        if kind == 0x64 and req == 0:
            self.state = "session"
            return self.respond(struct.pack("<II", 0x64, self.session_result))
        if self.state != "session":
            return self.respond(struct.pack("<II", 0xFF, 0))
        if kind == 0x64 and req == 1:
            return self.respond(struct.pack("<II", 0x64, 0))
        if kind == 0x65 and req == 1:
            return self.respond(struct.pack("<II", 0x65, len(self.pit)))
        if kind == 0x65 and req == 2:
            return self.respond(self.pit[arg * 500:(arg + 1) * 500])
        if kind == 0x65 and req == 3:
            return self.respond(struct.pack("<II", 0x65, 0))
        if kind == 0x67:
            if req == 1:
                self.reboots += 1
            return self.respond(struct.pack("<II", 0x67, 0))
        self.respond(struct.pack("<II", 0xFF, 0))
