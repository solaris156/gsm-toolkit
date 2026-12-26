"""LZ4: dekompresja ramek (moduł `lz4` lub binarka `lz4`), także format legacy Samsung."""
from __future__ import annotations

import struct
from pathlib import Path

from gsm_toolkit.core.tools import TOOLS, run

FRAME_MAGIC = 0x184D2204
LEGACY_MAGIC = 0x184C2102


def detect(path: str | Path) -> str:
    with open(path, "rb") as f:
        b = f.read(4)
    if len(b) < 4:
        return ""
    m = struct.unpack("<I", b)[0]
    return "frame" if m == FRAME_MAGIC else "legacy" if m == LEGACY_MAGIC else ""


def _legacy_decompress(src: Path, dst: Path) -> None:
    import lz4.block  # type: ignore

    with open(src, "rb") as f, open(dst, "wb") as out:
        f.read(4)
        while True:
            hdr = f.read(4)
            if len(hdr) < 4:
                break
            size = struct.unpack("<I", hdr)[0]
            if size == LEGACY_MAGIC:
                continue
            out.write(lz4.block.decompress(f.read(size), uncompressed_size=8 << 20))


def decompress_file(src: str | Path, dst: str | Path) -> Path:
    src, dst = Path(src), Path(dst)
    kind = detect(src)
    if not kind:
        raise ValueError(f"{src.name}: to nie jest plik LZ4")
    try:
        if kind == "legacy":
            _legacy_decompress(src, dst)
        else:
            import lz4.frame  # type: ignore

            with lz4.frame.open(src, "rb") as f, open(dst, "wb") as out:
                for chunk in iter(lambda: f.read(4 << 20), b""):
                    out.write(chunk)
        return dst
    except ImportError:
        cmd = TOOLS["lz4"].require()
        run(cmd + ["-d", "-f", str(src), str(dst)], timeout=None)
        return dst


def compress_file(src: str | Path, dst: str | Path) -> Path:
    import lz4.frame  # type: ignore

    with open(src, "rb") as f, lz4.frame.open(dst, "wb") as out:
        for chunk in iter(lambda: f.read(4 << 20), b""):
            out.write(chunk)
    return Path(dst)
