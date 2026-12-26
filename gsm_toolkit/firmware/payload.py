"""Parser i ekstraktor payload.bin (Android A/B OTA, format CrAU).

Obsługiwane operacje (pełne OTA): REPLACE, REPLACE_BZ, REPLACE_XZ, ZSTD (wymaga `zstandard`),
ZERO, DISCARD. Operacje delta (SOURCE_COPY/SOURCE_BSDIFF/PUFFDIFF/BROTLI_BSDIFF) wymagają
obrazów źródłowych — zgłaszane jako nieobsługiwane dla ekstrakcji pełnej.
"""
from __future__ import annotations

import bz2
import hashlib
import lzma
import struct
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO, Callable

from gsm_toolkit.firmware import pb

MAGIC = b"CrAU"
OP_NAMES = {0: "REPLACE", 1: "REPLACE_BZ", 2: "MOVE", 3: "BSDIFF", 4: "SOURCE_COPY", 5: "SOURCE_BSDIFF",
            6: "ZERO", 7: "DISCARD", 8: "REPLACE_XZ", 9: "PUFFDIFF", 10: "BROTLI_BSDIFF", 11: "ZUCCHINI",
            12: "LZ4DIFF_BSDIFF", 13: "LZ4DIFF_PUFFDIFF", 14: "ZSTD"}
FULL_OPS = {0, 1, 6, 7, 8, 14}


@dataclass
class Extent:
    start_block: int
    num_blocks: int


@dataclass
class Operation:
    type: int
    data_offset: int
    data_length: int
    dst_extents: list[Extent]
    data_sha256: bytes = b""


@dataclass
class PartitionUpdate:
    name: str
    size: int
    hash: bytes
    operations: list[Operation] = field(default_factory=list)

    @property
    def is_full(self) -> bool:
        return all(op.type in FULL_OPS for op in self.operations)


def _extents(raw_list: list[bytes]) -> list[Extent]:
    out = []
    for raw in raw_list:
        m = pb.decode(raw)
        out.append(Extent(pb.first(m, 1, 0), pb.first(m, 2, 0)))
    return out


class Payload:
    def __init__(self, path: str | Path, offset: int = 0):
        """offset>0 pozwala czytać payload.bin bezpośrednio z ZIP (pozycja w archiwum, bez kompresji)."""
        self.path = Path(path)
        self.base = offset
        self.partitions: list[PartitionUpdate] = []
        self.block_size = 4096
        self.minor_version = 0
        self.max_timestamp = 0
        self._parse()

    @classmethod
    def from_zip(cls, zip_path: str | Path) -> "Payload":
        with zipfile.ZipFile(zip_path) as z:
            info = z.getinfo("payload.bin")
            if info.compress_type != zipfile.ZIP_STORED:
                raise ValueError("payload.bin w ZIP jest skompresowany — rozpakuj go najpierw")
            with open(zip_path, "rb") as f:
                f.seek(info.header_offset)
                hdr = f.read(30)
                n, e = struct.unpack_from("<HH", hdr, 26)
                return cls(zip_path, info.header_offset + 30 + n + e)

    def _parse(self) -> None:
        with open(self.path, "rb") as f:
            f.seek(self.base)
            hdr = f.read(24)
            if hdr[:4] != MAGIC:
                raise ValueError("To nie jest payload.bin (brak magic CrAU)")
            self.version, manifest_len = struct.unpack(">QQ", hdr[4:20])
            sig_len = struct.unpack(">I", hdr[20:24])[0] if self.version >= 2 else 0
            hdr_len = 24 if self.version >= 2 else 20
            f.seek(self.base + hdr_len)
            manifest = f.read(manifest_len)
            self.data_offset = self.base + hdr_len + manifest_len + sig_len
        m = pb.decode(manifest)
        self.block_size = pb.first(m, 3, 4096)
        self.minor_version = pb.first(m, 12, 0)
        self.max_timestamp = pb.first(m, 14, 0)
        for raw in m.get(13, []):
            pm = pb.decode(raw)
            info = pb.decode(pb.first(pm, 7, b""))
            part = PartitionUpdate(pb.first(pm, 1, b"").decode(), pb.first(info, 1, 0), pb.first(info, 2, b""))
            for oraw in pm.get(8, []):
                om = pb.decode(oraw)
                part.operations.append(Operation(pb.first(om, 1, 0), pb.first(om, 2, 0), pb.first(om, 3, 0),
                                                 _extents(om.get(6, [])), pb.first(om, 8, b"")))
            self.partitions.append(part)

    @property
    def is_delta(self) -> bool:
        return self.minor_version != 0 or any(not p.is_full for p in self.partitions)

    def summary(self) -> list[dict]:
        return [{"partycja": p.name, "rozmiar": p.size, "operacje": len(p.operations), "pełna": p.is_full,
                 "sha256": p.hash.hex()} for p in self.partitions]

    def extract(self, outdir: str | Path, names: list[str] | None = None, verify: bool = True,
                progress: Callable[[int, int], None] | None = None, log: Callable[[str], None] | None = None) -> list[Path]:
        outdir = Path(outdir)
        outdir.mkdir(parents=True, exist_ok=True)
        parts = [p for p in self.partitions if not names or p.name in names]
        total = sum(len(p.operations) for p in parts) or 1
        done = 0
        result = []
        with open(self.path, "rb") as src:
            for p in parts:
                if not p.is_full:
                    raise ValueError(f"Partycja {p.name} zawiera operacje delta — wymagane obrazy źródłowe")
                out = outdir / f"{p.name}.img"
                with open(out, "wb") as dst:
                    dst.truncate(p.size)
                    for op in p.operations:
                        self._apply(src, dst, op)
                        done += 1
                        if progress:
                            progress(done, total)
                if verify and p.hash:
                    h = _sha256_file(out)
                    if h != p.hash:
                        raise ValueError(f"Błędna suma SHA-256 partycji {p.name}")
                if log:
                    log(f"Wyodrębniono {p.name} ({p.size} B)")
                result.append(out)
        return result

    def _apply(self, src: BinaryIO, dst: BinaryIO, op: Operation) -> None:
        bs = self.block_size
        if op.type in (6, 7):  # ZERO/DISCARD
            for e in op.dst_extents:
                dst.seek(e.start_block * bs)
                dst.write(b"\x00" * (e.num_blocks * bs))
            return
        src.seek(self.data_offset + op.data_offset)
        data = src.read(op.data_length)
        if op.data_sha256 and hashlib.sha256(data).digest() != op.data_sha256:
            raise ValueError("Błędna suma danych operacji (uszkodzony payload)")
        if op.type == 1:
            data = bz2.decompress(data)
        elif op.type == 8:
            data = lzma.decompress(data)
        elif op.type == 14:
            try:
                import zstandard  # type: ignore
            except ImportError as e:
                raise RuntimeError("Operacja ZSTD wymaga: pip install zstandard") from e
            data = zstandard.ZstdDecompressor().decompressobj().decompress(data)
        elif op.type != 0:
            raise ValueError(f"Nieobsługiwana operacja {OP_NAMES.get(op.type, op.type)}")
        pos = 0
        for e in op.dst_extents:
            ln = e.num_blocks * bs
            dst.seek(e.start_block * bs)
            dst.write(data[pos:pos + ln])
            pos += ln


def _sha256_file(p: Path) -> bytes:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.digest()


def build_payload(partitions: dict[str, bytes], block_size: int = 4096, compress: str = "xz") -> bytes:
    """Buduje syntetyczny payload.bin (pełne OTA) — do testów i narzędzi deweloperskich."""
    blobs = b""
    parts_pb = b""
    for name, img in partitions.items():
        nblocks = (len(img) + block_size - 1) // block_size
        padded = img.ljust(nblocks * block_size, b"\x00")
        if compress == "xz":
            data, optype = lzma.compress(padded), 8
        elif compress == "bz2":
            data, optype = bz2.compress(padded), 1
        else:
            data, optype = padded, 0
        ext = pb.field_varint(1, 0) + pb.field_varint(2, nblocks)
        op = (pb.field_varint(1, optype) + pb.field_varint(2, len(blobs)) + pb.field_varint(3, len(data))
              + pb.field_bytes(6, ext) + pb.field_bytes(8, hashlib.sha256(data).digest()))
        info = pb.field_varint(1, len(padded)) + pb.field_bytes(2, hashlib.sha256(padded).digest())
        parts_pb += pb.field_bytes(13, pb.field_bytes(1, name.encode()) + pb.field_bytes(7, info) + pb.field_bytes(8, op))
        blobs += data
    manifest = pb.field_varint(3, block_size) + parts_pb + pb.field_varint(12, 0)
    return MAGIC + struct.pack(">QQI", 2, len(manifest), 0) + manifest + blobs
