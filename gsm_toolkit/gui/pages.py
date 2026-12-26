"""Strony GUI: pulpit startowy i strona sekcji katalogu (lista akcji + formularz + wynik)."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
                               QScrollArea, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
                               QHeaderView)

from gsm_toolkit import actions as reg
from gsm_toolkit.actions.base import FULL, NATIVE, SKIPPED
from gsm_toolkit.core.i18n import tr
from gsm_toolkit.gui.widgets import ParamForm, ResultView


def status_badge(status: str) -> tuple[str, str]:
    if status == FULL:
        return tr("pełna"), "badgeFull"
    if status == SKIPPED:
        return tr("pominięta"), "badge"
    if status == NATIVE:
        return tr("natywna"), "badgeFull"
    if "sprzętu" in status:
        return tr("sprzęt"), "badgeDanger"
    if "zewnętrzne" in status:
        return tr("narzędzie zewn."), "badgeExt"
    return tr("urządzenie"), "badgeExt"


class DashboardPage(QWidget):
    """Pulpit: statystyki katalogu i stan narzędzi zewnętrznych."""
    refresh_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        h = QLabel("🏠 " + tr("Pulpit"))
        h.setObjectName("h1")
        lay.addWidget(h)
        self.stats = QLabel()
        self.stats.setObjectName("muted")
        self.stats.setWordWrap(True)
        lay.addWidget(self.stats)

        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        top = QHBoxLayout()
        t = QLabel("<b>" + tr("Narzędzia zewnętrzne") + "</b>")
        top.addWidget(t)
        top.addStretch(1)
        btn = QPushButton(tr("Odśwież"))
        btn.clicked.connect(self.refresh_tools)
        top.addWidget(btn)
        cl.addLayout(top)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([tr("Narzędzie"), tr("Dostępne"), tr("Opis"), tr("Instalacja")])
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        cl.addWidget(self.table)
        lay.addWidget(card, 1)
        note = QLabel(tr("Uwaga: program nie był testowany na fizycznym telefonie. Operacje zapisu domyślnie "
                         "działają w trybie dry-run. Obchodzenie FRP, zmiana IMEI i obchodzenie blokad nie są "
                         "obsługiwane."))
        note.setWordWrap(True)
        note.setObjectName("muted")
        lay.addWidget(note)
        self.update_stats()
        self.refresh_tools()

    def update_stats(self) -> None:
        acts = reg.all_actions()
        counts: dict[str, int] = {}
        for a in acts:
            label, _ = status_badge(a.status)
            counts[label] = counts.get(label, 0) + 1
        parts = ", ".join(f"{k}: {v}" for k, v in sorted(counts.items()))
        self.stats.setText(tr("Sekcji: {s} · akcji: {a}").format(s=len(reg.SECTIONS), a=len(acts)) + f" · {parts}")

    def refresh_tools(self) -> None:
        from gsm_toolkit.core.tools import tool_status
        rows = tool_status()
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            vals = [r["narzędzie"], "✔" if r["dostępne"] else "✘", r["opis"], r["instalacja"]]
            for j, v in enumerate(vals):
                self.table.setItem(i, j, QTableWidgetItem(str(v)))
        self.table.resizeColumnToContents(0)
        self.table.resizeColumnToContents(1)


class SectionPage(QWidget):
    """Strona jednej sekcji katalogu."""
    run_requested = Signal(object, dict)     # (Action, parametry)
    cancel_requested = Signal()

    def __init__(self, section_id: str, parent=None):
        super().__init__(parent)
        self.section_id = section_id
        sec = next(s for s in reg.SECTIONS if s[0] == section_id)
        self.actions = reg.by_section(section_id)
        self.current = None
        self.form: ParamForm | None = None
        self.last_result: Any = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        h = QLabel(f"{sec[3]}  {tr(sec[1])}")
        h.setObjectName("h1")
        lay.addWidget(h)
        sub = QLabel(tr("Akcji w sekcji: {n}").format(n=len(self.actions)))
        sub.setObjectName("muted")
        lay.addWidget(sub)

        split = QSplitter(Qt.Horizontal)
        self.list = QListWidget()
        self.list.setObjectName("actions")
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        for a in self.actions:
            label, _ = status_badge(a.status)
            it = QListWidgetItem(("⚠ " if a.dangerous else "") + tr(a.title) + f"   · {label}")
            it.setData(Qt.UserRole, a.id)
            it.setToolTip(a.description or a.title)
            self.list.addItem(it)
        self.list.currentRowChanged.connect(self._select)
        split.addWidget(self.list)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(8, 0, 0, 0)
        self.card = QFrame()
        self.card.setObjectName("card")
        cl = QVBoxLayout(self.card)
        self.title = QLabel()
        self.title.setStyleSheet("font-size: 15pt; font-weight: 600;")
        self.title.setWordWrap(True)
        self.badge = QLabel()
        self.desc = QLabel()
        self.desc.setWordWrap(True)
        self.desc.setObjectName("muted")
        self.covers = QLabel()
        self.covers.setWordWrap(True)
        self.covers.setObjectName("muted")
        tl = QHBoxLayout()
        tl.addWidget(self.title, 1)
        tl.addWidget(self.badge, 0, Qt.AlignTop)
        cl.addLayout(tl)
        cl.addWidget(self.desc)
        cl.addWidget(self.covers)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setMinimumHeight(120)
        self.scroll.setMaximumHeight(280)
        self.scroll.viewport().setAutoFillBackground(False)
        cl.addWidget(self.scroll)
        btns = QHBoxLayout()
        self.run_btn = QPushButton(tr("Uruchom"))
        self.run_btn.setObjectName("primary")
        self.run_btn.clicked.connect(self._run)
        self.cancel_btn = QPushButton(tr("Anuluj"))
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel_requested.emit)
        self.save_btn = QPushButton(tr("Zapisz raport"))
        self.save_btn.setEnabled(False)
        self.save_btn.clicked.connect(self._save_report)
        btns.addWidget(self.run_btn)
        btns.addWidget(self.cancel_btn)
        btns.addStretch(1)
        btns.addWidget(self.save_btn)
        cl.addLayout(btns)
        rl.addWidget(self.card)
        self.result = ResultView()
        rl.addWidget(self.result, 1)
        split.addWidget(right)
        split.setStretchFactor(0, 2)
        split.setStretchFactor(1, 5)
        split.setSizes([330, 820])
        lay.addWidget(split, 1)
        if self.actions:
            self.list.setCurrentRow(0)

    # --- wybór akcji ---
    def _select(self, row: int) -> None:
        if row < 0 or row >= len(self.actions):
            return
        a = self.actions[row]
        self.current = a
        self.title.setText(tr(a.title))
        label, obj = status_badge(a.status)
        self.badge.setText(label)
        self.badge.setObjectName(obj)
        self.badge.style().unpolish(self.badge)
        self.badge.style().polish(self.badge)
        extra = []
        if a.dangerous:
            extra.append(tr("⚠ Operacja modyfikująca — wymaga potwierdzenia (lub działa jako dry-run)."))
        if a.needs:
            extra.append(tr("Wymaga: {n}").format(n=a.needs))
        self.desc.setText("\n".join([tr(a.description or "")] + extra + [tr("Status: {s}").format(s=a.status),
                                                                          tr("Moduł: {m}").format(m=a.module)]))
        self.covers.setText(tr("Pokrywa punkty katalogu:") + " " + "; ".join(a.covers) if a.covers else "")
        self.form = ParamForm(a.params)
        self.scroll.setWidget(self.form)
        self.run_btn.setObjectName("danger" if a.dangerous else "primary")
        self.run_btn.style().unpolish(self.run_btn)
        self.run_btn.style().polish(self.run_btn)

    def select_action(self, action_id: str) -> bool:
        for i, a in enumerate(self.actions):
            if a.id == action_id:
                self.list.setCurrentRow(i)
                return True
        return False

    def _run(self) -> None:
        if not self.current or not self.form:
            return
        miss = self.form.missing()
        if miss:
            from gsm_toolkit.core.notifications import bus
            bus.notify(tr("Brak parametrów"), ", ".join(miss), "warning")
            return
        self.run_requested.emit(self.current, self.form.values())

    def set_running(self, running: bool) -> None:
        self.run_btn.setEnabled(not running)
        self.cancel_btn.setEnabled(running)
        self.list.setEnabled(not running)

    def show_result(self, data: Any) -> None:
        self.last_result = data
        self.result.show_result(data)
        self.save_btn.setEnabled(True)

    def _save_report(self) -> None:
        if self.last_result is None or not self.current:
            return
        from gsm_toolkit.core.paths import report_dir
        path, flt = QFileDialog.getSaveFileName(self, tr("Zapisz raport"), str(report_dir() / f"{self.current.id}.html"),
                                                "HTML (*.html);;JSON (*.json);;PDF (*.pdf)")
        if path:
            self.save_report(path)

    def save_report(self, path: str):
        from pathlib import Path

        from gsm_toolkit.core.reports import Report
        fmt = Path(path).suffix.lstrip(".").lower() or "html"
        if fmt not in ("html", "json", "pdf"):
            fmt = "html"
        rep = Report(tr(self.current.title), kind=self.section_id)
        rep.add(tr("Wynik"), self.last_result)
        out = rep.save(fmt, Path(path))
        from gsm_toolkit.core.notifications import bus
        bus.notify(tr("Raport zapisany"), str(out), "success")
        return out
