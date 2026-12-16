"""Opens every workspace in a real (offscreen) window and exercises the main controls."""
import unittest

from tests import helpers  # noqa: F401


class Gui(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])
        from sibyl.core import theme
        theme.apply(cls.app)

    def test_every_workspace_opens(self):
        from PySide6.QtWidgets import QLabel

        from sibyl.shell import registry
        from sibyl.core.store import Settings
        from sibyl.shell.window import MainWindow
        Settings("suite").set("welcome_seen", True)
        w = MainWindow()
        w.show()
        for ws in registry.WORKSPACES:
            w.open_workspace(ws.key)
            self.app.processEvents()
            inst = w.instances[ws.key]
            errors = [l.text() for l in inst.findChildren(QLabel) if "could not start" in l.text()]
            self.assertFalse(errors, f"{ws.key} failed to start")
            self.assertEqual(type(inst).__name__, ws.cls)
        entries = w.palette_entries()
        self.assertTrue(len(entries) > 30)
        for ws in registry.WORKSPACES:  # every palette command must resolve on its workspace
            inst = w.instances[ws.key]
            for name, spec in getattr(type(inst), "COMMANDS", []):
                if spec.startswith("tab:"):
                    self.assertLess(int(spec[4:]), inst.tabs.count(), name)
                    continue
                target = inst
                for part in spec.partition(":")[0].split("."):
                    target = getattr(target, part)
                self.assertTrue(callable(target), name)
        w.close()

    def test_passphrase_and_typing_interactions(self):
        from sibyl.keys.page import KeysWorkspace
        from sibyl.typing_trainer.page import TypingWorkspace
        k = KeysWorkspace()
        k.mode.set_value("signature")
        k._mode_changed("signature")
        before = k.current
        k.reroll("w3")
        self.assertNotEqual(before, k.current)
        t = TypingWorkspace()
        target = t.drill.target
        for ch in target:
            t.on_type(ch)
        self.assertNotEqual(t.drill.target, target)  # a finished lesson starts the next one
        t.set_mode("keyfall")
        t._tick()
        t.set_mode("progress")

    def test_theme_switch(self):
        from sibyl.core import theme
        for mode in ("light", "dark"):
            for accent in theme.ACCENTS:
                t = theme.apply(self.app, mode, accent)
                self.assertEqual(t.mode, mode)


if __name__ == "__main__":
    unittest.main()
