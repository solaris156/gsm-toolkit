"""Wątki robocze: każda długa operacja działa poza wątkiem GUI (QThread)."""
from __future__ import annotations

import dataclasses
import enum
import traceback
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QThread, Signal

from gsm_toolkit.core.safety import OpContext


def to_jsonable(obj: Any, depth: int = 0) -> Any:
    """Zamienia wynik akcji na strukturę możliwą do wyświetlenia/serializacji."""
    if depth > 12:
        return str(obj)
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, (bytes, bytearray)):
        return obj[:64].hex() + ("…" if len(obj) > 64 else "")
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, enum.Enum):
        return obj.value
    if isinstance(obj, dict):
        return {str(k): to_jsonable(v, depth + 1) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [to_jsonable(v, depth + 1) for v in obj]
    if hasattr(obj, "to_dict"):
        try:
            return to_jsonable(obj.to_dict(), depth + 1)
        except Exception:  # noqa: BLE001
            pass
    if dataclasses.is_dataclass(obj):
        return to_jsonable(dataclasses.asdict(obj), depth + 1)
    if hasattr(obj, "__dict__"):
        return to_jsonable({k: v for k, v in vars(obj).items() if not k.startswith("_")}, depth + 1)
    return str(obj)


class FuncWorker(QThread):
    """Uruchamia dowolną funkcję w tle (np. wykrywanie urządzeń)."""
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[[], Any], parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self) -> None:
        try:
            self.done.emit(self.fn())
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"{type(e).__name__}: {e}")


class ActionWorker(QThread):
    """Wykonuje akcję katalogu z kontekstem bezpieczeństwa; log i postęp przekazywane sygnałami."""
    log = Signal(str)
    progress = Signal(int, int)
    done = Signal(object, object)       # (wynik, OpContext)
    failed = Signal(str, str)           # (komunikat, traceback)

    def __init__(self, action, params: dict, device: dict, dry_run: bool, confirmed: bool, auto_backup: bool,
                 user: str = "", parent=None):
        super().__init__(parent)
        from gsm_toolkit.actions.base import RunCtx
        self.action = action
        self.op = OpContext(dry_run=dry_run, confirmed=confirmed, auto_backup=auto_backup,
                            device_serial=device.get("serial", "") or "", user=user,
                            log=self.log.emit, progress=lambda d, t: self.progress.emit(int(d), int(t)))
        self.ctx = RunCtx(self.op, params, device)

    def cancel(self) -> None:
        self.op.cancel.cancel()

    def run(self) -> None:
        try:
            self.log.emit(f"▶ {self.action.title}" + (" [DRY-RUN]" if self.op.dry_run else ""))
            res = self.action.func(self.ctx)
            self.done.emit(res, self.op)
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"{type(e).__name__}: {e}", traceback.format_exc())
