"""Główne okno: pasek boczny, panel urządzenia, konsola logów, postęp, powiadomienia."""
from __future__ import annotations

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDockWidget, QFrame, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
                               QStackedWidget, QToolBar, QVBoxLayout, QWidget)

from gsm_toolkit import APP_NAME, __version__
from gsm_toolkit import actions as reg
from gsm_toolkit.core.config import get_config
from gsm_toolkit.core.database import get_db
from gsm_toolkit.core.i18n import tr
from gsm_toolkit.core.logging_setup import add_listener, get_logger, remove_listener
from gsm_toolkit.core.notifications import bus
from gsm_toolkit.gui.pages import DashboardPage, SectionPage
from gsm_toolkit.gui.theme import stylesheet
from gsm_toolkit.gui.widgets import Toast
from gsm_toolkit.gui.worker import ActionWorker, FuncWorker, to_jsonable

log = get_logger("gui")
oplog = get_logger("op")


class _Bridge(QObject):
    """Przenosi zdarzenia z dowolnego wątku do wątku GUI (połączenie kolejkowane)."""
    log_line = Signal(str, str)
    notification = Signal(str, str, str)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = get_config()
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(1320, 840)
        self.devices: list[dict] = []
        self.worker: ActionWorker | None = None
        self.worker_page: SectionPage | None = None
        self.detect_worker: FuncWorker | None = None
        self._toasts: list[Toast] = []

        self.bridge = _Bridge()
        self.bridge.log_line.connect(self._append_log)
        self.bridge.notification.connect(self._show_toast)
        self._listener = lambda lvl, msg: self.bridge.log_line.emit(lvl, msg)
        add_listener(self._listener)
        self._notif = lambda n: self.bridge.notification.emit(n.title, n.message, n.level)
        bus.subscribe(self._notif)

        self._build_ui()
        self.apply_theme()
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.refresh_devices)
        self.poll.start(int(self.cfg.get("device_poll_interval_ms", 3000) or 3000))
        QTimer.singleShot(200, self.refresh_devices)
        log.info("Uruchomiono %s %s", APP_NAME, __version__)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("central")
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(64 if self.cfg.get("sidebar_compact") else 264)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(12, 16, 12, 12)
        brand = QLabel("📶 GSM Toolkit")
        brand.setObjectName("brand")
        sub = QLabel(tr("Serwis telefonów · v{v}").format(v=__version__))
        sub.setObjectName("brandSub")
        sl.addWidget(brand)
        sl.addWidget(sub)
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.nav.setTextElideMode(Qt.ElideRight)
        self.nav.addItem(QListWidgetItem("🏠  " + tr("Pulpit")))
        for sid, name, _cat, icon in reg.SECTIONS:
            it = QListWidgetItem(f"{icon}  {tr(name)}")
            it.setData(Qt.UserRole, sid)
            self.nav.addItem(it)
        sl.addWidget(self.nav, 1)
        root.addWidget(side)

        body = QVBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self._device_panel())
        self.stack = QStackedWidget()
        self.dashboard = DashboardPage()
        self.stack.addWidget(self.dashboard)
        self.pages: dict[str, SectionPage] = {}
        for sid, *_ in reg.SECTIONS:
            p = SectionPage(sid)
            p.run_requested.connect(lambda a, params, page=p: self.run_action(page, a, params))
            p.cancel_requested.connect(self.cancel_action)
            self.pages[sid] = p
            self.stack.addWidget(p)
        body.addWidget(self.stack, 1)
        bw = QWidget()
        bw.setLayout(body)
        root.addWidget(bw, 1)
        self.setCentralWidget(central)
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)

        # konsola logów
        self.console = _Console()
        self.console.setObjectName("console")
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(5000)
        dock = QDockWidget(tr("Konsola"), self)
        dock.setObjectName("consoleDock")
        dock.setWidget(self.console)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable)
        self.addDockWidget(Qt.BottomDockWidgetArea, dock)
        QTimer.singleShot(0, lambda: self.resizeDocks([dock], [150], Qt.Vertical))

        # pasek narzędzi
        tb = QToolBar(tr("Opcje"))
        tb.setObjectName("mainToolbar")
        tb.setMovable(False)
        self.addToolBar(Qt.TopToolBarArea, tb)
        self.dry_cb = QCheckBox(tr("Dry-run (symulacja)"))
        self.dry_cb.setChecked(bool(self.cfg.get("dry_run", True)))
        self.dry_cb.toggled.connect(lambda v: self.cfg.set("dry_run", v))
        self.backup_cb = QCheckBox(tr("Auto-kopia przed zapisem"))
        self.backup_cb.setChecked(bool(self.cfg.get("auto_backup", True)))
        self.backup_cb.toggled.connect(lambda v: self.cfg.set("auto_backup", v))
        self.theme_box = QComboBox()
        self.theme_box.addItem(tr("Ciemny"), "dark")
        self.theme_box.addItem(tr("Jasny"), "light")
        self.theme_box.setCurrentIndex(max(0, self.theme_box.findData(self.cfg.get("theme", "dark"))))
        self.theme_box.currentIndexChanged.connect(self._theme_changed)
        self.lang_box = QComboBox()
        self.lang_box.addItem("Polski", "pl")
        self.lang_box.addItem("English", "en")
        self.lang_box.setCurrentIndex(max(0, self.lang_box.findData(self.cfg.get("language", "pl"))))
        self.lang_box.currentIndexChanged.connect(self._lang_changed)
        for w in (self.dry_cb, self.backup_cb):
            tb.addWidget(w)
            tb.addSeparator()
        tb.addWidget(QLabel(tr("Motyw:") + " "))
        tb.addWidget(self.theme_box)
        tb.addSeparator()
        tb.addWidget(QLabel(tr("Język:") + " "))
        tb.addWidget(self.lang_box)
        clear = QAction(tr("Wyczyść konsolę"), self)
        clear.setShortcut(QKeySequence("Ctrl+L"))
        clear.triggered.connect(self.console.clear)
        tb.addSeparator()
        tb.addAction(clear)

        # pasek stanu
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(280)
        self.progress.setTextVisible(True)
        self.progress.setValue(0)
        self.state_lbl = QLabel(tr("Gotowy"))
        self.statusBar().addWidget(self.state_lbl, 1)
        self.statusBar().addPermanentWidget(self.progress)

    def _device_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("devicePanel")
        lay = QHBoxLayout(panel)
        lay.setContentsMargins(16, 8, 16, 8)
        lay.addWidget(QLabel("📱 " + tr("Urządzenie:")))
        self.dev_box = QComboBox()
        self.dev_box.setMinimumWidth(380)
        self.dev_box.currentIndexChanged.connect(self._device_selected)
        lay.addWidget(self.dev_box)
        btn = QPushButton(tr("Odśwież"))
        btn.clicked.connect(self.refresh_devices)
        lay.addWidget(btn)
        self.auto_cb = QCheckBox(tr("Auto-wykrywanie"))
        self.auto_cb.setChecked(True)
        self.auto_cb.toggled.connect(lambda v: self.poll.start() if v else self.poll.stop())
        lay.addWidget(self.auto_cb)
        self.mode_lbl = QLabel()
        self.mode_lbl.setObjectName("badge")
        lay.addWidget(self.mode_lbl)
        lay.addStretch(1)
        self.user_lbl = QLabel("👤 " + str(self.cfg.get("active_user", "") or "admin"))
        self.user_lbl.setObjectName("muted")
        lay.addWidget(self.user_lbl)
        self._update_device_label()
        return panel

    # ------------------------------------------------------------- motyw/język
    def apply_theme(self) -> None:
        self.setStyleSheet(stylesheet(self.cfg.get("theme", "dark"), int(self.cfg.get("font_size", 10) or 10)))

    def _theme_changed(self) -> None:
        self.cfg.set("theme", self.theme_box.currentData())
        self.apply_theme()

    def _lang_changed(self) -> None:
        self.cfg.set("language", self.lang_box.currentData())
        bus.notify(tr("Język"), tr("Zmiana języka zostanie zastosowana po ponownym uruchomieniu."), "info")

    # ------------------------------------------------------------- urządzenia
    def refresh_devices(self) -> None:
        if self.detect_worker is not None and self.detect_worker.isRunning():
            return      # poprzednie wykrywanie jeszcze trwa — nie nakładamy wywołań
        from gsm_toolkit.protocols.modes import detect_all
        self.detect_worker = FuncWorker(detect_all, self)
        self.detect_worker.done.connect(self._devices_detected)
        self.detect_worker.failed.connect(lambda m: log.warning("Wykrywanie: %s", m))
        self.detect_worker.start()

    def _devices_detected(self, result) -> None:
        devs, errors = result
        new = [d.to_dict() for d in devs]
        for e in errors or []:
            log.debug("Wykrywanie: %s", e)
        if [d.get("serial") for d in new] == [d.get("serial") for d in self.devices] and \
                [d.get("mode") for d in new] == [d.get("mode") for d in self.devices]:
            return
        prev_serial = self.current_device().get("serial")
        self.devices = new
        self.dev_box.blockSignals(True)
        self.dev_box.clear()
        if not devs:
            self.dev_box.addItem(tr("— brak urządzeń —"), None)
        for d in devs:
            self.dev_box.addItem(d.label, d.serial)
        idx = self.dev_box.findData(prev_serial) if prev_serial else 0
        self.dev_box.setCurrentIndex(max(0, idx))
        self.dev_box.blockSignals(False)
        self._update_device_label()
        for d in new:
            try:
                get_db().record_device(d.get("serial") or d.get("usb_id") or "?", model=d.get("model") or "",
                                       mode=d.get("mode") or "", chipset=d.get("platform") or "", info=d)
            except Exception as e:  # noqa: BLE001
                log.warning("Zapis urządzenia do bazy: %s", e)
        if new:
            bus.notify(tr("Urządzenia"), tr("Wykryto: {n}").format(n=len(new)), "info")

    def current_device(self) -> dict:
        i = self.dev_box.currentIndex() if hasattr(self, "dev_box") else -1
        return self.devices[i] if 0 <= i < len(self.devices) else {}

    def _device_selected(self) -> None:
        self._update_device_label()

    def _update_device_label(self) -> None:
        d = self.current_device()
        self.mode_lbl.setText(f" {d.get('mode', '')} · {d.get('transport', '')} " if d else " " + tr("offline") + " ")

    # ----------------------------------------------------------------- akcje
    def run_action(self, page: SectionPage, action, params: dict) -> None:
        if self.worker is not None and self.worker.isRunning():
            bus.notify(tr("Zajęte"), tr("Inna operacja jest w toku."), "warning")
            return
        dry = self.dry_cb.isChecked()
        confirmed = False
        if action.dangerous and not dry:
            if self.cfg.get("confirm_dangerous", True):
                ans = QMessageBox.warning(
                    self, tr("Potwierdzenie operacji"),
                    tr("Operacja „{t}” modyfikuje dane urządzenia lub plików.\n\nUrządzenie: {d}\n\n"
                       "Czy na pewno kontynuować?").format(t=tr(action.title),
                                                          d=self.current_device().get("serial") or tr("brak")),
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                confirmed = ans == QMessageBox.Yes
                if not confirmed:
                    oplog.info("Anulowano: %s", action.title)
                    return
            else:
                confirmed = True
        user = str(self.cfg.get("active_user", "") or "admin")
        self.worker = ActionWorker(action, params, self.current_device(), dry, confirmed,
                                   self.backup_cb.isChecked(), user, self)
        self.worker_page = page
        self.worker.log.connect(lambda s: oplog.info(s))
        self.worker.progress.connect(self._progress)
        self.worker.done.connect(self._action_done)
        self.worker.failed.connect(self._action_failed)
        page.set_running(True)
        page.result.clear_result()
        self.progress.setRange(0, 0)
        self.state_lbl.setText(tr("W toku: {t}").format(t=tr(action.title)))
        self.worker.start()

    def cancel_action(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.worker.cancel()
            oplog.info(tr("Żądanie anulowania…"))

    def _progress(self, done: int, total: int) -> None:
        if total <= 0:
            self.progress.setRange(0, 0)
            return
        scale = 1000
        self.progress.setRange(0, scale)
        self.progress.setValue(int(scale * min(done, total) / total))

    def _finish(self) -> None:
        if self.worker_page:
            self.worker_page.set_running(False)
        self.progress.setRange(0, 100)
        self.progress.setValue(100)
        self.state_lbl.setText(tr("Gotowy"))

    def _action_done(self, result, op) -> None:
        w = self.worker
        data = to_jsonable(result)
        if self.worker_page:
            self.worker_page.show_result(data if data is not None else tr("Zakończono (brak danych wynikowych)."))
        self._finish()
        try:
            get_db().log_operation(w.action.id, "ok", op.device_serial, op.user, op.dry_run,
                                   {"params": to_jsonable(w.ctx.params), "report": to_jsonable(op.report)})
        except Exception as e:  # noqa: BLE001
            log.warning("Zapis operacji: %s", e)
        bus.notify(tr("Zakończono"), tr(w.action.title) + (" [DRY-RUN]" if op.dry_run else ""), "success")

    def _action_failed(self, msg: str, tb: str) -> None:
        w = self.worker
        log.error("%s: %s", w.action.title if w else "?", msg)
        log.debug(tb)
        if self.worker_page:
            self.worker_page.show_result({"błąd": msg})
        self._finish()
        self.progress.setValue(0)
        try:
            if w:
                get_db().log_operation(w.action.id, "błąd", w.op.device_serial, w.op.user, w.op.dry_run,
                                       {"error": msg})
        except Exception:  # noqa: BLE001
            pass
        bus.notify(tr("Błąd operacji"), msg, "error")

    # ---------------------------------------------------------- powiadomienia
    def _append_log(self, level: str, msg: str) -> None:
        colors = {"WARNING": "#e0a030", "ERROR": "#e05555", "CRITICAL": "#ff4040"}
        if level in colors:
            self.console.appendHtml(f'<span style="color:{colors[level]}">{_esc(msg)}</span>')
        else:
            self.console.appendPlainText(msg)

    def _show_toast(self, title: str, message: str, level: str) -> None:
        t = Toast(self, title, message, level)
        self._toasts = [x for x in self._toasts if _alive(x)] + [t]
        t.destroyed.connect(lambda *_: QTimer.singleShot(0, self._layout_toasts))
        t.show()
        self._layout_toasts()

    def _layout_toasts(self) -> None:
        self._toasts = [x for x in self._toasts if _alive(x)][-4:]
        y = self.height() - 40
        for t in reversed(self._toasts):
            if not _alive(t):
                continue
            t.adjustSize()
            y -= t.height() + 8
            t.move(self.width() - t.width() - 20, y)
            t.raise_()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._layout_toasts()

    # ---------------------------------------------------------------- koniec
    def closeEvent(self, e) -> None:  # noqa: N802
        self.poll.stop()
        remove_listener(self._listener)
        bus.unsubscribe(self._notif)
        for w in (self.worker, self.detect_worker):
            if w is not None and w.isRunning():
                if hasattr(w, "cancel"):
                    w.cancel()
                w.wait(5000)
        super().closeEvent(e)


class _Console(QPlainTextEdit):
    def sizeHint(self):  # noqa: N802 - niska konsola domyślnie
        sh = super().sizeHint()
        sh.setHeight(130)
        return sh


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _alive(w) -> bool:
    try:
        w.isVisible()
        return True
    except RuntimeError:
        return False
