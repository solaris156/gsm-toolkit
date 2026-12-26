"""Qualcomm Firehose (XML po USB): configure, getstorageinfo, read/program/erase, peek (tylko odczyt), GPT."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import quoteattr

from gsm_toolkit.core.safety import OpContext, check_partition_write
from gsm_toolkit.protocols.native.transport import Transport, TransportError


class FirehoseError(TransportError):
    pass


def xml_cmd(tag: str, **attrs) -> bytes:
    a = " ".join(f"{k}={quoteattr(str(v))}" for k, v in attrs.items())
    return f'<?xml version="1.0" ?><data><{tag} {a} /></data>'.encode()


class FirehoseClient:
    def __init__(self, transport: Transport, memory: str = "ufs", log=None):
        self.t = transport
        self.memory = memory or "ufs"
        self.log = log or (lambda s: None)
        self.sector_size = 4096 if self.memory == "ufs" else 512
        self.max_payload = 1048576
        self.logs: list[str] = []
        self._buf = b""
        self.parts: dict[str, dict] = {}

    # -- odbiór odpowiedzi XML --
    def _next_doc(self, timeout: float) -> ET.Element:
        while True:
            m = re.search(rb"</data>", self._buf)
            if m:
                start = self._buf.find(b"<?xml")
                start = 0 if start < 0 or start > m.start() else start
                doc, self._buf = self._buf[start:m.end()], self._buf[m.end():]
                try:
                    return ET.fromstring(doc.decode("utf-8", "replace").split("?>", 1)[-1])
                except ET.ParseError as e:
                    raise FirehoseError(f"Niepoprawny XML z urządzenia: {e}") from e
            chunk = self.t.read(65536, timeout)
            if not chunk:
                raise FirehoseError("Brak odpowiedzi Firehose (przekroczony czas)")
            self._buf += chunk

    def _response(self, timeout: float = 10.0) -> dict:
        while True:
            root = self._next_doc(timeout)
            for el in root:
                if el.tag == "log":
                    v = el.get("value", "")
                    self.logs.append(v)
                    self.log("FH: " + v)
                elif el.tag == "response":
                    return dict(el.attrib)

    def _ack(self, cmd: bytes, timeout: float = 10.0) -> dict:
        self.t.write(cmd)
        r = self._response(timeout)
        if r.get("value") != "ACK":
            hint = next((x for x in reversed(self.logs) if "ERROR" in x.upper()), "")
            raise FirehoseError(f"NAK: {hint or r}")
        return r

    def _read_raw(self, size: int, timeout: float = 30.0) -> bytes:
        data = self._buf[:size]
        self._buf = self._buf[size:]
        if len(data) < size:
            data += self.t.read_exact(size - len(data), timeout)
        return data

    # -- polecenia --
    def configure(self) -> dict:
        cmd = xml_cmd("configure", MemoryName=self.memory, Verbose="0", AlwaysValidate="0",
                      MaxDigestTableSizeInBytes="2048", MaxPayloadSizeToTargetInBytes=str(self.max_payload),
                      ZlpAwareHost="1", SkipStorageInit="0")
        self.t.write(cmd)
        r = self._response()
        if r.get("value") != "ACK" and r.get("MaxPayloadSizeToTargetInBytesSupported"):
            self.max_payload = int(r["MaxPayloadSizeToTargetInBytesSupported"])
            return self.configure()
        if r.get("value") != "ACK":
            raise FirehoseError(f"configure odrzucone: {r}")
        self.max_payload = int(r.get("MaxPayloadSizeToTargetInBytes", self.max_payload))
        if r.get("MemoryName"):
            self.memory = r["MemoryName"].lower()
            self.sector_size = 4096 if self.memory == "ufs" else 512
        return {"pamięć": self.memory, "max_payload": self.max_payload, **r}

    def nop(self) -> dict:
        return self._ack(xml_cmd("nop"))

    def storage_info(self, lun: int = 0) -> dict:
        n = len(self.logs)
        self._ack(xml_cmd("getstorageinfo", physical_partition_number=lun))
        out: dict = {"logi": self.logs[n:]}
        for line in self.logs[n:]:
            m = re.search(r"(\{.*\})", line)
            if m:
                try:
                    out.update(json.loads(m.group(1)))
                except ValueError:
                    pass
        si = out.get("storage_info", {})
        if si.get("block_size"):
            self.sector_size = int(si["block_size"])
        return out

    def read_sectors(self, lun: int, start: int, count: int, out=None, progress=None) -> bytes:
        ss = self.sector_size
        r = self._ack(xml_cmd("read", SECTOR_SIZE_IN_BYTES=ss, num_partition_sectors=count,
                              physical_partition_number=lun, start_sector=start))
        if r.get("rawmode", "true").lower() != "true":
            raise FirehoseError("Urządzenie nie przeszło w tryb raw")
        total, got, chunks = count * ss, 0, []
        while got < total:
            part = self._read_raw(min(self.max_payload, total - got))
            got += len(part)
            if out is not None:
                out.write(part)
            else:
                chunks.append(part)
            if progress:
                progress(got, total)
        if self._response().get("value") != "ACK":
            raise FirehoseError("Odczyt zakończony błędem")
        return b"".join(chunks)

    def program_sectors(self, lun: int, start: int, data: bytes, progress=None) -> None:
        ss = self.sector_size
        if len(data) % ss:
            data += b"\0" * (ss - len(data) % ss)
        count = len(data) // ss
        r = self._ack(xml_cmd("program", SECTOR_SIZE_IN_BYTES=ss, num_partition_sectors=count,
                              physical_partition_number=lun, start_sector=start, filename=""))
        if r.get("rawmode", "true").lower() != "true":
            raise FirehoseError("Urządzenie nie przeszło w tryb raw")
        for off in range(0, len(data), self.max_payload):
            self.t.write(data[off:off + self.max_payload])
            if progress:
                progress(min(off + self.max_payload, len(data)), len(data))
        if self._response(60).get("value") != "ACK":
            raise FirehoseError("Zapis zakończony błędem")

    def erase_sectors(self, lun: int, start: int, count: int) -> None:
        self._ack(xml_cmd("erase", SECTOR_SIZE_IN_BYTES=self.sector_size, num_partition_sectors=count,
                          physical_partition_number=lun, start_sector=start), timeout=120)

    def peek(self, address: int, size: int) -> bytes:
        """Odczyt pamięci (tylko odczyt; polecenie poke celowo nie jest zaimplementowane)."""
        if size <= 0 or size > 0x10000:
            raise ValueError("Rozmiar peek: 1..65536 B")
        n = len(self.logs)
        self._ack(xml_cmd("peek", address64=hex(address), SizeInBytes=size))
        out = bytearray()
        for line in self.logs[n:]:
            out += bytes(int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{2})\b", line))
        return bytes(out[:size])

    def reset(self) -> dict:
        return self._ack(xml_cmd("power", value="reset"))

    # -- GPT / partycje --
    def read_gpt(self, luns: list[int] | None = None) -> dict[str, dict]:
        from gsm_toolkit.storage.gpt import parse_gpt_bytes
        luns = luns if luns is not None else ([0, 1, 2, 3, 4, 5] if self.memory == "ufs" else [0])
        self.parts = {}
        tables = {}
        for lun in luns:
            nsec = 2 + (16384 + self.sector_size - 1) // self.sector_size
            try:
                data = self.read_sectors(lun, 0, nsec)
                table = parse_gpt_bytes(data, self.sector_size)
            except (FirehoseError, ValueError) as e:
                self.log(f"LUN {lun}: brak GPT ({e})")
                continue
            tables[lun] = table
            for p in table.partitions:
                self.parts.setdefault(p.name, {"lun": lun, "start": p.first_lba,
                                               "count": p.last_lba - p.first_lba + 1, "name": p.name})
        return {"luny": {str(k): len(v.partitions) for k, v in tables.items()}, "partycje": list(self.parts.values())}

    def _part(self, name: str) -> dict:
        if not self.parts:
            self.read_gpt()
        if name not in self.parts:
            raise FirehoseError(f"Nie ma partycji {name} w GPT")
        return self.parts[name]

    def read_partition(self, name: str, out: Path, ctx: OpContext | None = None) -> Path:
        p = self._part(name)
        with open(out, "wb") as f:
            self.read_sectors(p["lun"], p["start"], p["count"], out=f, progress=ctx.progress if ctx else None)
        return Path(out)

    def write_partition(self, name: str, image: Path, ctx: OpContext) -> str:
        check_partition_write(name)
        p = self._part(name)
        data = Path(image).read_bytes()
        if len(data) > p["count"] * self.sector_size:
            raise FirehoseError(f"Obraz ({len(data)} B) większy niż partycja {name}")
        if ctx.auto_backup and not ctx.dry_run:
            from gsm_toolkit.core.safety import backup_path, write_backup_meta
            bp = backup_path(ctx.device_serial, f"{name}_przed_zapisem")
            self.read_partition(name, bp, ctx)
            write_backup_meta(bp, ctx.device_serial, "edl-partition", {"partition": name})
            ctx.step(f"Automatyczna kopia {name}: {bp}")
        if not ctx.guard(f"Firehose: zapis partycji {name} ({len(data)} B)"):
            return "dry-run"
        self.program_sectors(p["lun"], p["start"], data, progress=ctx.progress)
        return f"Zapisano {name} ({len(data)} B)"

    def erase_partition(self, name: str, ctx: OpContext) -> str:
        check_partition_write(name)
        p = self._part(name)
        if not ctx.guard(f"Firehose: kasowanie partycji {name}"):
            return "dry-run"
        self.erase_sectors(p["lun"], p["start"], p["count"])
        return f"Wyczyszczono {name}"
