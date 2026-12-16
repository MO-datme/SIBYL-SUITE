"""Run a function on Qt's thread pool and deliver the result on the GUI thread."""
from __future__ import annotations

import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(object)


class Task(QRunnable):
    def __init__(self, fn: Callable[[], Any]):
        super().__init__()
        self.fn = fn
        self.signals = _Signals()
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            result = self.fn()
        except Exception as exc:  # delivered to the GUI, never swallowed
            exc.trace = traceback.format_exc()
            try:
                self.signals.failed.emit(exc)
            except RuntimeError:
                pass
            return
        try:
            self.signals.done.emit(result)
        except RuntimeError:
            pass  # receiver was destroyed while the task ran


_live: set = set()


def run_async(fn: Callable[[], Any], on_done: Callable[[Any], None] | None = None,
              on_error: Callable[[Exception], None] | None = None, pool: QThreadPool | None = None) -> Task:
    task = Task(fn)
    sig = task.signals
    _live.add(sig)
    def finish(_=None):
        _live.discard(sig)
    if on_done:
        sig.done.connect(on_done)
    if on_error:
        sig.failed.connect(on_error)
    sig.done.connect(finish)
    sig.failed.connect(finish)
    (pool or QThreadPool.globalInstance()).start(task)
    return task
