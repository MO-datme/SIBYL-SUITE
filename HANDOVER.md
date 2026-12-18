# Sibyl Suite: handover for the next developer (human or AI)

Read this first, then `docs/DESIGN.md` (feature map and design reasons) and `CHANGELOG.md`.

## 1. What this is

Sibyl Suite is a desktop app for **Windows 10/11** and **Linux (Fedora KDE is the main target)**. It rebuilds the
functionality of the owner's earlier program, *Marble Oracle 0.5.5* (Python/Tk), with a new design and layout.
It has nine workspaces in one window:

| Workspace | Package | What it does |
|---|---|---|
| Home | `sibyl/home` | Three labelled bands. Today: Latin word of the day (with IPA and speech), a Latin saying, a gilded orrery medallion and moon phase. Readings: tarot and runes. Your desk: market and forecast glances, Jump to, the **Plate Vault** rotating ASCII statues |
| Music | `sibyl/music` | Library (SQLite), playlists (JSON plus M3U), shuffle bags and repeat modes, hold-to-fast-forward, one-click converter (Opus 80 kb/s, one cover per album folder), cover designer, MusicBrainz/Cover Art Archive lookup |
| Video | `sibyl/video` | Player with subtitles, A–B loop, frame step, compare. One-click AV1 (720p/30 fps max) + Opus encode queue with logs, estimates and tidy names. HDR detection |
| Markets | `sibyl/markets` | Watchlist, 1–9 chart grid, line/candles, SMA/EMA/RSI/Bollinger, several data providers with fallback, cooldowns and a disk cache, CSV import/export |
| Forecast | `sibyl/forecast` | Local LLM (LM Studio or any OpenAI-compatible server on localhost), RSS evidence, outlooks, questions, ledger with Brier/log-loss/calibration, `.ics` calendar export, gloom index |
| Orrery | `sibyl/orrery` | The Gilded Orrery: live Sun, Moon and planets at their true directions (painted sprites, zodiac ring), selected-body card, where each stands from Earth, *Today's sky* reading with a disclaimer, and Now / 1 day/s / 1 month/s / ±10-year time controls |
| Passphrase | `sibyl/keys` | DICEKEY signature (≈44.33 bits, rerolls per part), EFF passphrases, passwords, a clipboard that clears after 60 s |
| Typing | `sibyl/typing_trainer` | Adaptive lessons, Word Sprint, Keyfall, Sentence Lab, progress history |
| Settings | `sibyl/shell/settings_page.py` | Theme (dark/light plus 5 accents), FFmpeg status and install, data folders, shortcuts, about |

Version: see `sibyl/__init__.py` (1.0.10 at the time of writing).

## 2. Ground rules from the owner (keep to these)

1. **No code or assets from Marble Oracle**, with one exception the owner asked for explicitly: the **Plate Vault**
   (rotating ASCII marble statues) was carried over as-is. That exception covers only
   `sibyl/home/marble_archive.py`, `sibyl/home/marble_raycast.py` and `sibyl/data/marble_archive.zip`. Do not port
   anything else from the original without the owner asking for it.
2. It must keep working on **Fedora KDE and Windows 10**. Test both launchers when you touch startup.
3. Improvements and changes to features are welcome when they make the app better. Note them in `CHANGELOG.md` and
   `docs/DESIGN.md`.
4. The owner judges quality by eye. My own procedural "marble" renders were rejected as not high quality, and the
   original plates replaced them. Show screenshots or GIFs of visual work, and don't settle for "good enough".
5. The GitHub repo (`MO-datme/SIBYL-SUITE`) is **public**, and the owner chose that.

## 3. Running it

* Windows: double-click `Start Sibyl Suite (Windows).bat`. It finds Python 3.10 or newer (and offers to install 3.12
  with winget), creates `%LOCALAPPDATA%\SibylSuite\venv`, installs `requirements.txt` when that file changes, and
  then runs `pythonw -m sibyl`.
* Linux: `./start-sibyl-linux.sh`. It creates `~/.local/share/SibylSuite/venv`. When it is double-clicked with no
  terminal and setup is still needed, it reopens itself in Konsole (or another terminal) so the install is visible.
  Startup errors go to `~/.local/share/SibylSuite/launcher-log.txt` and to a kdialog/zenity dialog.
  `tools/install-linux-menu.sh` adds a menu entry (`--remove` takes it out).
* Development: `python -m sibyl [--workspace home|music|...] [--offline] [--version]`.
* Frozen build: `python tools/build.py` (PyInstaller onedir; `tools/entry.py` is the entry point).

Environment variables:
`SIBYL_HOME` (put all config, data, cache and state under one folder, which tests and screenshots use),
`SIBYL_OFFLINE=1` (no network), `SIBYL_<PROVIDER>_KEY` (market API keys, for example `SIBYL_TIINGO_KEY`).

Requirements: PySide6-Essentials, PySide6-Addons (QtMultimedia, QtTextToSpeech), mutagen, keyring, imageio-ffmpeg.
Do not switch back to the full `PySide6` package: it pulls in WebEngine, which is a much bigger download.

## 4. Tests and checks

```bash
SIBYL_OFFLINE=1 QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -t .   # 117 tests, ~20 s
ruff check --select F sibyl tests
```

* `tests/test_logic.py` covers the engines: passphrase entropy, typing, play order, music conversion planning,
  video names and paths, markets cleaning and resampling, forecast scoring and `.ics`, settings store, and the Plate
  Vault archive and fallback.
* `tests/test_gui.py` opens every workspace offscreen and checks that every command-palette command resolves.
* `tools/dev/screenshot.py` takes a screenshot of a workspace with no display. Use it to check layout.
* `tools/dev/record_draw.py` records the Home tarot or rune animation as a GIF with no display.
* `tools/dev/fake_llm.py` is a fake LM Studio on `127.0.0.1:1234`, for exercising Forecast end to end.
* On a headless Debian/Ubuntu box, Qt needs: `libegl1 libgl1 libxkbcommon0 libfontconfig1 libdbus-1-3 libpulse0`.

## 5. Architecture in brief

* `sibyl/main.py` handles arguments, high-DPI, the app ID and the theme, then creates `shell.window.MainWindow`.
* `shell/registry.py` lists the workspaces, which load lazily. Each one subclasses `shell/base.WorkspaceBase` and
  declares `COMMANDS = [(title, spec)]` for the Ctrl+K palette. A spec is `"method"`, `"method:arg"`, `"a.b"` or
  `"tab:N"`. Hooks: `activated()`, `can_close()`, `shutdown()`.
* `core/`:
  * `paths.folder(kind)` returns the per-OS config, data, cache and state folder. `paths.data_file()` returns bundled data.
  * `store.Settings(namespace, defaults)` is an atomic JSON store.
  * `net` is the HTTP layer, with `NetError.kind` set to network, http, rate_limited, auth, server, disabled or invalid.
  * `tools` finds FFmpeg (system, or the imageio-ffmpeg fallback), lists encoders, stops process trees and opens paths.
  * `worker.run_async` runs work on QThreadPool.
  * `crash.run_guarded` wraps startup: with no console it sends output to the launcher log and shows a fatal
    error in a native (non-Qt) message box. `__main__.py` and `tools/entry.py` go through it.
  * `theme` holds the tokens and QSS. `icons` holds the inline SVG icons.
  * `ui` holds the widget kit: Card, Page, PageHeader, Segmented, Badge, EmptyState, StatTile, FlowLayout and toast.
* Each workspace splits **logic** (`engine.py`, `db.py`, `jobs.py`, `data.py`, …) from **UI** (`page.py`). Tests
  target the logic modules. Keep it that way.
* Plate Vault: `Statue` (the original loader, unchanged) reads `data/marble_archive.zip`. That archive holds 14 plates
  of 36 frames each, as 160×80 ASCII mesh rasters of SMK Open casts (CC0, credits in `sibyl/data/CREDITS.md`).
  `render_plate` is the original 3×5 micro-glyph rasteriser, ported to QImage. `PlateVault` is the Qt panel: 16 s per
  plate, one turn every 8 s, plus prev/next/pause controls. If the zip is missing, `marble_raycast.py` (the original
  fallback) draws five statues.

## 6. Status: what is verified and what is not

Verified in a Linux container (offscreen Qt):
* All tests pass (117 at 1.0.10). Every workspace opens.
* Music: scan, tags, the one-click Opus conversion (80 kb/s, a fake-stereo file saved as mono, one 400 px
  `cover.jpg` per album folder, an already-small MP3 copied as it is), and re-planning that skips files already
  converted.
* Video: the one-click AV1 + Opus recipe on generated test clips with FFmpeg 6.1 and with the bundled FFmpeg 9.0:
  1080p60 scaled to 720p30, extra audio tracks dropped, 5.1 downmixed to stereo, subtitles kept, with progress and
  the 20-second estimate.
* Home: the tarot and rune animations, recorded frame by frame with `tools/dev/record_draw.py`; the Orrery maths
  against the package's nine test values.
* Forecast: the full flow against `tools/dev/fake_llm.py` (outlook, ask, resolve, track record, `.ics`).
* Markets: CSV import and charting. The router reports each source's status correctly when the network is blocked.
* Linux launcher: a simulated double-click (no terminal, stub Konsole), the first-run install, a second start and a
  crash dialog path.

**Not verified yet (good first tasks):**
1. **A real Fedora KDE desktop.** The owner reported "nothing happens" when launching 1.0.2. The likeliest cause
   was a silent first-run install after a double-click, and 1.0.3 fixes that. It has not yet been confirmed on their
   machine. If it still fails, ask for `~/.local/share/SibylSuite/launcher-log.txt` or for the output of
   `./start-sibyl-linux.sh` run in Konsole.
2. **A real Windows 10 machine** (the `.bat`, winget install, pythonw, media keys, the clipboard history exclusion).
3. **Live market providers** and live RSS feeds. The development sandbox blocked every market host, so all
   providers were tested only with replies recorded from their docs. Least certain: OKX's row layout, Bitfinex
   names for POL/TON/ARB/BNB, Nasdaq.com's codes for BRK.B and VIX, CNBC dates for non-US markets, the ECB CSV
   column names and the `currency-api.pages.dev` mirror. *Source details* lists each source's result, so a live run
   shows quickly which ones work.
4. **AV1 playback on real hardware.** PySide6's FFmpeg decodes AV1 only through the GPU. The "can't show AV1"
   warning (no video frames 4 s into playback) was tested only offscreen, where no frames arrive at all.
5. QtTextToSpeech needs a system voice. On Fedora: `speech-dispatcher` and `espeak-ng`.

**Waiting on the owner:**
* Marble Oracle's recorded Latin pronunciation voices. The owner asked for them (a second exception to rule 1), but
  the Marble Oracle 0.5.5 source is not on GitHub or in the project files, so this is on hold until they upload it.
  *Say it* on Home (`sibyl/home/page.py`) uses the system voice until then.
* Whether to rebuild the train scene (see section 7). The owner has been asked and has not answered.
* Yahoo Finance, Nasdaq.com and CNBC are on by default although their terms restrict automated use. The owner was
  told this and has kept them on so far.

## 7. Known gaps and ideas

* Marble Oracle's animated train "transmission" scene on Home was not rebuilt. The orrery took its place (now the
  owner's Gilded Orrery package: `sibyl/orrery/core.py` is a port of its `orrery-core.js`, which stays the source of
  truth; don't change the maths, and keep `tests/test_orrery.py` passing). The owner
  has not said whether they want it, so ask before building it, and remember rule 1.
* There is no auto-update. Launchers reinstall dependencies only when `requirements.txt` changes.

## 8. Where things came from

* Research behind the design (music players, HandBrake, TradingView, Metaculus, keybr) is summarised with sources
  in `docs/DESIGN.md`.
* The EFF long wordlist is under CC BY 3.0 US. The Plate Vault casts are from SMK Open (CC0). See `sibyl/data/CREDITS.md`.
* History: 1.0.0 was the full rebuild. 1.0.1 tried procedural marble statues, which the owner rejected. 1.0.2 brought
  in the original Plate Vault. 1.0.3 fixed the Linux launcher's silent double-click.
  1.0.4 rebalanced the Home bottom row and gave the Windows start an error log and message box. 1.0.5 combined
  that with the RWS tarot and rune art, keyless Markets sources with a projection, and one-click AV1/Opus converters.
  1.0.6 drew the Plate Vault statues in a light purple-blue to match the suite. 1.0.7 added the owner's Gilded
  Orrery (a workspace and the Home medallion). 1.0.8 combined everything open with the Oswald Wirth deck, reversed
  runes and the asset package's meanings. 1.0.9 fixed what a review of all that work found (out-of-date text in the
  app and the docs, and an FFmpeg fallback: a system FFmpeg without SVT-AV1 or Opus no longer blocks converting,
  because the bundled copy is used), and went to `main` as one pull request that replaced the five separate ones.
  1.0.10 reorganised Home into three labelled bands (Today, Readings, Your desk), because the owner found it a
  jumbled mess; see "Home layout" in `docs/DESIGN.md`.
