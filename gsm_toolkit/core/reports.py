"""Eksport raportów: JSON, HTML oraz PDF (opcjonalnie, przez Qt QTextDocument)."""
from __future__ import annotations

import html
import json
import platform
import time
from pathlib import Path
from typing import Any

from gsm_toolkit import APP_NAME, __version__
from gsm_toolkit.core import paths

CSS = """body{font-family:'Segoe UI',Ubuntu,sans-serif;margin:24px;color:#1d2330}
h1{color:#2563eb;margin-bottom:0}h2{border-bottom:2px solid #e5e7eb;padding-bottom:4px;margin-top:28px}
table{border-collapse:collapse;width:100%;margin:8px 0}td,th{border:1px solid #e5e7eb;padding:4px 8px;text-align:left;
vertical-align:top;font-size:12px}th{background:#f3f4f6}.meta{color:#6b7280;font-size:12px}
.ok{color:#15803d}.warn{color:#b45309}.err{color:#b91c1c}pre{background:#f8fafc;padding:8px;font-size:11px;white-space:pre-wrap}"""


def _render_value(v: Any) -> str:
    if isinstance(v, dict):
        return _render_table(v)
    if isinstance(v, list):
        if v and all(isinstance(x, dict) for x in v):
            keys = list(dict.fromkeys(k for x in v for k in x))
            head = "".join(f"<th>{html.escape(str(k))}</th>" for k in keys)
            rows = "".join("<tr>" + "".join(f"<td>{_render_value(x.get(k, ''))}</td>" for k in keys) + "</tr>" for x in v)
            return f"<table><tr>{head}</tr>{rows}</table>"
        return "<br>".join(html.escape(str(x)) for x in v)
    s = str(v)
    return f"<pre>{html.escape(s)}</pre>" if "\n" in s else html.escape(s)


def _render_table(d: dict) -> str:
    rows = "".join(f"<tr><th>{html.escape(str(k))}</th><td>{_render_value(v)}</td></tr>" for k, v in d.items())
    return f"<table>{rows}</table>"


class Report:
    def __init__(self, title: str, kind: str = "diagnostyka"):
        self.title = title
        self.kind = kind
        self.created = time.time()
        self.sections: list[tuple[str, Any]] = []
        self.meta = {"aplikacja": f"{APP_NAME} {__version__}", "system": platform.platform(),
                     "utworzono": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.created))}

    def add(self, heading: str, content: Any) -> "Report":
        self.sections.append((heading, content))
        return self

    def to_dict(self) -> dict:
        return {"title": self.title, "kind": self.kind, "meta": self.meta,
                "sections": [{"heading": h, "content": c} for h, c in self.sections]}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False, default=str)

    def to_html(self) -> str:
        body = "".join(f"<h2>{html.escape(h)}</h2>{_render_value(c)}" for h, c in self.sections)
        meta = " · ".join(f"{k}: {html.escape(str(v))}" for k, v in self.meta.items())
        return (f"<!DOCTYPE html><html lang='pl'><head><meta charset='utf-8'><title>{html.escape(self.title)}</title>"
                f"<style>{CSS}</style></head><body><h1>{html.escape(self.title)}</h1><p class='meta'>{meta}</p>{body}</body></html>")

    def save(self, fmt: str = "html", path: Path | None = None) -> Path:
        fmt = fmt.lower()
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.created))
        path = Path(path) if path else paths.report_dir() / f"{self.kind}_{stamp}.{fmt}"
        if fmt == "json":
            path.write_text(self.to_json(), encoding="utf-8")
        elif fmt == "html":
            path.write_text(self.to_html(), encoding="utf-8")
        elif fmt == "pdf":
            save_pdf(self.to_html(), path)
        else:
            raise ValueError(f"Nieobsługiwany format raportu: {fmt}")
        return path


def save_pdf(html_text: str, path: Path) -> None:
    """PDF przez QtGui (działa także w trybie offscreen). Wymaga PySide6."""
    try:
        from PySide6.QtCore import QMarginsF
        from PySide6.QtGui import QGuiApplication, QPageLayout, QPageSize, QPdfWriter, QTextDocument
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("Eksport PDF wymaga PySide6") from e
    if QGuiApplication.instance() is None:
        raise RuntimeError("Eksport PDF wymaga uruchomionej aplikacji Qt")
    writer = QPdfWriter(str(path))
    writer.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, QMarginsF(12, 12, 12, 12)))
    doc = QTextDocument()
    doc.setHtml(html_text)
    doc.print_(writer)


def full_repair_report(device: dict, diagnostics: list[dict], operations: list[dict], notes: str = "") -> Report:
    """Pełny raport naprawy: urządzenie, diagnostyka, operacje i notatki technika."""
    r = Report(f"Raport naprawy — {device.get('manufacturer', '')} {device.get('model', '')}".strip(), "naprawa")
    r.add("Urządzenie", device)
    r.add("Wyniki diagnostyki", diagnostics or ["(brak)"])
    r.add("Historia operacji", operations or ["(brak)"])
    if notes:
        r.add("Notatki technika", notes)
    return r
