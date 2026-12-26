"""Logi rotowane + most do konsoli GUI."""
from __future__ import annotations

import logging
import logging.handlers
import sys
import traceback
from typing import Callable

from gsm_toolkit.core import paths

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
_listeners: list[Callable[[str, str], None]] = []


class _ListenerHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        msg = self.format(record)
        for cb in list(_listeners):
            try:
                cb(record.levelname, msg)
            except Exception:  # pragma: no cover - listener nie może zabić logowania
                pass


def add_listener(cb: Callable[[str, str], None]) -> None:
    _listeners.append(cb)


def remove_listener(cb: Callable[[str, str], None]) -> None:
    if cb in _listeners:
        _listeners.remove(cb)


def setup_logging(level: str = "INFO") -> logging.Logger:
    root = logging.getLogger("gsm_toolkit")
    if getattr(root, "_configured", False):
        root.setLevel(level)
        return root
    root.setLevel(level)
    fmt = logging.Formatter(LOG_FORMAT)
    fh = logging.handlers.RotatingFileHandler(
        paths.log_dir() / "gsm_toolkit.log", maxBytes=2 * 1024 * 1024, backupCount=10, encoding="utf-8"
    )
    fh.setFormatter(fmt)
    root.addHandler(fh)
    sh = logging.StreamHandler(sys.stderr)
    sh.setFormatter(fmt)
    sh.setLevel(logging.WARNING)
    root.addHandler(sh)
    lh = _ListenerHandler()
    lh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%H:%M:%S"))
    root.addHandler(lh)
    root._configured = True  # type: ignore[attr-defined]
    _install_excepthook(root)
    return root


def _install_excepthook(logger: logging.Logger) -> None:
    """Diagnostyka błędów programu: nieobsłużone wyjątki trafiają do logu i pliku crash."""
    prev = sys.excepthook

    def hook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        logger.critical("Nieobsłużony wyjątek:\n%s", text)
        try:
            (paths.log_dir() / "crash_last.txt").write_text(text, encoding="utf-8")
        except OSError:
            pass
        prev(exc_type, exc, tb)

    sys.excepthook = hook


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"gsm_toolkit.{name}")
