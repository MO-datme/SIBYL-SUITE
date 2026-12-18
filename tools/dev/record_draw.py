"""Record the Home tarot draw or rune cast animation as a GIF, without a display.

    QT_QPA_PLATFORM=offscreen SIBYL_HOME=/tmp/sibylhome SIBYL_OFFLINE=1 \\
        python tools/dev/record_draw.py out.gif [tarot|runes] [fps] [WxH] [scale]

The animation clock is stepped frame by frame, so every frame is exact however slow the machine is.
Uses the FFmpeg that Sibyl already finds (system or imageio-ffmpeg) to build the GIF.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication, QScrollArea  # noqa: E402

from sibyl.core import theme, tools  # noqa: E402
from sibyl.core.store import Settings  # noqa: E402
from sibyl.home import widgets  # noqa: E402


def main():
    out = Path(sys.argv[1])
    kind = sys.argv[2] if len(sys.argv) > 2 else "tarot"
    fps = int(sys.argv[3]) if len(sys.argv) > 3 else 30
    w, h = (int(v) for v in (sys.argv[4] if len(sys.argv) > 4 else "1400x1000").split("x"))
    now = [1000.0]
    widgets.clock = lambda: now[0]
    app = QApplication([])
    theme.apply(app)
    Settings("suite").set("welcome_seen", True)
    from sibyl.home.page import HomeWorkspace
    from sibyl.shell.window import MainWindow
    win = MainWindow(start="home")
    win.resize(w, h)
    win.show()
    for _ in range(30):
        app.processEvents()
    home = win.findChildren(HomeWorkspace)[0]
    items = home.tarot_widgets if kind == "tarot" else home.stones
    card = items[0].parentWidget()
    while card is not None and type(card).__name__ != "Card":
        card = card.parentWidget()
    for area in win.findChildren(QScrollArea):
        if area.isVisible():
            area.ensureWidgetVisible(card, 0, 0)
    for _ in range(10):
        app.processEvents()
    (home.draw_tarot if kind == "tarot" else home.cast_runes)()
    end = max(it._reveal.flip_at + it._reveal.flip for it in items) + 0.8
    tmp = Path(tempfile.mkdtemp())
    frames = []
    for n in range(int(end * fps) + 1):
        for _ in range(3):
            app.processEvents()
        for it in items:
            it._reveal._tick()
            it.repaint()
        frames.append(card.grab(QRect(0, 0, card.width(), card.height())).toImage())
        now[0] += 1 / fps
    # Every frame must be the same size for FFmpeg: pad to the largest (the card can grow when the text lands).
    fw = max(f.width() for f in frames)
    fh = max(f.height() for f in frames)
    if len({(f.width(), f.height()) for f in frames}) > 1:
        print("note: the card changed size during the animation (layout jump)", file=sys.stderr)
    bg = QColor(theme.tokens().bg)
    for n, f in enumerate(frames):
        canvas = QImage(fw, fh, QImage.Format_ARGB32)
        canvas.fill(bg)
        p = QPainter(canvas)
        p.drawImage(0, 0, f)
        p.end()
        canvas.save(str(tmp / f"f{n:04d}.png"))
    ff = tools.ffmpeg_path() or "ffmpeg"
    scale = sys.argv[5] if len(sys.argv) > 5 else "iw"
    pal = tmp / "palette.png"
    common = [str(ff), "-v", "error", "-y", "-framerate", str(fps), "-i", str(tmp / "f%04d.png")]
    subprocess.run(common + ["-vf", f"scale={scale}:-1:flags=lanczos,palettegen=max_colors=256:stats_mode=full",
                             str(pal)], check=True)
    subprocess.run(common + ["-i", str(pal), "-lavfi", f"scale={scale}:-1:flags=lanczos[v];[v][1:v]paletteuse=dither=sierra2_4a",
                             "-loop", "0", str(out)], check=True)
    shutil.rmtree(tmp, ignore_errors=True)
    print(out, len(frames), "frames")


if __name__ == "__main__":
    main()
