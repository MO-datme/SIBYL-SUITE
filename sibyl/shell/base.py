"""The contract between the shell and a workspace."""
from __future__ import annotations

from PySide6.QtWidgets import QWidget


class WorkspaceBase(QWidget):
    """Subclasses build their UI in __init__. The shell calls the hooks below.

    COMMANDS lists palette actions as (title, spec). A spec is a method name ("rescan"), a dotted path
    ("player.toggle"), a method with one string argument ("set_mode:password"), or "tab:N" to show tab N."""

    COMMANDS: list[tuple[str, str]] = []

    def __init__(self, shell=None):
        super().__init__()
        self.shell = shell

    def activated(self) -> None:
        """The workspace became visible."""

    def deactivated(self) -> None:
        """Another workspace was opened."""

    def run_command(self, spec: str) -> None:
        if spec.startswith("tab:"):
            self.tabs.setCurrentIndex(int(spec[4:]))
            return
        path, _, arg = spec.partition(":")
        target = self
        for part in path.split("."):
            target = getattr(target, part)
        target(arg) if arg else target()

    def can_close(self) -> bool:
        """Return False to keep the window open (for example, a conversion is running)."""
        return True

    def shutdown(self) -> None:
        """Stop background work and release devices."""
