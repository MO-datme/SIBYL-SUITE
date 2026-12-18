"""Screenshot a workspace without a display, for checking layout changes.

    QT_QPA_PLATFORM=offscreen SIBYL_HOME=/tmp/sibylhome SIBYL_OFFLINE=1 \
        python tools/dev/screenshot.py out.png [workspace] [delay_ms] [scroll_px] [WxH]

workspace: home, music, video, markets, forecast, keys, typing, settings (default home).
SIBYL_HOME keeps the test run's settings and databases away from your real ones.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QScrollArea  # noqa: E402

from sibyl.core import theme  # noqa: E402
from sibyl.core.store import Settings  # noqa: E402


def main():
    out = sys.argv[1]
    ws = sys.argv[2] if len(sys.argv) > 2 else "home"
    delay = int(sys.argv[3]) if len(sys.argv) > 3 else 2500
    scroll = int(sys.argv[4]) if len(sys.argv) > 4 else 0
    w, h = (int(v) for v in (sys.argv[5] if len(sys.argv) > 5 else "1400x1000").split("x"))
    app = QApplication([])
    theme.apply(app)
    Settings("suite").set("welcome_seen", True)
    from sibyl.shell.window import MainWindow
    win = MainWindow(start=ws)
    win.resize(w, h)
    win.show()

    def shoot():
        for area in win.findChildren(QScrollArea):
            if area.isVisible():
                area.verticalScrollBar().setValue(scroll)
        QTimer.singleShot(300, lambda: (win.grab().save(out), app.quit()))

    QTimer.singleShot(delay, shoot)
    app.exec()


if __name__ == "__main__":
    main()
