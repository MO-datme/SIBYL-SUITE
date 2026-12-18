"""Gilded Orrery core: the package's nine tests (tests/core.test.js), ported with the same expected values."""
import unittest
from datetime import datetime, timezone

from tests import helpers  # noqa: F401  (sets SIBYL_HOME before imports)

from sibyl.orrery import core as C  # noqa: E402


def ms(iso: str) -> float:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(timezone.utc).timestamp() * 1000


SKY = C.compute_sky(ms("2026-12-18T12:35:00Z"))


class OrreryCore(unittest.TestCase):
    def test_returns_all_ten_bodies(self):
        for k in ("sun", "moon", "mercury", "venus", "earth", "mars", "jupiter", "saturn", "uranus", "neptune"):
            self.assertIn(k, SKY.bodies)

    def test_known_placements_2026_12_18(self):
        b = SKY.bodies
        self.assertEqual(b["sun"]["sign"].name, "Sagittarius")
        self.assertEqual(b["moon"]["sign"].name, "Aries")
        self.assertEqual(b["jupiter"]["sign"].name, "Leo")
        self.assertEqual(b["uranus"]["sign"].name, "Gemini")
        self.assertEqual(b["moon"]["phase"], "First quarter")
        self.assertTrue(b["jupiter"]["retrograde"] and b["uranus"]["retrograde"])

    def test_retrograde_detection(self):
        self.assertTrue(C.compute_sky(ms("2024-04-10T00:00:00Z")).bodies["mercury"]["retrograde"])
        self.assertFalse(C.compute_sky(ms("2024-05-10T00:00:00Z")).bodies["mercury"]["retrograde"])

    def test_full_moon_2024_08_19(self):
        m = C.compute_sky(ms("2024-08-19T18:26:00Z")).bodies["moon"]
        self.assertEqual(m["phase"], "Full moon")
        self.assertGreater(m["illumination"], 0.99)

    def test_earth_sun_distance_perihelion_aphelion(self):
        self.assertLess(abs(C.compute_sky(ms("2025-01-04T00:00:00Z")).bodies["sun"]["distanceFromEarthAU"] - 0.983), 0.002)
        self.assertLess(abs(C.compute_sky(ms("2025-07-04T00:00:00Z")).bodies["sun"]["distanceFromEarthAU"] - 1.017), 0.002)

    def test_layout_inside_container(self):
        for view in ("whole", "inner"):
            L = C.layout_orrery(SKY, view, 900)
            for i in L.items:
                self.assertTrue(0 < i.x < 900 and 0 < i.y < 900, f"{view} {i.key}")
            self.assertEqual(L.items[0].key, "sun")
        inner = {i.key for i in C.layout_orrery(SKY, "inner").items}
        self.assertEqual(inner, {"sun", "mercury", "venus", "earth", "moon", "mars"})

    def test_layout_scales_with_container(self):
        a, b = C.layout_orrery(SKY, container_px=900), C.layout_orrery(SKY, container_px=450)
        ja = next(i for i in a.items if i.key == "jupiter")
        jb = next(i for i in b.items if i.key == "jupiter")
        self.assertAlmostEqual(jb.x, ja.x / 2, places=6)
        self.assertAlmostEqual(jb.size_px, ja.size_px / 2, places=6)

    def test_horoscope_shape_and_reading(self):
        h = C.horoscope(SKY, 8)
        self.assertTrue(h.sun["line"] and h.moon["lore"] and h.retro_line and h.disclaimer)
        self.assertLessEqual(len(h.top_aspects), 5)
        self.assertEqual([a.orb for a in h.top_aspects], sorted(a.orb for a in h.top_aspects))
        self.assertEqual(len(h.reading), 3)
        self.assertEqual(len(C.horoscope(SKY, None).reading), 0)
        # the package's reference screenshot (18 Dec 2026, evening in Sydney) leads with Sun trine Jupiter
        self.assertEqual(h.top_aspects[0].title, "Sun trine Jupiter")

    def test_info_rows_for_every_body(self):
        for k in C.BODIES:
            self.assertGreaterEqual(len(C.info_rows(SKY, k)), 3, k)
        self.assertEqual(C.info_rows(SKY, "jupiter")[3][1], "Leo (retrograde)")


if __name__ == "__main__":
    unittest.main()
