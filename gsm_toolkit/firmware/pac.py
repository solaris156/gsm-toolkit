"""Unisoc/Spreadtrum PAC (BP_R1.0.0 / BP_R2.0.1) — parser i ekstrakcja.

Układ wg publicznych opisów formatu (spreadtrum_flash, sprd pac tools):
nagłówek z polami UTF-16LE, potem tabela FILE_T (2580 bajtów na wpis) pod dwFileOffset.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

HEADER_FMT = "<48sII512s512sIIIIIII200sIII"
HEADER_SIZE = struct.calcsize(HEADER_FMT)  # część bez pól zarezerwowanych/CRC
FILE_FMT = "<I512s512s512sIIIIII5I"
FILE_T_SIZE = 2580


def _w(b: bytes) -> str:
    return b.decode("utf-16-le", "replace").split("\x00")[0]


@dataclass
class PacEntry:
    file_id: str
    file_name: str
    version: str
    size: int
    flag: int
    check_flag: int
    data_offset: int
    omit_flag: int
    addresses: list[int] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"ID": self.file_id, "plik": self.file_name, "rozmiar": self.size, "offset": self.data_offset,
                "adresy": [hex(a) for a in self.addresses if a], "pomijalny": bool(self.omit_flag)}


class PacFile:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        with open(self.path, "rb") as f:
            hdr = f.read(HEADER_SIZE)
            if len(hdr) < HEADER_SIZE:
                raise ValueError("Plik za krótki na nagłówek PAC")
            (ver, hi, lo, prod, pver, count, foff, mode, flash, nand, nvb, page, alias, _, _, _) = struct.unpack(HEADER_FMT, hdr)
            self.version = _w(ver)
            if not self.version.startswith("BP_R"):
                raise ValueError(f"Nieznana wersja PAC: {self.version!r}")
            self.size = (hi << 32) | lo
            self.product = _w(prod)
            self.product_version = _w(pver)
            self.alias = _w(alias)
            self.nv_backup = bool(nvb)
            self.flash_type = flash
            self.entries: list[PacEntry] = []
            f.seek(foff)
            for _ in range(count):
                raw = f.read(FILE_T_SIZE)
                if len(raw) < FILE_T_SIZE:
                    raise ValueError("Ucięta tabela plików PAC")
                v = struct.unpack_from(FILE_FMT, raw)
                self.entries.append(PacEntry(_w(v[1]), _w(v[2]), _w(v[3]), v[4], v[5], v[6], v[7], v[8], list(v[10:15])))

    def info(self) -> dict:
        return {"wersja": self.version, "produkt": self.product, "wersja_produktu": self.product_version,
                "alias": self.alias, "rozmiar": self.size, "kopia_NV": self.nv_backup,
                "pliki": [e.to_dict() for e in self.entries]}

    def find(self, file_id: str) -> PacEntry | None:
        for e in self.entries:
            if e.file_id.upper() == file_id.upper():
                return e
        return None

    def extract(self, entry: PacEntry, outdir: str | Path) -> Path:
        outdir = Path(outdir)
        outdir.mkdir(parents=True, exist_ok=True)
        name = Path(entry.file_name or entry.file_id).name
        out = outdir / name
        with open(self.path, "rb") as f, open(out, "wb") as o:
            f.seek(entry.data_offset)
            left = entry.size
            while left:
                chunk = f.read(min(left, 4 << 20))
                if not chunk:
                    raise ValueError(f"Ucięte dane {entry.file_id}")
                o.write(chunk)
                left -= len(chunk)
        return out

    def extract_all(self, outdir: str | Path, log=None) -> list[Path]:
        out = []
        for e in self.entries:
            if e.size and e.file_name:
                out.append(self.extract(e, outdir))
                if log:
                    log(f"Rozpakowano {e.file_id} → {out[-1].name}")
        return out


def build_pac(files: list[tuple[str, str, bytes, int]], product: str = "TEST") -> bytes:
    """Buduje syntetyczny PAC: files = [(file_id, file_name, data, addr)] — do testów."""
    enc = lambda s, n: s.encode("utf-16-le").ljust(n, b"\x00")[:n]  # noqa: E731
    table_off = 2124
    data_off = table_off + FILE_T_SIZE * len(files)
    table, blob = b"", b""
    for fid, fname, data, addr in files:
        entry = struct.pack(FILE_FMT, FILE_T_SIZE, enc(fid, 512), enc(fname, 512), enc("", 512), len(data), 1, 1,
                            data_off + len(blob), 0, 1, addr, 0, 0, 0, 0)
        table += entry.ljust(FILE_T_SIZE, b"\x00")
        blob += data
    total = data_off + len(blob)
    hdr = struct.pack(HEADER_FMT, enc("BP_R1.0.0", 48), 0, total, enc(product, 512), enc("1.0", 512), len(files),
                      table_off, 0, 1, 0, 0, 0, enc(product, 200), 0, 0, 0)
    return hdr.ljust(table_off, b"\x00") + table + blob
