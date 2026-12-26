"""MediaTek scatter (*_Android_scatter.txt) — format v1 (klucz: wartość) i v2 (YAML-podobny)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ScatterPartition:
    index: str
    name: str
    file_name: str = ""
    is_download: bool = False
    type: str = ""
    linear_start_addr: int = 0
    physical_start_addr: int = 0
    partition_size: int = 0
    region: str = ""
    storage: str = ""
    operation_type: str = ""
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"indeks": self.index, "nazwa": self.name, "plik": self.file_name, "download": self.is_download,
                "typ": self.type, "adres": hex(self.linear_start_addr), "rozmiar": self.partition_size,
                "region": self.region, "pamięć": self.storage, "operacja": self.operation_type}


def _int(v: str) -> int:
    v = v.strip()
    try:
        return int(v, 16) if v.lower().startswith("0x") else int(v)
    except ValueError:
        return 0


def parse_scatter_text(text: str) -> tuple[dict, list[ScatterPartition]]:
    general: dict = {}
    parts: list[ScatterPartition] = []
    cur: dict | None = None

    def flush():
        if cur and cur.get("partition_name"):
            parts.append(ScatterPartition(
                index=cur.get("partition_index", str(len(parts))), name=cur["partition_name"],
                file_name=cur.get("file_name", ""), is_download=cur.get("is_download", "").lower() == "true",
                type=cur.get("type", ""), linear_start_addr=_int(cur.get("linear_start_addr", "0")),
                physical_start_addr=_int(cur.get("physical_start_addr", "0")),
                partition_size=_int(cur.get("partition_size", "0")), region=cur.get("region", ""),
                storage=cur.get("storage", ""), operation_type=cur.get("operation_type", ""),
                extra={k: v for k, v in cur.items() if k not in ScatterPartition.__dataclass_fields__}))

    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        m = re.match(r"^\s*-?\s*([\w\-]+)\s*:\s*(.*)$", line)
        if not m:
            continue
        k, v = m.group(1), m.group(2).strip()
        if k == "partition_index":
            flush()
            cur = {"partition_index": v}
        elif cur is None:
            if k in ("platform", "project", "storage", "boot_channel", "block_size", "config_version", "skip_pmt_operate"):
                general[k] = v
        else:
            cur[k] = v
    flush()
    return general, parts


def parse_scatter(path: str | Path) -> list[ScatterPartition]:
    return parse_scatter_text(Path(path).read_text(errors="replace"))[1]


def scatter_info(path: str | Path) -> dict:
    general, parts = parse_scatter_text(Path(path).read_text(errors="replace"))
    base = Path(path).parent
    missing = [p.file_name for p in parts if p.is_download and p.file_name not in ("", "NONE") and not (base / p.file_name).exists()]
    return {"ogólne": general, "platforma": general.get("platform", ""), "partycje": [p.to_dict() for p in parts],
            "do_pobrania": sum(1 for p in parts if p.is_download), "brakujące_pliki": missing}


def validate_scatter(path: str | Path, device_platform: str = "") -> dict:
    """Weryfikacja zgodności plików firmware: platforma, brakujące pliki, rozmiary obrazów vs partycje, nakładanie."""
    general, parts = parse_scatter_text(Path(path).read_text(errors="replace"))
    base = Path(path).parent
    issues = []
    if device_platform and general.get("platform") and general["platform"].lower() != device_platform.lower():
        issues.append(f"Platforma scatter {general['platform']} ≠ urządzenie {device_platform}")
    for p in parts:
        if p.is_download and p.file_name not in ("", "NONE"):
            f = base / p.file_name
            if not f.exists():
                issues.append(f"Brak pliku {p.file_name} dla {p.name}")
            elif p.partition_size and f.stat().st_size > p.partition_size:
                issues.append(f"{p.file_name} ({f.stat().st_size} B) większy niż partycja {p.name} ({p.partition_size} B)")
    seq = sorted((p for p in parts if p.partition_size and p.region in ("", "EMMC_USER", "UFS_LU2")), key=lambda p: p.linear_start_addr)
    for a, b in zip(seq, seq[1:]):
        if a.linear_start_addr + a.partition_size > b.linear_start_addr and b.linear_start_addr != 0:
            issues.append(f"Nakładanie partycji {a.name} i {b.name}")
    return {"ok": not issues, "problemy": issues or ["Brak problemów"]}
