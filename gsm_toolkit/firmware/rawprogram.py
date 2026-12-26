"""Qualcomm rawprogram*.xml / patch*.xml (Firehose/QFIL) — parser i walidacja."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ProgramEntry:
    label: str
    filename: str
    start_sector: str
    num_sectors: int
    sector_size: int
    lun: int
    sparse: bool

    @property
    def size(self) -> int:
        return self.num_sectors * self.sector_size

    def to_dict(self) -> dict:
        return {"etykieta": self.label, "plik": self.filename, "start_sector": self.start_sector,
                "sektory": self.num_sectors, "rozmiar": self.size, "LUN": self.lun, "sparse": self.sparse}


def _i(v: str | None, d: int = 0) -> int:
    try:
        return int(str(v).strip().rstrip("."), 0)
    except (TypeError, ValueError):
        return d


def parse_rawprogram(path: str | Path) -> list[ProgramEntry]:
    root = ET.parse(path).getroot()
    out = []
    for el in root.iter("program"):
        a = el.attrib
        out.append(ProgramEntry(a.get("label", ""), a.get("filename", ""), a.get("start_sector", "0"),
                                _i(a.get("num_partition_sectors")), _i(a.get("SECTOR_SIZE_IN_BYTES"), 512),
                                _i(a.get("physical_partition_number")), a.get("sparse", "false").lower() == "true"))
    return out


def parse_patch(path: str | Path) -> list[dict]:
    root = ET.parse(path).getroot()
    return [dict(el.attrib) for el in root.iter("patch")]


def validate(path: str | Path, imagedir: str | Path | None = None) -> dict:
    entries = parse_rawprogram(path)
    base = Path(imagedir) if imagedir else Path(path).parent
    issues, total = [], 0
    for e in entries:
        if not e.filename:
            continue
        f = base / e.filename
        if not f.exists():
            issues.append(f"Brak pliku {e.filename} ({e.label})")
            continue
        total += f.stat().st_size
        if e.num_sectors and not e.sparse and f.stat().st_size > e.size:
            issues.append(f"{e.filename} większy niż partycja {e.label}")
    luns = sorted({e.lun for e in entries})
    return {"wpisy": len(entries), "z_plikiem": sum(1 for e in entries if e.filename), "LUN": luns,
            "pamięć": "UFS" if len(luns) > 1 or (entries and entries[0].sector_size == 4096) else "eMMC",
            "łączny_rozmiar_plików": total, "problemy": issues or ["Brak problemów"], "ok": not issues}
