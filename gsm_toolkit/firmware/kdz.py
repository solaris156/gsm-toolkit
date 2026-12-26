"""LG KDZ/DZ — rozpoznawanie, lista i ekstrakcja rekordów KDZ, odczyt nagłówka i chunków DZ.

Układ wg publicznego projektu kdztools (steadfasterX). Pełna ekstrakcja DZ (składanie
partycji z chunków) — przez kdztools (undz), tu: lista chunków i dekompresja pojedynczych.
"""
from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

KDZ_V1 = (1304, 0x50447932)
KDZ_V2 = (1320, 0x80253134)
KDZ_V3 = (1320, 0x25683440)
DZ_MAGIC = 0x74189632
DZ_CHUNK_MAGIC = 0x78951230


@dataclass
class KdzRecord:
    name: str
    size: int
    offset: int


def detect(path: str | Path) -> str:
    with open(path, "rb") as f:
        h = f.read(8)
    if len(h) < 8:
        return ""
    size, magic = struct.unpack("<II", h)
    for label, (s, m) in (("KDZ v1", KDZ_V1), ("KDZ v2", KDZ_V2), ("KDZ v3", KDZ_V3)):
        if size == s and magic == m:
            return label
    if size == DZ_MAGIC:
        return "DZ"
    return ""


def read_records(path: str | Path) -> list[KdzRecord]:
    kind = detect(path)
    if not kind.startswith("KDZ"):
        raise ValueError("To nie jest plik KDZ")
    recs = []
    with open(path, "rb") as f:
        f.seek(8)
        if kind == "KDZ v1":
            fmt = "<256sII"
        else:
            fmt = "<256sQQ"
        rsz = struct.calcsize(fmt)
        while True:
            raw = f.read(rsz)
            if len(raw) < rsz or raw[0] == 0:
                break
            name, size, off = struct.unpack(fmt, raw)
            n = name.split(b"\x00")[0].decode("ascii", "replace")
            if not n:
                break
            recs.append(KdzRecord(n, size, off))
    return recs


def build_kdz(files: dict[str, bytes]) -> bytes:
    """Syntetyczny KDZ v2 (do testów)."""
    hdr_size, magic = KDZ_V2
    table = b""
    blob = b""
    for name, data in files.items():
        table += struct.pack("<256sQQ", name.encode(), len(data), hdr_size + len(blob))
        blob += data
    head = struct.pack("<II", hdr_size, magic) + table
    return head.ljust(hdr_size, b"\x00") + blob


def extract_records(path: str | Path, outdir: str | Path) -> list[Path]:
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    out = []
    with open(path, "rb") as f:
        for r in read_records(path):
            p = outdir / Path(r.name).name
            f.seek(r.offset)
            with open(p, "wb") as o:
                left = r.size
                while left:
                    chunk = f.read(min(left, 4 << 20))
                    if not chunk:
                        break
                    o.write(chunk)
                    left -= len(chunk)
            out.append(p)
    return out


def dz_info(path: str | Path) -> dict:
    """Nagłówek DZ (512 B) + lista chunków (nazwa partycji, plik chunka, rozmiary)."""
    with open(path, "rb") as f:
        hdr = f.read(512)
        magic, major, minor = struct.unpack_from("<III", hdr, 0)
        if magic != DZ_MAGIC:
            raise ValueError("To nie jest plik DZ")
        model = hdr[0x14:0x34].split(b"\x00")[0].decode("ascii", "replace")
        sw = hdr[0x34:0x114].split(b"\x00")[0].decode("ascii", "replace")
        chunks = []
        while True:
            ch = f.read(512)
            if len(ch) < 512:
                break
            cm = struct.unpack_from("<I", ch, 0)[0]
            if cm != DZ_CHUNK_MAGIC:
                break
            part = ch[4:36].split(b"\x00")[0].decode("ascii", "replace")
            cname = ch[36:100].split(b"\x00")[0].decode("ascii", "replace")
            target, comp = struct.unpack_from("<II", ch, 100)
            chunks.append({"partycja": part, "chunk": cname, "rozmiar_docelowy": target, "skompresowany": comp,
                           "offset": f.tell()})
            f.seek(comp, 1)
    return {"wersja": f"{major}.{minor}", "model": model, "oprogramowanie": sw, "chunki": chunks}


def dz_extract_chunk(path: str | Path, chunk: dict, out: str | Path) -> Path:
    with open(path, "rb") as f:
        f.seek(chunk["offset"])
        data = zlib.decompress(f.read(chunk["skompresowany"]))
    Path(out).write_bytes(data)
    return Path(out)
