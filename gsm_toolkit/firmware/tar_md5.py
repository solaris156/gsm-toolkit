"""Samsung TAR.MD5 (Odin): weryfikacja dopisanej sumy MD5, lista i rozpakowanie zawartości."""
from __future__ import annotations

import hashlib
import re
import tarfile
from pathlib import Path
from typing import Callable

ODIN_PREFIXES = {"BL": "Bootloader", "AP": "System (AP/PDA)", "CP": "Modem (CP/Phone)", "CSC": "CSC (czyści dane)",
                 "HOME_CSC": "CSC (zachowuje dane)", "USERDATA": "Dane użytkownika"}


def read_trailer(path: str | Path) -> tuple[int, str, str]:
    """Zwraca (rozmiar_części_tar, md5_hex, nazwa) z ostatniej linii '<md5>  <nazwa>\\n'."""
    p = Path(path)
    size = p.stat().st_size
    with open(p, "rb") as f:
        f.seek(max(0, size - 512))
        tail = f.read()
    m = re.search(rb"([0-9a-f]{32})\s+(\S+)\s*$", tail)
    if not m:
        raise ValueError("Brak sumy MD5 na końcu pliku (to nie jest .tar.md5 lub plik uszkodzony)")
    trailer_len = len(tail) - m.start()
    return size - trailer_len, m.group(1).decode(), m.group(2).decode()


def verify(path: str | Path, progress: Callable[[int, int], None] | None = None) -> dict:
    tar_len, expected, name = read_trailer(path)
    h = hashlib.md5()
    done = 0
    with open(path, "rb") as f:
        while done < tar_len:
            chunk = f.read(min(4 << 20, tar_len - done))
            if not chunk:
                break
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, tar_len)
    return {"plik": Path(path).name, "nazwa_w_sumie": name, "oczekiwana": expected, "obliczona": h.hexdigest(),
            "zgodna": h.hexdigest() == expected}


def list_contents(path: str | Path) -> list[dict]:
    with tarfile.open(path, "r:") as tf:
        return [{"nazwa": m.name, "rozmiar": m.size, "lz4": m.name.endswith(".lz4")} for m in tf.getmembers() if m.isfile()]


def extract(path: str | Path, outdir: str | Path, decompress_lz4: bool = True,
            log: Callable[[str], None] | None = None) -> list[Path]:
    from gsm_toolkit.firmware.lz4util import decompress_file

    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    out = []
    with tarfile.open(path, "r:") as tf:
        for m in tf.getmembers():
            if not m.isfile() or "/" in m.name.strip("./") or m.name.startswith(".."):
                continue
            if hasattr(tarfile, "data_filter"):
                tf.extract(m, outdir, filter="data")
            else:  # pragma: no cover
                tf.extract(m, outdir)
            p = outdir / m.name
            if decompress_lz4 and p.suffix == ".lz4":
                p = decompress_file(p, p.with_suffix(""))
            if log:
                log(f"Rozpakowano {p.name}")
            out.append(p)
    return out


def classify(name: str) -> str:
    base = Path(name).name.upper()
    for pre in sorted(ODIN_PREFIXES, key=len, reverse=True):
        if base.startswith(pre + "_"):
            return pre
    return ""


def parse_samsung_version(filename: str) -> dict:
    """Np. AP_A515FXXU5DUB1_... -> model A515F, region XX, bootloader 5, rok/miesiąc."""
    # model | region (2-3 litery) | typ U/S | rewizja BL | aktualizacja główna | rok | miesiąc | build
    m = re.search(r"([A-Z]{1,2}\d{3,4}[A-Z]{1,2}?)([A-Z]{2,3})([SU])([0-9A-Z])([A-Z])([A-Z])([A-L])([0-9A-Z])",
                  filename.upper())
    if not m:
        return {}
    year = 2001 + (ord(m.group(6)) - ord("A"))
    month = ord(m.group(7)) - ord("A") + 1
    return {"model": m.group(1), "region_kod": m.group(2), "typ": m.group(3), "rewizja_bootloadera": m.group(4),
            "aktualizacja_główna": m.group(5), "rok": year, "miesiąc": month, "build": m.group(8),
            "wersja": "".join(m.groups())}
