"""Android sparse image: rozpoznawanie, informacje, konwersja sparse→raw i raw→sparse."""
from __future__ import annotations

import struct
import zlib
from pathlib import Path
from typing import Callable

MAGIC = 0xED26FF3A
CHUNK_RAW, CHUNK_FILL, CHUNK_DONT_CARE, CHUNK_CRC32 = 0xCAC1, 0xCAC2, 0xCAC3, 0xCAC4
HDR = struct.Struct("<IHHHHIIII")     # 28 bajtów
CHUNK = struct.Struct("<HHII")        # 12 bajtów


def is_sparse(path: str | Path) -> bool:
    with open(path, "rb") as f:
        b = f.read(4)
    return len(b) == 4 and struct.unpack("<I", b)[0] == MAGIC


def info(path: str | Path) -> dict:
    with open(path, "rb") as f:
        h = HDR.unpack(f.read(HDR.size))
        magic, major, minor, hsz, csz, blk, total_blks, total_chunks, crc = h
        if magic != MAGIC:
            raise ValueError("To nie jest obraz sparse")
        f.seek(hsz)
        counts = {"RAW": 0, "FILL": 0, "DONT_CARE": 0, "CRC32": 0}
        names = {CHUNK_RAW: "RAW", CHUNK_FILL: "FILL", CHUNK_DONT_CARE: "DONT_CARE", CHUNK_CRC32: "CRC32"}
        for _ in range(total_chunks):
            ctype, _, cblk, ctotal = CHUNK.unpack(f.read(CHUNK.size))
            counts[names.get(ctype, "?")] = counts.get(names.get(ctype, "?"), 0) + 1
            f.seek(ctotal - csz, 1)
    return {"wersja": f"{major}.{minor}", "rozmiar_bloku": blk, "bloki": total_blks, "chunki": total_chunks,
            "rozmiar_raw": blk * total_blks, "typy_chunków": counts}


def unsparse(src: str | Path, dst: str | Path, progress: Callable[[int, int], None] | None = None) -> Path:
    with open(src, "rb") as f, open(dst, "wb") as out:
        magic, major, minor, hsz, csz, blk, total_blks, total_chunks, _ = HDR.unpack(f.read(HDR.size))
        if magic != MAGIC:
            raise ValueError("To nie jest obraz sparse")
        f.seek(hsz)
        crc = 0
        for i in range(total_chunks):
            ctype, _, cblk, ctotal = CHUNK.unpack(f.read(CHUNK.size))
            if csz > CHUNK.size:
                f.seek(csz - CHUNK.size, 1)
            data_len = ctotal - csz
            if ctype == CHUNK_RAW:
                remaining = data_len
                while remaining:
                    chunk = f.read(min(remaining, 1 << 20))
                    if not chunk:
                        raise ValueError("Ucięty obraz sparse")
                    out.write(chunk)
                    crc = zlib.crc32(chunk, crc)
                    remaining -= len(chunk)
            elif ctype == CHUNK_FILL:
                fill = f.read(4) * (blk // 4)
                for _ in range(cblk):
                    out.write(fill)
                    crc = zlib.crc32(fill, crc)
            elif ctype == CHUNK_DONT_CARE:
                out.seek(cblk * blk, 1)
                crc = zlib.crc32(b"\x00" * (cblk * blk), crc) if cblk * blk < (64 << 20) else crc
            elif ctype == CHUNK_CRC32:
                f.read(4)
            else:
                raise ValueError(f"Nieznany typ chunka 0x{ctype:04x}")
            if progress:
                progress(i + 1, total_chunks)
        out.truncate(blk * total_blks)
    return Path(dst)


def sparsify(src: str | Path, dst: str | Path, block_size: int = 4096) -> Path:
    """raw→sparse: bloki zerowe jako DONT_CARE, powtarzalne 4-bajtowe wzorce jako FILL, reszta RAW."""
    data_chunks: list[tuple[int, int, bytes]] = []  # (type, blocks, payload)
    with open(src, "rb") as f:
        raw_size = f.seek(0, 2)
        f.seek(0)
        total_blocks = (raw_size + block_size - 1) // block_size
        for _ in range(total_blocks):
            b = f.read(block_size).ljust(block_size, b"\x00")
            if b == b"\x00" * block_size:
                kind, payload = CHUNK_DONT_CARE, b""
            elif b == b[:4] * (block_size // 4):
                kind, payload = CHUNK_FILL, b[:4]
            else:
                kind, payload = CHUNK_RAW, b
            if data_chunks and data_chunks[-1][0] == kind and (kind != CHUNK_FILL or data_chunks[-1][2] == payload):
                t, n, p = data_chunks[-1]
                data_chunks[-1] = (t, n + 1, p + payload if kind == CHUNK_RAW else p)
            else:
                data_chunks.append((kind, 1, payload))
    with open(dst, "wb") as out:
        out.write(HDR.pack(MAGIC, 1, 0, HDR.size, CHUNK.size, block_size, total_blocks, len(data_chunks), 0))
        for kind, n, payload in data_chunks:
            out.write(CHUNK.pack(kind, 0, n, CHUNK.size + len(payload)))
            out.write(payload)
    return Path(dst)
