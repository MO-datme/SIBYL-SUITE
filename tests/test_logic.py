"""Logic tests that need no display."""
import json
import random
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from tests import helpers  # noqa: F401  (sets SIBYL_HOME before imports)


class Passphrase(unittest.TestCase):
    def test_signature_rules(self):
        from sibyl.keys import engine as e
        for _ in range(200):
            s = e.signature()
            self.assertEqual(e.letters(s.w1)[0], e.letters(s.w2)[0])
            self.assertNotIn(s.w3, (s.w1, s.w2))
            self.assertTrue(all(len(e.letters(w)) >= 4 for w in (s.w1, s.w2, s.w3)))
            self.assertRegex(s.digits + s.symbol, r"^\d{2}[!#$%&*+?@]$")

    def test_reroll_changes_only_that_part(self):
        from sibyl.keys import engine as e
        s = e.signature()
        for part in e.PARTS:
            r = e.reroll(s, part)
            self.assertNotEqual(getattr(r, part), getattr(s, part))
            self.assertEqual(e.letters(r.w1)[0], e.letters(r.w2)[0])

    def test_entropy_figures(self):
        from sibyl.keys import engine as e
        self.assertAlmostEqual(e.signature_bits(), 44.3, delta=0.5)
        text, bits = e.passphrase(5)
        self.assertEqual(len(text.split("-")), 5)
        self.assertAlmostEqual(bits, 5 * 12.925, delta=0.01)
        pw, bits = e.password(20)
        self.assertEqual(len(pw), 20)
        self.assertTrue(any(c.isdigit() for c in pw) and any(c.isupper() for c in pw))


class Typing(unittest.TestCase):
    def test_drill_requires_correction(self):
        from sibyl.typing_trainer.engine import Drill
        t = [0.0]
        d = Drill("ab", clock=lambda: t[0])
        self.assertEqual(d.type("x"), "error")
        self.assertEqual(d.pos, 0)
        t[0] = 1
        self.assertEqual(d.type("a"), "ok")
        t[0] = 2
        self.assertEqual(d.type("b"), "done")
        self.assertAlmostEqual(d.accuracy(), 2 / 3)

    def test_lessons_unlock(self):
        from sibyl.typing_trainer.engine import KeyStat, Lessons
        L = Lessons(2)
        self.assertEqual(L.letters, "fj")
        stats = {c: KeyStat(hits=30, misses=0, total_ms=30 * 200) for c in "fj"}
        self.assertTrue(L.ready_for_next(stats))
        stats["f"].misses = 10
        self.assertFalse(L.ready_for_next(stats))
        self.assertEqual(L.weakest(stats, 1), "f")

    def test_keyfall(self):
        from sibyl.typing_trainer.engine import Keyfall
        g = Keyfall(random.Random(1))
        g.tick(3)
        w = g.fallers[0].word
        for ch in w:
            g.type(ch)
        self.assertEqual(g.cleared, 1)
        for _ in range(400):
            g.tick(0.5)
        self.assertTrue(g.over)


class PlayOrder(unittest.TestCase):
    def test_shuffle_plays_all_before_repeat_and_never_twice(self):
        from sibyl.music.order import PlayOrder
        o = PlayOrder(random.Random(5))
        o.set_queue(list(range(10)), 0)
        o.shuffle = True
        o.repeat = "all"
        seen = [o.next(auto=True) for _ in range(9)]
        self.assertEqual(sorted(seen + [0]), list(range(10)))
        prev = seen[-1]
        for _ in range(50):
            n = o.next(auto=True)
            self.assertNotEqual(n, prev)
            prev = n

    def test_repeat_modes(self):
        from sibyl.music.order import PlayOrder
        o = PlayOrder()
        o.set_queue([1, 2, 3], 0)
        self.assertEqual([o.next(auto=True) for _ in range(3)], [2, 3, None])
        o.set_queue([1, 2, 3], 2)
        o.repeat = "all"
        self.assertEqual(o.next(auto=True), 1)
        o.repeat = "one"
        self.assertEqual(o.next(auto=True), 1)
        o.album_of = {1: "a", 2: "b", 3: "a"}
        o.repeat = "album"
        self.assertEqual(o.next(auto=True), 3)
        self.assertEqual(o.next(auto=True), 1)

    def test_previous_follows_history(self):
        from sibyl.music.order import PlayOrder
        o = PlayOrder(random.Random(2))
        o.set_queue([1, 2, 3, 4], 0)
        o.shuffle = True
        a = o.next()
        o.next()
        self.assertEqual(o.previous(), a)

    def test_move_keeps_current(self):
        from sibyl.music.order import PlayOrder
        o = PlayOrder()
        o.set_queue([1, 2, 3, 4], 1)
        o.move(3, 0)
        self.assertEqual(o.current, 2)


class MusicFiles(unittest.TestCase):
    def test_safe_names_and_targets(self):
        from sibyl.core.tools import safe_filename
        from sibyl.music.convert import target_name
        self.assertEqual(safe_filename('AC/DC: "Live"?'), "AC-DC- -Live--")
        self.assertEqual(safe_filename("CON"), "_CON")
        self.assertEqual(safe_filename(".."), "Untitled")
        t = {"album_artist": "", "artist": "Band", "album": "Album", "title": "Song", "track": 3, "disc": 0}
        self.assertEqual(target_name(t, Path("/a/x.flac"), Path("/a"), ".opus", "tags"),
                         Path("Band/Album/03 Song.opus"))

    def test_plan_refuses_destination_inside_source(self):
        from sibyl.music.convert import make_plan
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                make_plan(Path(d), Path(d) / "out")

    def test_m3u_round_trip(self):
        from sibyl.music.playlists import Playlists
        p = Playlists()
        n = p.create("Road trip")
        p.set(n, ["/music/a.flac", "/music/b.mp3"])
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "road.m3u8"
            p.export_m3u(n, f)
            name, count = p.import_m3u(f)
        self.assertEqual(count, 2)
        self.assertEqual(p.get(name), ["/music/a.flac", "/music/b.mp3"])


class VideoNames(unittest.TestCase):
    def test_tidy(self):
        from sibyl.video.jobs import tidy_name
        self.assertEqual(tidy_name("Show.Name.S01E02.1080p.WEB-DL.x264-GRP"), "Show Name - S01E02")
        self.assertEqual(tidy_name("the.show.2x05.hdtv"), "The Show - S02E05")
        self.assertEqual(tidy_name("Blade Runner 2049 (2017) 2160p HDR"), "Blade Runner 2049 (2017)")
        self.assertEqual(tidy_name("2001.A.Space.Odyssey.1968.1080p"), "2001 A Space Odyssey (1968)")

    def test_output_never_source(self):
        from sibyl.video.jobs import output_path
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "clip.mkv"
            src.write_bytes(b"x")
            out = output_path(str(src), "", False)
            self.assertNotEqual(out, src)
            out.write_bytes(b"y")
            self.assertNotEqual(output_path(str(src), "", False), out)

    def test_one_fixed_recipe(self):
        from sibyl.video import jobs
        from sibyl.video.probe import MediaInfo, Stream

        def info(w, h, *channels, fps=23.976, subs=(), default=None):
            st = [Stream(0, "video", "h264", width=w, height=h, fps=fps)]
            st += [Stream(i + 1, "audio", "dts", channels=c, default=(i == default)) for i, c in enumerate(channels)]
            st += [Stream(9, "subtitle", c) for c in subs]
            return MediaInfo("/x/a.mp4", streams=st)

        self.assertEqual(jobs.scale_filter(info(3840, 2160)), "scale=-2:720:flags=lanczos")
        self.assertEqual(jobs.scale_filter(info(1080, 1920)), "scale=720:-2:flags=lanczos")  # portrait phone video
        self.assertIsNone(jobs.scale_filter(info(1280, 720)))   # never upscaled
        self.assertIsNone(jobs.video_filter(info(640, 480)))
        self.assertEqual(jobs.video_filter(info(1920, 1080, fps=60)), "scale=-2:720:flags=lanczos,fps=30.000000")
        self.assertEqual(jobs.video_filter(info(1280, 720, fps=50)), "fps=25.000000")
        self.assertEqual(jobs.video_filter(info(1280, 720, fps=120)), "fps=30.000000")
        self.assertIsNone(jobs.video_filter(info(1280, 720, fps=29.97)))
        cmd = jobs.build_command("ffmpeg", jobs.Job("/x/a.mp4", "/y/a.mkv"),
                                 info(1920, 1080, 6, 2, 1, subs=("mov_text",), default=1), "/y/p.mkv")
        s = " ".join(cmd)
        self.assertIn("-c:v libsvtav1 -crf 32 -preset 5 -pix_fmt yuv420p10le -g 240", s)
        self.assertIn("-map 0:2 -c:a libopus -vbr on -b:a 128k -ac 2", s)  # only the default track, as stereo
        self.assertEqual(cmd.count("-c:a"), 1)
        self.assertNotIn("0:a", s)
        self.assertIn("-c:s:0 srt", s)
        self.assertTrue(cmd[-1].endswith(".mkv"))
        mono = " ".join(jobs.build_command("ffmpeg", jobs.Job("/x/a.mp4", "/y/a.mkv"), info(640, 480, 1), "/y/p.mkv"))
        self.assertIn("-map 0:1 -c:a libopus -vbr on -b:a 64k -ac 1", mono)

    def test_subtitles(self):
        from sibyl.video.subtitles import SubtitleTrack
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.srt"
            f.write_text("1\n00:00:01,000 --> 00:00:02,500\nHello <b>there</b>\n\n2\n00:00:03,000 --> 00:00:04,000\n"
                         "Bye\n", encoding="utf-8")
            s = SubtitleTrack(str(f))
            self.assertIn("Hello", s.at(1.5))
            self.assertEqual(s.at(2.7), "")
            s.offset = 1.0
            self.assertEqual(s.at(4.5), "Bye")


class Markets(unittest.TestCase):
    def test_clean_rejects_impossible_rows(self):
        from sibyl.markets.data import Bar, clean
        bars = clean([Bar("2025-01-02", 1, 2, 0.5, 1.5), Bar("2025-01-01", 1, 2, 0.5, 0), Bar("2025-01-03", 5, 2, 1, 1.5),
                      Bar("2999-01-01", 1, 1, 1, 1)])
        self.assertEqual([b.t for b in bars], ["2025-01-02", "2025-01-03"])
        self.assertIsNone(bars[1].open)  # inconsistent candle kept as a close only

    def test_resample_weekly(self):
        from sibyl.markets.data import Bar, resample
        start = date(2025, 1, 6)
        bars = [Bar((start + timedelta(days=i)).isoformat(), 10 + i, 11 + i, 9 + i, 10.5 + i) for i in range(10)]
        w = resample(bars, "1w")
        self.assertEqual(len(w), 2)
        self.assertEqual(w[0].open, 10)
        self.assertEqual(w[0].close, 16.5)

    def test_signals(self):
        from sibyl.markets import signals
        closes = [100 + i for i in range(60)]
        self.assertEqual(signals.sma(closes, 20)[-1], sum(closes[-20:]) / 20)
        self.assertEqual(signals.rsi(closes), 100.0)
        rows = dict((r[0], r[1]) for r in signals.summary([str(i) for i in range(60)], closes))
        self.assertEqual(rows["SMA 200"], "—")

    def test_csv_import_and_formula_guard(self):
        from sibyl.markets import data
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "x.csv"
            src.write_text("Date;Close\n01/02/2024;10,5\n2024-01-03;11\n", encoding="utf-8")
            self.assertEqual(data.import_csv("TEST", src), 2)
            s = data.Series("=cmd|' /C calc'!A0", "1d", data.imported("TEST"), "src")
            out = Path(d) / "o.csv"
            data.export_csv([s], out)
            self.assertIn("'=cmd", out.read_text())
            data.remove_import("TEST")

    def test_parsers_with_recorded_replies(self):
        from unittest import mock

        from sibyl.markets import data
        m = data.Market("BTC-USD", "Bitcoin", "crypto")
        kr = {"error": [], "result": {"XXBTZUSD": [[1735689600, "93000", "95000", "92000", "94000", "0", "12", 1]],
                                      "last": 1}}
        with mock.patch("sibyl.core.net.get_json", return_value=kr):
            bars, candles = data.kraken(m, "1d")
        self.assertTrue(candles)
        self.assertEqual(bars[0].close, "94000")
        fx = {"base": "EUR", "rates": {"2025-01-02": {"USD": 1.03}}}
        with mock.patch("sibyl.core.net.get_json", return_value=fx):
            bars, _ = data.frankfurter(data.Market("EUR/USD", "", "fx"), "1d")
        self.assertEqual(bars[0].close, 1.03)
        with mock.patch("sibyl.core.net.get_json", return_value={"base": "GBP", "rates": {}}):
            with self.assertRaises(data.SourceError):
                data.frankfurter(data.Market("EUR/USD", "", "fx"), "1d")

    def test_router_reports_each_failure(self):
        from sibyl.markets import data
        s = data.Router().history(data.Market("ZZZ", "", "stock"), "1d")
        self.assertFalse(s.ok)
        self.assertTrue(s.attempts)
        self.assertTrue(all(a.kind != "ok" and a.message for a in s.attempts))


class Forecast(unittest.TestCase):
    def structure(self):
        d = (date.today() + timedelta(days=30)).isoformat()
        return {"title": "t", "summary": "s", "drivers": [], "premortem": "p",
                "scenarios": [{"label": "A", "description": "", "adverse": False, "severity": 2, "probability": 50},
                              {"label": "B", "description": "", "adverse": True, "severity": 4, "probability": 30},
                              {"label": "C", "description": "", "adverse": True, "severity": 5, "probability": 20}],
                "signposts": [{"question": f"Q{i}", "criteria": "c", "deadline": d, "adverse": True, "severity": 3,
                               "probability": 40} for i in range(4)]}

    def test_validation(self):
        from sibyl.forecast import engine
        s = engine.validate_structure(self.structure(), 90)
        self.assertAlmostEqual(sum(x["probability"] for x in s["scenarios"]), 1.0)
        bad = self.structure()
        for x in bad["scenarios"]:
            x["adverse"] = True
        with self.assertRaises(engine.ForecastError):
            engine.validate_structure(bad, 90)
        bad = self.structure()
        bad["scenarios"][0]["probability"] = 10
        with self.assertRaises(engine.ForecastError):
            engine.validate_structure(bad, 90)

    def test_gloom(self):
        from sibyl.forecast import engine
        s = engine.validate_structure(self.structure(), 90)
        self.assertAlmostEqual(engine.gloom_index(s["scenarios"]), 100 * (-0.5 * 0.4 + 0.3 * 0.8 + 0.2 * 1.0))

    def test_scoring_counts_each_question_once(self):
        from sibyl.forecast.db import Ledger, ics
        with tempfile.TemporaryDirectory() as d:
            L = Ledger(Path(d) / "l.db")
            q = L.add_question("Will it rain?", "", "2030-01-01", adverse=True)
            L.add_forecast(q, 0.2, "", "m", 1)
            L.add_forecast(q, 0.9, "", "m", 1)
            L.resolve(q, True)
            tr = L.track_record()
            self.assertEqual(tr["resolved"], 1)
            self.assertAlmostEqual(tr["brier"], 0.01)
            self.assertAlmostEqual(tr["gloom_bias"], -0.1)
            self.assertIn("SUMMARY:Will it rain?", ics(L.questions()))

    def test_feed_parsing(self):
        from sibyl.forecast import feeds
        rss = b"""<?xml version="1.0"?><rss><channel><item><title>Storm &amp; flood</title><link>https://e.org/1</link>
        <description>&lt;p&gt;Rain&lt;/p&gt;</description><pubDate>Mon, 02 Jun 2025 10:00:00 GMT</pubDate></item></channel></rss>"""
        items = feeds.parse(rss, "F", "World")
        self.assertEqual(items[0][3], "Storm & flood")
        self.assertEqual(items[0][5], "Rain")
        atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>A</title><link href="https://e.org/a"/>
        <updated>2025-06-02T10:00:00Z</updated><summary>S</summary></entry></feed>"""
        self.assertEqual(feeds.parse(atom, "F", "World")[0][4], "https://e.org/a")
        with self.assertRaises(ValueError):
            feeds.parse(b'<!DOCTYPE x [<!ENTITY a "b">]><rss/>', "F", "World")

    def test_model_server_must_be_local(self):
        from sibyl.forecast import llm
        with self.assertRaises(llm.ModelError):
            llm._local_only("https://api.example.com/v1")
        self.assertEqual(llm._local_only("http://127.0.0.1:1234/v1/"), "http://127.0.0.1:1234/v1")


class Store(unittest.TestCase):
    def test_atomic_json(self):
        from sibyl.core.store import load_json, save_json
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.json"
            save_json(p, {"a": 1})
            self.assertEqual(load_json(p), {"a": 1})
            p.write_text("{broken")
            self.assertEqual(load_json(p, "default"), "default")
            self.assertEqual(json.loads(json.dumps(1)), 1)


class PlateVault(unittest.TestCase):
    def test_inks_are_purple_blue_and_brighten_by_band(self):
        from PySide6.QtGui import QColor

        from sibyl.home.marble_archive import INKS_DARK, INKS_LIGHT
        for ramp in (INKS_DARK, INKS_LIGHT):
            self.assertEqual(len(ramp), 10)
            light = [QColor(c).lightness() for c in ramp]
            self.assertEqual(light, sorted(light))
            for c in ramp:
                q = QColor(c)
                self.assertTrue(q.blue() > q.red() > q.green() or q.blue() > q.green(), c)
                self.assertTrue(230 <= q.hslHue() <= 260, c)

    def test_archive_loads_and_every_plate_turns(self):
        from sibyl.home.marble_archive import Statue
        st = Statue()
        self.assertFalse(st.fallback)
        self.assertEqual(len(st.plates), 14)
        for plate in range(len(st.plates)):
            st.set_fit(plate, 120, 90)
            cols, rows = st.dims(plate)
            self.assertLessEqual(cols, 120)
            self.assertLessEqual(rows, 90)
            self.assertNotEqual(st.frame(plate, 0), st.frame(plate, 9), st.names[plate])
            self.assertTrue(all(0 <= band <= 9 for *_, band in st.runs(plate, 0)))

    def test_raycast_fallback_renders(self):
        from sibyl.home import marble_raycast as rc
        art = rc.render("DISCOBOLUS", 0)
        self.assertEqual(len(art.split("\n")), rc.H)
        self.assertTrue(art.strip())


class TarotAndRuneArt(unittest.TestCase):
    def test_every_card_and_rune_has_art(self):
        from sibyl.home import content
        deck = content.tarot_deck()
        self.assertEqual(len(deck), 78)
        self.assertEqual(len({c["id"] for c in deck}), 78)
        missing = [c["id"] for c in deck if not content.tarot_image(c).is_file()]
        missing += [r[0] for r in content.RUNES if not content.rune_image(r).is_file()]
        self.assertEqual(missing, [])
        self.assertTrue(content.tarot_back().is_file())

    def test_oswald_wirth_majors_reversed_runes_and_meanings(self):
        from sibyl.home import content
        deck = content.tarot_deck()
        self.assertEqual(content.deck_pool("oswald-wirth"), 22)
        for c in deck[:22]:
            self.assertIn("oswald-wirth", str(content.tarot_image(c, "oswald-wirth")))
        self.assertIn("rider-waite-smith", str(content.tarot_image(deck[40], "oswald-wirth")))  # borrowed minor
        self.assertEqual(content.deck_titles("oswald-wirth")["the-magician"], "Le Bateleur")
        self.assertTrue(all(c["upright"] and c["reversed"] and c.get("keywords_upright") for c in deck))
        reversible = [r[0] for r in content.RUNES if content.rune_reversible(r)]
        self.assertEqual(len(reversible), 15)
        for name in ("Gebo", "Hagalaz", "Naudiz", "Isa", "Jera", "Eihwaz", "Sowilo", "Ingwaz", "Dagaz"):
            self.assertNotIn(name, reversible)
        fehu = content.RUNES[0]
        self.assertNotEqual(content.rune_reading(fehu, True)[1], content.rune_reading(fehu, False)[1])
        isa = next(r for r in content.RUNES if r[0] == "Isa")
        self.assertEqual(content.rune_reading(isa, True), content.rune_reading(isa, False))


if __name__ == "__main__":
    unittest.main()


class StartupErrors(unittest.TestCase):
    def test_windowless_failure_is_logged_and_reported(self):
        import sys
        from unittest import mock
        from sibyl.core import crash
        shown = []

        def broken():
            raise ImportError("DLL load failed while importing QtCore")

        old = sys.stdout, sys.stderr
        try:
            sys.stdout = sys.stderr = None  # as under pythonw.exe
            with mock.patch.object(crash, "show_error", shown.append):
                self.assertEqual(crash.run_guarded(broken), 1)
        finally:
            import faulthandler
            faulthandler.disable()
            if sys.stderr is not old[1]:
                sys.stderr.close()
            sys.stdout, sys.stderr = old
        log = crash.log_path().read_text(encoding="utf-8")
        self.assertIn("starting", log)
        self.assertIn("DLL load failed", log)
        self.assertEqual(len(shown), 1)
        self.assertIn("could not start", shown[0])
        self.assertIn(str(crash.log_path()), shown[0])

    def test_console_start_is_left_alone(self):
        from unittest import mock
        from sibyl.core import crash
        with mock.patch.object(crash, "show_error") as box:
            self.assertEqual(crash.run_guarded(lambda: 0), 0)
            with self.assertRaises(SystemExit):
                crash.run_guarded(lambda: (_ for _ in ()).throw(SystemExit(2)))
            box.assert_not_called()


class FFmpegFallback(unittest.TestCase):
    """A system FFmpeg without SVT-AV1 or Opus must not block converting when the bundled one has them."""

    def setUp(self):
        from unittest import mock
        from sibyl.core import tools
        self.tools = tools
        self.encs = {"/usr/bin/ffmpeg": frozenset({"libx264", "aac"}),
                     "/venv/imageio/ffmpeg": frozenset({"libsvtav1", "libopus", "libx264"})}
        self.patches = [
            mock.patch.object(tools.shutil, "which", lambda name: "/usr/bin/ffmpeg" if name == "ffmpeg" else None),
            mock.patch.object(tools, "_bundled_ffmpeg", lambda: "/venv/imageio/ffmpeg"),
            mock.patch.object(tools, "encoders_of", lambda ff: self.encs.get(ff, frozenset())),
            mock.patch.object(tools._settings, "get", lambda key, default=None: self.custom if key == "ffmpeg" else ""),
        ]
        self.custom = ""
        for p in self.patches:
            p.start()
        tools.encoders.cache_clear()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tools.encoders.cache_clear()

    def test_falls_back_to_bundled_when_system_lacks_encoders(self):
        from sibyl.music import convert
        from sibyl.video import jobs
        self.assertEqual(self.tools.ffmpeg_path(), "/usr/bin/ffmpeg")
        self.assertEqual(jobs.ffmpeg(), "/venv/imageio/ffmpeg")
        self.assertTrue(jobs.encoder_available())
        self.assertEqual(self.tools.ffmpeg_for(convert.ENCODER), "/venv/imageio/ffmpeg")

    def test_system_ffmpeg_wins_when_it_has_them(self):
        from sibyl.video import jobs
        self.encs["/usr/bin/ffmpeg"] = frozenset({"libsvtav1", "libopus"})
        self.assertEqual(jobs.ffmpeg(), "/usr/bin/ffmpeg")

    def test_custom_choice_wins_when_it_has_them(self):
        from sibyl.video import jobs
        with tempfile.NamedTemporaryFile() as fh:
            self.custom = fh.name
            self.encs[fh.name] = frozenset({"libsvtav1", "libopus"})
            self.assertEqual(jobs.ffmpeg(), fh.name)
            self.encs[fh.name] = frozenset({"libopus"})
            self.assertEqual(jobs.ffmpeg(), "/venv/imageio/ffmpeg")

    def test_none_has_them(self):
        from sibyl.video import jobs
        self.encs["/venv/imageio/ffmpeg"] = frozenset()
        self.assertIsNone(jobs.ffmpeg())
        self.assertFalse(jobs.encoder_available())
