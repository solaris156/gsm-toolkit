"""Sumy kontrolne MD5/SHA-1/SHA-256 strumieniowo, z postępem; weryfikacja plików .md5/.sha256."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Callable


def file_hash(path: str | Path, algo: str = "sha256", progress: Callable[[int, int], None] | None = None,
              start: int = 0, length: int | None = None) -> str:
    h = hashlib.new(algo)
    p = Path(path)
    total = (p.stat().st_size - start) if length is None else length
    done = 0
    with open(p, "rb") as f:
        f.seek(start)
        while done < total:
            chunk = f.read(min(4 << 20, total - done))
            if not chunk:
                break
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    return h.hexdigest()


def multi_hash(path: str | Path, progress=None) -> dict[str, str]:
    hs = {a: hashlib.new(a) for a in ("md5", "sha1", "sha256")}
    p = Path(path)
    total, done = p.stat().st_size, 0
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(4 << 20), b""):
            for h in hs.values():
                h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    return {a: h.hexdigest() for a, h in hs.items()}


def parse_checksum_file(text: str) -> dict[str, str]:
    """Format GNU (`hash  nazwa`) lub BSD (`MD5 (nazwa) = hash`)."""
    out = {}
    for line in text.splitlines():
        m = re.match(r"^([0-9a-fA-F]{32,128})\s+\*?(.+)$", line.strip())
        if m:
            out[m.group(2).strip()] = m.group(1).lower()
            continue
        m = re.match(r"^\w+\s*\((.+)\)\s*=\s*([0-9a-fA-F]{32,128})$", line.strip())
        if m:
            out[m.group(1)] = m.group(2).lower()
    return out


def verify(path: str | Path, expected: str, progress=None) -> dict:
    expected = expected.strip().lower()
    algo = {32: "md5", 40: "sha1", 64: "sha256", 128: "sha512"}.get(len(expected))
    if not algo:
        raise ValueError("Nieznany format sumy kontrolnej")
    actual = file_hash(path, algo, progress)
    return {"plik": str(path), "algorytm": algo, "oczekiwana": expected, "obliczona": actual, "zgodna": actual == expected}


def verify_with_sidecar(path: str | Path) -> dict | None:
    p = Path(path)
    for ext in (".md5", ".sha256", ".sha1", ".md5sum", ".sha256sum"):
        side = Path(str(p) + ext)
        if side.exists():
            sums = parse_checksum_file(side.read_text(errors="replace"))
            exp = sums.get(p.name) or (next(iter(sums.values())) if sums else "")
            if exp:
                return verify(p, exp)
    return None
