"""Wspólne widżety: formularz parametrów akcji, widok wyniku, powiadomienia (toast)."""
from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QPlainTextEdit, QPushButton, QSpinBox, QTabWidget, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from gsm_toolkit.actions.base import Param
from gsm_toolkit.core.i18n import tr


class PathEdit(QWidget):
    def __init__(self, param: Param, parent=None):
        super().__init__(parent)
        self.param = param
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(str(param.default or ""))
        self.edit.setPlaceholderText(param.placeholder or tr("Wybierz…"))
        btn = QPushButton("…")
        btn.setFixedWidth(36)
        btn.clicked.connect(self._browse)
        lay.addWidget(self.edit, 1)
        lay.addWidget(btn)

    def _browse(self) -> None:
        k, flt = self.param.kind, self.param.filter or tr("Wszystkie pliki (*)")
        if k == "dir":
            v = QFileDialog.getExistingDirectory(self, self.param.label)
        elif k == "save":
            v, _ = QFileDialog.getSaveFileName(self, self.param.label, "", flt)
        elif k == "files":
            vs, _ = QFileDialog.getOpenFileNames(self, self.param.label, "", flt)
            v = ";".join(vs)
        else:
            v, _ = QFileDialog.getOpenFileName(self, self.param.label, "", flt)
        if v:
            self.edit.setText(v)

    def value(self) -> str:
        return self.edit.text().strip()


class ParamForm(QWidget):
    """Formularz budowany z listy Param."""

    def __init__(self, params: list[Param], parent=None):
        super().__init__(parent)
        self.params = params
        self.widgets: dict[str, QWidget] = {}
        self.setObjectName("paramForm")
        self.setAttribute(Qt.WA_StyledBackground, True)
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        for p in params:
            w = self._make(p)
            self.widgets[p.name] = w
            label = p.label + (" *" if p.required else "")
            form.addRow(QLabel(label), w)
        if not params:
            lbl = QLabel(tr("Ta akcja nie wymaga parametrów."))
            lbl.setObjectName("muted")
            form.addRow(lbl)

    @staticmethod
    def _make(p: Param) -> QWidget:
        if p.kind == "bool":
            w = QCheckBox()
            w.setChecked(bool(p.default))
            return w
        if p.kind == "int":
            w = QSpinBox()
            w.setRange(0, 2_000_000_000)
            w.setValue(int(p.default or 0))
            return w
        if p.kind == "choice":
            w = QComboBox()
            for ch in p.choices:
                w.addItem(str(ch) if ch != "" else "—", ch)
            idx = max(0, w.findData(p.default))
            w.setCurrentIndex(idx)
            return w
        if p.kind in ("file", "files", "dir", "save"):
            return PathEdit(p)
        if p.kind == "multiline":
            w = QPlainTextEdit(str(p.default or ""))
            w.setPlaceholderText(p.placeholder)
            w.setFixedHeight(90)
            return w
        w = QLineEdit(str(p.default or ""))
        w.setPlaceholderText(p.placeholder)
        if p.kind == "password":
            w.setEchoMode(QLineEdit.Password)
        return w

    def values(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for p in self.params:
            w = self.widgets[p.name]
            if isinstance(w, QCheckBox):
                out[p.name] = w.isChecked()
            elif isinstance(w, QSpinBox):
                out[p.name] = w.value()
            elif isinstance(w, QComboBox):
                out[p.name] = w.currentData()
            elif isinstance(w, PathEdit):
                out[p.name] = w.value()
            elif isinstance(w, QPlainTextEdit):
                out[p.name] = w.toPlainText()
            else:
                out[p.name] = w.text().strip()
        return out

    def missing(self) -> list[str]:
        v = self.values()
        return [p.label for p in self.params if p.required and v.get(p.name) in ("", None)]

    def set_values(self, values: dict) -> None:
        for k, v in values.items():
            w = self.widgets.get(k)
            if isinstance(w, QCheckBox):
                w.setChecked(bool(v))
            elif isinstance(w, QSpinBox):
                w.setValue(int(v))
            elif isinstance(w, QComboBox):
                w.setCurrentIndex(max(0, w.findData(v)))
            elif isinstance(w, PathEdit):
                w.edit.setText(str(v))
            elif isinstance(w, QPlainTextEdit):
                w.setPlainText(str(v))
            elif isinstance(w, QLineEdit):
                w.setText(str(v))


class ResultView(QTabWidget):
    """Wynik akcji: drzewo (struktura) + tekst (JSON / surowe wyjście)."""

    MAX_ITEMS = 2000

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([tr("Klucz"), tr("Wartość")])
        self.tree.setAlternatingRowColors(True)
        self.tree.setColumnWidth(0, 260)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setObjectName("console")
        self.addTab(self.tree, tr("Wynik"))
        self.addTab(self.text, tr("Tekst / JSON"))
        self._count = 0

    def clear_result(self) -> None:
        self.tree.clear()
        self.text.clear()

    def show_result(self, data: Any) -> None:
        self.clear_result()
        self._count = 0
        if isinstance(data, str):
            self.text.setPlainText(data)
            QTreeWidgetItem(self.tree, [tr("wynik"), data[:300]])
            self.setCurrentIndex(1 if "\n" in data else 0)
            return
        self._add(self.tree.invisibleRootItem(), data)
        self.tree.expandToDepth(1)
        self.text.setPlainText(json.dumps(data, indent=2, ensure_ascii=False, default=str)[:2_000_000])
        self.setCurrentIndex(0)

    def _add(self, parent: QTreeWidgetItem, data: Any) -> None:
        if self._count > self.MAX_ITEMS:
            return
        if isinstance(data, dict):
            for k, v in data.items():
                self._count += 1
                it = QTreeWidgetItem(parent, [str(k), "" if isinstance(v, (dict, list)) else self._fmt(v)])
                if isinstance(v, (dict, list)):
                    it.setText(1, f"[{len(v)}]")
                    self._add(it, v)
        elif isinstance(data, list):
            for i, v in enumerate(data):
                self._count += 1
                label = str(i)
                if isinstance(v, dict):
                    first = next((str(v[k]) for k in ("nazwa", "name", "partycja", "partition", "plik", "serial",
                                                      "msg", "narzędzie", "package") if k in v), "")
                    label = f"{i}  {first}".strip()
                it = QTreeWidgetItem(parent, [label, "" if isinstance(v, (dict, list)) else self._fmt(v)])
                if isinstance(v, (dict, list)):
                    self._add(it, v)
        else:
            QTreeWidgetItem(parent, ["", self._fmt(data)])

    @staticmethod
    def _fmt(v: Any) -> str:
        s = str(v)
        return s if len(s) < 500 else s[:500] + "…"


class Toast(QFrame):
    """Nieblokujące powiadomienie w prawym dolnym rogu okna."""

    def __init__(self, parent: QWidget, title: str, message: str, level: str = "info", msec: int = 4500):
        super().__init__(parent)
        self.setObjectName("toast")
        self.setProperty("level", level)
        lay = QVBoxLayout(self)
        t = QLabel(f"<b>{title}</b>")
        m = QLabel(message)
        m.setWordWrap(True)
        lay.addWidget(t)
        lay.addWidget(m)
        self.setFixedWidth(340)
        self.adjustSize()
        self.style().unpolish(self)
        self.style().polish(self)
        QTimer.singleShot(msec, self.deleteLater)
