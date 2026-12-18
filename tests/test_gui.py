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

    def test_orrery_interactions(self):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtTest import QTest

        from sibyl.orrery.page import OrreryWorkspace
        o = OrreryWorkspace()
        o.resize(1400, 1000)
        o.show()
        self.app.processEvents()
        self.assertTrue(o.orrery.sky.bodies["sun"]["sign"].name)
        # clicking a planet selects it in the orrery, the panel and the list
        it = next(i for i in o.orrery.layout_.items if i.key == "mars")
        pos = (o.orrery._origin() + QPointF(it.x, it.y)).toPoint()
        QTest.mouseClick(o.orrery, Qt.LeftButton, pos=pos)
        self.assertEqual(o.orrery.selected, "mars")
        self.assertTrue(o.rows["mars"].isChecked())
        self.assertEqual(o.sel_name.text(), "Mars")
        o.set_view("inner")
        self.app.processEvents()
        o.orrery.repaint()
        self.assertEqual({i.key for i in o.orrery.layout_.items}, {"sun", "mercury", "venus", "earth", "moon", "mars"})
        o.set_rate("30")
        o._last_tick -= 1.0
        o._tick()
        self.assertGreater(o.offset_days, 20)
        self.assertIn("RUNNING", o.live.text())
        o.slider.setValue(-400)
        self.assertEqual((o.offset_days, o.rate), (-400.0, 0.0))
        o.go_live()
        self.assertIn("LIVE", o.live.text())
        o.sign_box.setCurrentIndex(9)  # Sagittarius
        self.assertEqual(o.state.get("my_sign"), 8)
        self.assertGreaterEqual(o.reading.count(), 2)
        o.shutdown()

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


    def test_tarot_and_rune_draws_animate_then_show_the_reading(self):
        from sibyl.home import widgets
        from sibyl.home.page import HomeWorkspace
        now = [100.0]
        real = widgets.clock
        widgets.clock = lambda: now[0]
        try:
            home = HomeWorkspace()
            home.resize(1200, 1400)
            home.show()
            self.app.processEvents()
            home.draw_tarot()
            home.cast_runes()
            self.assertTrue(all(c._reveal.active for c in home.tarot_widgets + home.stones))
            self.assertEqual(home.tarot_text[0].text(), "")
            for step in range(60):  # 3 s in 50 ms steps, painting every frame
                now[0] += 0.05
                for c in home.tarot_widgets + home.stones:
                    c._reveal._tick()
                    c.grab()
            self.assertFalse(any(c._reveal.active for c in home.tarot_widgets + home.stones))
            self.assertTrue(all(lab.text() for lab in home.tarot_text))
            self.assertIn("Past:", home.rune_text.text())
            home._show_runes([3, 5, 7])  # a draw saved by 1.0.3 (bare indexes) still shows
            self.assertIn("Past:", home.rune_text.text())
            home.set_tarot_deck("oswald-wirth")
            self.assertTrue(all(c.deck == "oswald-wirth" for c in home.tarot_widgets))
            self.assertTrue(all(c.card["suit"] == "Major" for c in home.tarot_widgets))
            home.set_tarot_deck("rider-waite-smith")
        finally:
            widgets.clock = real

if __name__ == "__main__":
    unittest.main()
