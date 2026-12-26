"""Punkt wejścia aplikacji GUI."""
from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="gsm-toolkit", description="GSM Toolkit — serwis telefonów")
    ap.add_argument("--smoke", action="store_true", help="test dymny: otwórz okno, przejdź strony, zamknij")
    ap.add_argument("--lang", choices=["pl", "en"], help="język interfejsu")
    ap.add_argument("--version", action="store_true")
    args = ap.parse_args(argv)

    from gsm_toolkit import APP_ID, APP_NAME, __version__
    if args.version:
        print(f"{APP_NAME} {__version__}")
        return 0

    from PySide6.QtWidgets import QApplication

    from gsm_toolkit import actions as reg
    from gsm_toolkit.core.config import get_config
    from gsm_toolkit.core.i18n import set_language
    from gsm_toolkit.core.logging_setup import get_logger, setup_logging
    from gsm_toolkit.core.plugins import PluginRegistry
    from gsm_toolkit.core.users import UserManager

    cfg = get_config()
    setup_logging(str(cfg.get("log_level", "INFO") or "INFO"))
    log = get_logger("app")
    set_language(args.lang or cfg.get("language", "pl"))
    try:
        if UserManager().ensure_default_admin():
            log.warning("Utworzono domyślne konto admin/admin123 — zmień hasło w sekcji System i administracja.")
    except Exception as e:  # noqa: BLE001
        log.error("Konta użytkowników: %s", e)
    registry = PluginRegistry()
    registry.discover()
    reg.set_plugin_actions(registry.actions)

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APP_ID)

    from gsm_toolkit.gui.main_window import MainWindow
    win = MainWindow()
    win.show()

    if args.smoke:
        from PySide6.QtCore import QTimer
        from gsm_toolkit.core.notifications import bus

        def walk():
            for i in range(win.nav.count()):
                win.nav.setCurrentRow(i)
                page = win.stack.currentWidget()
                lst = getattr(page, "list", None)
                if lst is not None:
                    for r in range(lst.count()):
                        lst.setCurrentRow(r)
                app.processEvents()
            win.theme_box.setCurrentIndex(1)
            win.theme_box.setCurrentIndex(0)
            bus.notify("Smoke", "test powiadomienia", "success")
            QTimer.singleShot(300, win.close)
            QTimer.singleShot(600, app.quit)

        QTimer.singleShot(300, walk)
        app.exec()
        print(f"SMOKE OK: stron={win.stack.count()} akcji={len(reg.all_actions())}")
        return 0
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
