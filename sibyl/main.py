"""Entry point: python -m sibyl [--workspace NAME] [--offline] [--version]"""
from __future__ import annotations

import argparse
import os
import sys


def main(argv: list[str] | None = None) -> int:
    from sibyl import APP_NAME, APP_ID, ORG, VERSION
    from sibyl.shell import registry
    parser = argparse.ArgumentParser(prog="sibyl", description=f"{APP_NAME} {VERSION}")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {VERSION}")
    parser.add_argument("--workspace", choices=[w.key for w in registry.WORKSPACES], help="open this workspace first")
    parser.add_argument("--offline", action="store_true", help="never use the network")
    parser.add_argument("--screenshot", metavar="PNG", help=argparse.SUPPRESS)
    parser.add_argument("--export-icon", metavar="PNG", help="write the app icon as a PNG and exit")
    args = parser.parse_args(argv)
    if args.offline:
        os.environ["SIBYL_OFFLINE"] = "1"

    from PySide6.QtCore import QCoreApplication, Qt, QTimer
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    QCoreApplication.setOrganizationName(ORG)
    QCoreApplication.setApplicationName(APP_ID)
    QCoreApplication.setApplicationVersion(VERSION)
    app = QApplication(sys.argv[:1])
    QGuiApplication.setDesktopFileName("sibyl-suite")
    app.setApplicationDisplayName(APP_NAME)

    if args.export_icon:
        from sibyl.core.icons import app_icon
        return 0 if app_icon().pixmap(256, 256).save(args.export_icon) else 1

    if sys.platform.startswith("win"):
        try:  # own taskbar icon instead of Python's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Sibyl.Suite")
        except Exception:
            pass

    from sibyl.core import theme
    from sibyl.shell.settings_page import appearance
    theme.apply(app, appearance.get("mode"), appearance.get("accent"))

    from sibyl.shell.window import MainWindow
    win = MainWindow(start=args.workspace)
    win.show()
    if args.screenshot:
        def shoot():
            win.grab().save(args.screenshot)
            win.close()
        QTimer.singleShot(2500, shoot)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
