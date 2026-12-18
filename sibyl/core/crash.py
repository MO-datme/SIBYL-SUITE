"""Startup error reporting for windowless starts.

pythonw.exe (the Windows launcher) and the frozen build have no console, so sys.stderr is None and a failed
start would vanish without a trace. When that is the case, output goes to the launcher log, hard crashes are
written there by faulthandler, and an error that stops the app is shown in a native message box. The box uses
the Win32 API rather than Qt, because a broken Qt install is one of the things it has to report.

Kept free of Qt imports so it works when PySide6 itself fails to load.
"""
from __future__ import annotations

import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

from sibyl import APP_ID, APP_NAME, VERSION


def log_path() -> Path:
    """The launcher log: the same file the Windows and Linux launchers write to."""
    override = os.environ.get("SIBYL_HOME")
    if override:
        root = Path(override)
    elif sys.platform.startswith("win"):
        root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / APP_ID
    else:
        root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / APP_ID
    return root / "launcher-log.txt"


def windowless() -> bool:
    return sys.stderr is None or sys.stdout is None


def _attach_log() -> Path | None:
    """Send stdout and stderr to the log when there is no console. Returns the log path if attached."""
    path = log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        stream = open(path, "a", encoding="utf-8", errors="replace", buffering=1)
    except OSError:
        return None
    stream.write(f"=== {datetime.now():%Y-%m-%d %H:%M:%S} {APP_NAME} {VERSION} starting "
                 f"(python {sys.version.split()[0]}, {sys.executable})\n")
    sys.stdout = sys.stdout or stream
    sys.stderr = sys.stderr or stream
    try:
        import faulthandler
        faulthandler.enable(file=stream)
    except Exception:
        pass
    return path


def error_message(exc: BaseException, log: Path | None) -> str:
    last = traceback.format_exception_only(type(exc), exc)[-1].strip()
    hint = ""
    if isinstance(exc, ImportError):
        launcher = "Start Sibyl Suite (Windows).bat" if sys.platform.startswith("win") else "start-sibyl-linux.sh"
        hint = (f"\n\nA component is missing or damaged. Close this and run {launcher} again. If that does not "
                "help, delete the venv folder next to the log so the launcher reinstalls everything.")
    where = f"\n\nThe full details are in:\n{log}" if log else ""
    return f"{APP_NAME} could not start.\n\n{last}{hint}{where}"


def show_error(text: str) -> None:
    """A native error box on Windows; elsewhere stderr (the Linux launcher logs it and shows a dialog)."""
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, 0x10 | 0x40000)  # MB_ICONERROR | MB_TOPMOST
            return
        except Exception:
            pass
    if sys.stderr is not None:
        print(text, file=sys.stderr)


def run_guarded(entry) -> int:
    """Run entry() and report an error that stops it, so a windowless start never fails silently."""
    log = _attach_log() if windowless() else None
    try:
        return entry()
    except (SystemExit, KeyboardInterrupt):
        raise
    except BaseException as exc:  # noqa: BLE001 - anything that stops the app should be reported
        traceback.print_exc()
        if log is not None:
            show_error(error_message(exc, log))
        return 1
