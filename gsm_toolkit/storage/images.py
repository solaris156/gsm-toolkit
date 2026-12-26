"""Obrazy partycji/pamięci: porównywanie, integralność, zarządzanie RAW, analiza uszkodzeń, typ systemu plików."""
from __future__ import annotations

import struct
from pathlib import Path

from gsm_toolkit.firmware import checksums, sparse

BLOCK = 4096


def fs_type(path: str | Path, offset: int = 0) -> str:
    with open(path, "rb") as f:
        f.seek(offset)
        h = f.read(0x1100)
    if len(h) >= 4 and struct.unpack_from("<I", h, 0)[0] == 0xED26FF3A:
        return "sparse"
    if len(h) >= 0x43A and struct.unpack_from("<H", h, 0x438)[0] == 0xEF53:
        return "ext4"
    if h[0x400:0x404] == b"\xe2\xe1\xf5\xe0":
        return "erofs"
    if h[0x400:0x404] == b"\x10\x20\xf5\xf2":
        return "f2fs"
    if h[3:11] in (b"MSDOS5.0", b"mkfs.fat", b"MSWIN4.1") or h[0x52:0x57] == b"FAT32" or h[0x36:0x39] == b"FAT":
        return "vfat"
    if h[:4] == b"hsqs":
        return "squashfs"
    if h[:8] == b"ANDROID!":
        return "android-boot"
    if h[:4] == b"AVB0":
        return "vbmeta"
    if h[0x200:0x208] == b"EFI PART" or h[0x1000:0x1008] == b"EFI PART":
        return "gpt-disk"
    if h[0x1000:0x1004] == b"\x67\x44\x6c\x61":
        return "super (LP)"
    if h and h.count(0) == len(h):
        return "pusty (0x00)"
    if h and h.count(0xFF) == len(h):
        return "pusty (0xFF)"
    return "nieznany/raw"


def compare(a: str | Path, b: str | Path, block: int = BLOCK, max_diffs: int = 200, progress=None) -> dict:
    """Porównuje dwa obrazy blokami. Zwraca liczbę różnych bloków i zakresy różnic."""
    a, b = Path(a), Path(b)
    sa, sb = a.stat().st_size, b.stat().st_size
    total = max(sa, sb)
    diffs: list[tuple[int, int]] = []
    ndiff = 0
    with open(a, "rb") as fa, open(b, "rb") as fb:
        idx = 0
        while True:
            ca, cb = fa.read(block), fb.read(block)
            if not ca and not cb:
                break
            if ca != cb:
                ndiff += 1
                off = idx * block
                if diffs and diffs[-1][1] == off:
                    diffs[-1] = (diffs[-1][0], off + block)
                elif len(diffs) < max_diffs:
                    diffs.append((off, off + block))
            idx += 1
            if progress and idx % 256 == 0:
                progress(idx * block, total)
    blocks = (total + block - 1) // block
    return {"identyczne": ndiff == 0 and sa == sb, "rozmiar_a": sa, "rozmiar_b": sb, "bloki": blocks,
            "różne_bloki": ndiff, "procent_różnic": round(100 * ndiff / blocks, 3) if blocks else 0.0,
            "zakresy": [{"od": f"0x{s:x}", "do": f"0x{e:x}", "bajtów": e - s} for s, e in diffs]}


def verify_integrity(path: str | Path, expected: str = "") -> dict:
    """Integralność: suma (z pliku .md5/.sha256/.json obok lub podanej), typ FS, struktura sparse."""
    p = Path(path)
    res = {"plik": p.name, "rozmiar": p.stat().st_size, "fs": fs_type(p)}
    res.update(checksums.multi_hash(p))
    if expected:
        res["zgodność"] = checksums.verify(p, expected)
    else:
        side = checksums.verify_with_sidecar(p)
        if side is not None:
            res["zgodność_sidecar"] = side
        meta = Path(str(p) + ".json")
        if meta.exists():
            import json
            m = json.loads(meta.read_text(encoding="utf-8"))
            res["zgodność_metadanych"] = m.get("sha256") == res.get("sha256")
    if res["fs"] == "sparse":
        try:
            res["sparse"] = sparse.info(p)
        except Exception as e:  # noqa: BLE001
            res["sparse_błąd"] = str(e)
    return res


def damage_analysis(path: str | Path, block: int = BLOCK, progress=None) -> dict:
    """Analiza uszkodzeń: odsetek bloków wyzerowanych / 0xFF (typowe dla uszkodzonej lub skasowanej pamięci)."""
    p = Path(path)
    size = p.stat().st_size
    zero = ff = data = 0
    runs: list[dict] = []
    cur, cur_start = None, 0
    z, f_ = bytes(block), b"\xff" * block
    with open(p, "rb") as f:
        idx = 0
        while chunk := f.read(block):
            kind = "00" if chunk == z[:len(chunk)] else "FF" if chunk == f_[:len(chunk)] else "dane"
            zero += kind == "00"
            ff += kind == "FF"
            data += kind == "dane"
            if kind != cur:
                if cur in ("00", "FF") and idx - cur_start >= 256 and len(runs) < 100:
                    runs.append({"wzór": cur, "od": f"0x{cur_start * block:x}", "bloków": idx - cur_start})
                cur, cur_start = kind, idx
            idx += 1
            if progress and idx % 1024 == 0:
                progress(idx * block, size)
        if cur in ("00", "FF") and idx - cur_start >= 256 and len(runs) < 100:
            runs.append({"wzór": cur, "od": f"0x{cur_start * block:x}", "bloków": idx - cur_start})
    total = max(zero + ff + data, 1)
    fs = fs_type(p)
    verdict = []
    if data == 0:
        verdict.append("Obraz nie zawiera danych (całkowicie pusty) — partycja skasowana lub nieodczytana.")
    elif fs.startswith("nieznany") and data / total > 0.05:
        verdict.append("Nie rozpoznano nagłówka systemu plików — możliwe uszkodzenie początku partycji lub dane surowe.")
    if ff / total > 0.5 and data:
        verdict.append("Ponad 50% bloków 0xFF — typowe dla skasowanej pamięci NAND/NOR lub błędów odczytu.")
    return {"plik": p.name, "fs": fs, "bloki": total, "dane_%": round(100 * data / total, 2),
            "zera_%": round(100 * zero / total, 2), "ff_%": round(100 * ff / total, 2),
            "duże_puste_obszary": runs, "ocena": verdict or ["Brak oczywistych oznak uszkodzenia."]}


def trim(path: str | Path, out: str | Path, pad_byte: int | None = None) -> dict:
    """Przycina końcowe bloki wypełnione 0x00 (lub 0xFF) — przydatne dla zrzutów RAW."""
    p, o = Path(path), Path(out)
    data_end = 0
    with open(p, "rb") as f:
        off = 0
        while chunk := f.read(1 << 20):
            stripped = chunk.rstrip(bytes([pad_byte])) if pad_byte is not None else chunk.rstrip(b"\0").rstrip(b"\xff")
            if stripped:
                data_end = off + len(stripped)
            off += len(chunk)
    with open(p, "rb") as src, open(o, "wb") as dst:
        left = data_end
        while left > 0:
            c = src.read(min(left, 1 << 20))
            dst.write(c)
            left -= len(c)
    return {"wejście": p.stat().st_size, "wyjście": data_end, "usunięto": p.stat().st_size - data_end}


def split(path: str | Path, outdir: str | Path, chunk_size: int) -> list[Path]:
    p, od = Path(path), Path(outdir)
    od.mkdir(parents=True, exist_ok=True)
    parts = []
    with open(p, "rb") as f:
        i = 0
        while c := f.read(chunk_size):
            q = od / f"{p.name}.{i:03d}"
            q.write_bytes(c)
            parts.append(q)
            i += 1
    return parts


def join(parts: list[str | Path], out: str | Path) -> Path:
    o = Path(out)
    with open(o, "wb") as dst:
        for q in sorted(map(Path, parts)):
            dst.write(q.read_bytes())
    return o


def extract_region(path: str | Path, out: str | Path, offset: int, length: int) -> Path:
    """Wycina fragment obrazu RAW (np. pojedynczą partycję z pełnego zrzutu na podstawie GPT)."""
    o = Path(out)
    with open(path, "rb") as src, open(o, "wb") as dst:
        src.seek(offset)
        left = length
        while left > 0:
            c = src.read(min(left, 1 << 20))
            if not c:
                break
            dst.write(c)
            left -= len(c)
    return o


def split_full_dump(dump: str | Path, outdir: str | Path, sector_size: int | None = None) -> list[Path]:
    """Dzieli pełny zrzut pamięci na partycje według GPT zawartego w zrzucie."""
    from gsm_toolkit.storage.gpt import parse_gpt_file
    t = parse_gpt_file(dump, sector_size)
    od = Path(outdir)
    od.mkdir(parents=True, exist_ok=True)
    return [extract_region(dump, od / f"{p.name or 'part'}.img", p.offset, p.size) for p in t.partitions]


def to_raw(path: str | Path, out: str | Path) -> Path:
    """Konwersja sparse → raw (jeśli trzeba); dla raw kopiuje."""
    p = Path(path)
    if sparse.is_sparse(p):
        sparse.unsparse(p, Path(out))
    else:
        import shutil
        shutil.copyfile(p, out)
    return Path(out)
