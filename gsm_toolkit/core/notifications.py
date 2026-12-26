"""System powiadomień: lekka szyna zdarzeń (GUI subskrybuje i pokazuje toasty/tray)."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Callable


@dataclass
class Notification:
    title: str
    message: str
    level: str = "info"   # info | success | warning | error
    ts: float = field(default_factory=time.time)


class NotificationBus:
    def __init__(self):
        self._subs: list[Callable[[Notification], None]] = []
        self.history: list[Notification] = []
        self._lock = threading.Lock()

    def subscribe(self, cb: Callable[[Notification], None]) -> None:
        self._subs.append(cb)

    def unsubscribe(self, cb: Callable[[Notification], None]) -> None:
        if cb in self._subs:
            self._subs.remove(cb)

    def notify(self, title: str, message: str, level: str = "info") -> Notification:
        n = Notification(title, message, level)
        with self._lock:
            self.history.append(n)
            del self.history[:-200]
        for cb in list(self._subs):
            try:
                cb(n)
            except Exception:
                pass
        return n


bus = NotificationBus()
