"""Build a stand-alone Sibyl Suite folder for this operating system with PyInstaller.

    python tools/build.py            -> dist/SibylSuite/ (SibylSuite.exe on Windows, SibylSuite on Linux)

Run it on Windows to get the Windows build and on Linux to get the Linux build; PyInstaller cannot cross-compile.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller>=6"])
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    icon = build / ("sibyl.ico" if os.name == "nt" else "sibyl.png")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    subprocess.check_call([sys.executable, "-m", "sibyl", "--export-icon", str(icon)], cwd=ROOT, env=env)
    sep = ";" if os.name == "nt" else ":"
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--name", "SibylSuite",
           "--icon", str(icon), "--add-data", f"{ROOT / 'sibyl' / 'data'}{sep}sibyl/data",
           "--collect-submodules", "sibyl", "--collect-data", "imageio_ffmpeg", "--collect-binaries", "imageio_ffmpeg",
           "--hidden-import", "keyring.backends", str(ROOT / "tools" / "entry.py")]
    subprocess.check_call(cmd, cwd=ROOT)
    print(f"\nBuilt {ROOT / 'dist' / 'SibylSuite'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
