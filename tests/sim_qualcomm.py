"""Symulator urządzenia Qualcomm EDL (Sahara + Firehose) zgodny z protokołem."""
import re
import struct
import xml.etree.ElementTree as ET

from gsm_toolkit.protocols.native.transport import LoopbackDevice
from gsm_toolkit.storage.gpt import build_gpt

HWID = 0x0013F0E1_0051_0000      # MSM 0x0013f0e1 (SM8150 w bazie lub nie — test sprawdza format)
SERIAL = 0x1234ABCD
PK = bytes(range(32)) * 2


class QualcommSim(LoopbackDevice):
    def __init__(self, loader: bytes, sector_size=4096, lun_sectors=2048, nak_payload=False):
        super().__init__()
        self.loader, self.ss = loader, sector_size
        self.state = "hello"
        self.received = bytearray()
        self.pending = b""
        self.disk = {0: bytearray(lun_sectors * sector_size)}
        gpt = build_gpt([("boot_a", 16, 31), ("frp", 32, 35), ("modem", 36, 99)], sector_size, lun_sectors)
        self.disk[0][:len(gpt)] = gpt
        self.disk[0][16 * sector_size:16 * sector_size + 4] = b"BOOT"
        self.raw_write = None
        self.nak_payload = nak_payload
        self.commands = []
        self._hello()

    def _hello(self):
        self.respond(struct.pack("<6I", 1, 0x30, 2, 1, 0x400, 0) + b"\0" * 24)

    def _pkt(self, cmd, payload=b""):
        self.respond(struct.pack("<II", cmd, 8 + len(payload)) + payload)

    def _request_next(self):
        off = len(self.received)
        if off >= len(self.loader):
            self._pkt(4, struct.pack("<II", 13, 0))
            self.state = "done"
            return
        n = min(0x1000, len(self.loader) - off)
        self._pkt(0x12, struct.pack("<3Q", 13, off, n))
        self.expect = n

    def on_host_write(self, data):
        if self.state == "firehose":
            return self._firehose(data)
        if self.state == "upload":
            self.received += data
            assert bytes(self.received) == self.loader[:len(self.received)]
            return self._request_next()
        cmd, ln = struct.unpack_from("<II", data)
        if cmd == 2:
            mode = struct.unpack_from("<I", data, 20)[0]
            if mode == 3:
                self.state = "command"
                self._pkt(0xB)
            else:
                self.state = "upload"
                self._request_next()
        elif cmd == 0xD:
            cc = struct.unpack_from("<I", data, 8)[0]
            self.pending = {1: struct.pack("<I", SERIAL), 2: struct.pack("<Q", HWID), 3: PK,
                            7: struct.pack("<I", 7)}[cc]
            self._pkt(0xE, struct.pack("<II", cc, len(self.pending)))
        elif cmd == 0xF:
            self.respond(self.pending)
        elif cmd == 0xC:
            self.state = "hello"
            self._hello()
        elif cmd == 5:
            self._pkt(6, struct.pack("<I", 1))
            self.state = "firehose"
        elif cmd == 7:
            self._pkt(8)

    # --- Firehose ---
    def _xml(self, inner):
        self.respond(f'<?xml version="1.0" encoding="UTF-8" ?><data>{inner}</data>'.encode())

    def _ack(self, extra="", value="ACK"):
        self._xml(f'<response value="{value}" {extra}/>')

    def _firehose(self, data):
        if self.raw_write is not None:
            lun, start, remaining = self.raw_write
            off = start * self.ss + (self._raw_total - remaining)
            self.disk[lun][off:off + len(data)] = data
            remaining -= len(data)
            self.raw_write = (lun, start, remaining)
            if remaining <= 0:
                self.raw_write = None
                self._ack('rawmode="false"')
            return
        root = ET.fromstring(data.decode().split("?>", 1)[1])
        el = root[0]
        a = el.attrib
        self.commands.append(el.tag)
        if el.tag == "configure":
            if self.nak_payload and int(a["MaxPayloadSizeToTargetInBytes"]) > 65536:
                self._xml('<log value="ERROR: payload too big"/>')
                return self._ack('MaxPayloadSizeToTargetInBytesSupported="65536"', "NAK")
            self._xml('<log value="INFO: Binary build date"/>')
            self._ack(f'MemoryName="UFS" MaxPayloadSizeToTargetInBytes="{a["MaxPayloadSizeToTargetInBytes"]}"')
        elif el.tag == "getstorageinfo":
            self._xml('<log value="INFO: {&quot;storage_info&quot;: {&quot;total_blocks&quot;: 2048, '
                      '&quot;block_size&quot;: 4096, &quot;mem_type&quot;: &quot;UFS&quot;, '
                      '&quot;prod_name&quot;: &quot;KLUDG4UHDB-B2D1&quot;, &quot;num_physical&quot;: 1}}"/>')
            self._ack()
        elif el.tag == "read":
            lun = int(a["physical_partition_number"])
            if lun not in self.disk:
                self._xml('<log value="ERROR: invalid LUN"/>')
                return self._ack(value="NAK")
            s, n = int(a["start_sector"]), int(a["num_partition_sectors"])
            self._ack('rawmode="true"')
            self.respond(bytes(self.disk[lun][s * self.ss:(s + n) * self.ss]))
            self._ack('rawmode="false"')
        elif el.tag == "program":
            lun, s, n = int(a["physical_partition_number"]), int(a["start_sector"]), int(a["num_partition_sectors"])
            self._raw_total = n * self.ss
            self.raw_write = (lun, s, n * self.ss)
            self._ack('rawmode="true"')
        elif el.tag == "erase":
            lun, s, n = int(a["physical_partition_number"]), int(a["start_sector"]), int(a["num_partition_sectors"])
            self.disk[lun][s * self.ss:(s + n) * self.ss] = b"\0" * (n * self.ss)
            self._ack()
        elif el.tag == "peek":
            size = int(a["SizeInBytes"])
            vals = " ".join(f"0x{(int(a['address64'], 16) + i) & 0xFF:02X}" for i in range(size))
            self._xml(f'<log value="Using address {a["address64"]}"/><log value="{vals}"/>')
            self._ack()
        elif el.tag in ("nop", "power"):
            self._ack()
        else:
            self._ack(value="NAK")
