"""Bezpieczeństwo operacji: potwierdzenia, dry-run, automatyczna kopia, blokady zabronionych działań.

Zasady projektu (twarde):
* Brak funkcji obchodzenia FRP, blokad operatora/konta ani zmiany IMEI.
* Zapis partycji frp/persist-owych związanych z ochroną przed kradzieżą jest blokowany.
* Przywracanie NVRAM/NVDATA/QCN wymaga, aby kopia pochodziła z TEGO SAMEGO urządzenia
  (zgodny numer seryjny) — inaczej byłaby to de facto zmiana IMEI.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from gsm_toolkit.core import paths
from gsm_toolkit.core.logging_setup import get_logger
from gsm_toolkit.core.tools import CancelToken

log = get_logger("safety")

# Partycje, których zapis/kasowanie mogłoby służyć obejściu FRP / zabezpieczeń.
PROTECTED_PARTITIONS = {"frp", "persistent", "config", "pdb", "steady", "persistbak"}
# Elementy NV Qualcomm związane z IMEI/ESN/MEID — nigdy nie zapisujemy.
FORBIDDEN_NV_ITEMS = {550, 5, 1943, 1192, 6853, 6828, 2830, 4678}


class ForbiddenOperation(PermissionError):
    pass


class NotConfirmed(RuntimeError):
    pass


def check_partition_write(name: str) -> None:
    n = name.lower().strip()
    if n.endswith(("_a", "_b")):
        n = n[:-2]
    if n in PROTECTED_PARTITIONS:
        raise ForbiddenOperation(
            f"Zapis/kasowanie partycji '{name}' jest zablokowany — mógłby służyć obejściu FRP. "
            "GSM Toolkit nie wspiera takich operacji.")


def check_same_device(backup_meta: dict, device_serial: str) -> None:
    src = (backup_meta or {}).get("device_serial", "")
    if not src or not device_serial or src != device_serial:
        raise ForbiddenOperation(
            "Przywracanie danych identyfikacyjnych (NVRAM/NVDATA/QCN/EFS) jest dozwolone wyłącznie na tym samym "
            f"urządzeniu, z którego wykonano kopię (kopia: '{src or '?'}', urządzenie: '{device_serial or '?'}').")


@dataclass
class OpContext:
    """Kontekst operacji przekazywany do każdej funkcji wykonawczej."""
    dry_run: bool = True
    confirmed: bool = False
    auto_backup: bool = True
    device_serial: str = ""
    user: str = ""
    log: Callable[[str], None] = field(default=lambda s: log.info(s))
    progress: Callable[[int, int], None] = field(default=lambda done, total: None)
    cancel: CancelToken = field(default_factory=CancelToken)
    report: list[dict] = field(default_factory=list)

    def step(self, msg: str, **data) -> None:
        self.report.append({"ts": time.time(), "msg": msg, **data})
        self.log(msg)

    def guard(self, description: str) -> bool:
        """Zwraca True, jeśli operację zapisu należy faktycznie wykonać."""
        if self.cancel.cancelled:
            raise NotConfirmed("Operacja anulowana")
        if self.dry_run:
            self.step(f"[DRY-RUN] Pominięto: {description}", dry_run=True)
            return False
        if not self.confirmed:
            raise NotConfirmed(f"Operacja wymaga potwierdzenia: {description}")
        self.step(f"Wykonywanie: {description}")
        return True


def backup_path(device_serial: str, label: str, suffix: str = ".img") -> Path:
    d = paths.backup_dir() / (device_serial or "unknown") / time.strftime("%Y%m%d-%H%M%S")
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{label}{suffix}"


def write_backup_meta(img: Path, device_serial: str, kind: str, extra: dict | None = None) -> Path:
    """Zapisuje metadane kopii (serial, sha256) obok pliku — wykorzystywane przy weryfikacji/przywracaniu."""
    h = hashlib.sha256()
    with open(img, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    meta = {"file": img.name, "device_serial": device_serial, "kind": kind, "sha256": h.hexdigest(),
            "size": img.stat().st_size, "created": time.time(), **(extra or {})}
    mp = img.with_suffix(img.suffix + ".json")
    mp.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return mp


def read_backup_meta(img: Path) -> dict:
    mp = Path(str(img) + ".json")
    return json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else {}
