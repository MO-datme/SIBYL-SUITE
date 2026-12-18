# Changelog

## 1.0.10 — 18 December 2026
The Home screen is reorganised. It was a jumble of cards in no particular order.

- Home now reads in three labelled bands: **Today**, **Readings** and **Your desk**. Each band has the wide content
  on the left and the picture on the right.
- Today: *Word of the day* and *Saying of the day* beside *The sky today*. Readings: *Three-card reading* beside
  *Rune cast*. Your desk: *Markets* and *Forecast desk* side by side, *Jump to* below them, *Plate vault* on the
  right.
- Word of the day: the controls sit at the bottom of the card, so there are no large gaps between the word, its
  meaning and the example.
- The saying is a compact strip: quote mark, Latin, English and source. Its Moon line is gone, because *The sky
  today* already shows the Moon.
- Jump to: four tiles a row at a fixed height, instead of a tall two-column grid.
- Plate vault: moved from the middle left, where it pushed rows apart, to the right of Your desk. It fills the
  desk's height. `marble_archive.py` is unchanged; Home uses a small subclass with a smaller size hint.

## 1.0.9 — 18 December 2026
Fixes from a review of all the December work. Everything from 1.0.4 to 1.0.8 now goes to main as one change.

- Converting no longer stops when the system's FFmpeg lacks SVT-AV1 or Opus (for example an older distribution
  FFmpeg). Sibyl now uses the first FFmpeg that has what it needs: the one chosen in Settings, then the system's,
  then its own bundled copy. Settings › Components names the one used for converting.
- Welcome screen: it said "Seven workspaces"; it now counts them (nine). It no longer says online features only run
  when you ask: Home and Markets fetch market history when they open and every 15 minutes while Markets is open.
- Workspace descriptions: Video no longer offers "AV1, HEVC or H.264" (it makes AV1 only); Home and Markets mention
  the orrery, Plate Vault, commodities, rates and the projection.
- Settings: the FFmpeg hint no longer sends you to RPM Fusion for H.264/HEVC; converting needs only SVT-AV1 and Opus,
  which Fedora's `ffmpeg-free` and the bundled copy both have.
- README, HANDOVER and DESIGN brought up to date: the online-features table lists every market source (Yahoo,
  Nasdaq.com and CNBC are on by default and can be switched off), the removed profiles and GPU options are gone,
  DESIGN states the Plate Vault exception, and the handover's verified list and history are current.

## 1.0.8 — 18 December 2026
Combines every open change: 1.0.6 plus the Gilded Orrery and the fuller tarot and rune readings.

- New **Orrery** workspace (sidebar, Insight group; Ctrl+K "Orrery: …"). A live, top-down orrery in a 16th-century
  manuscript style: the Sun, Mercury to Neptune and the Moon at their true directions for the moment shown, painted
  sprites with a night side facing away from the Sun, a zodiac ring, and evenly spaced orbits (direction is real,
  spacing is not, and the caption says so). *Whole system* and *Inner planets* views.
- Click a body (or use the arrow keys) to select it: its card shows distance from Earth and the Sun, light time,
  its sign as seen from Earth (with retrograde) and its old lore. *Where they stand from Earth* lists every body's
  sign and distance and selects on click.
- *Today's sky*: the Sun and Moon signs, Moon phase, retrograde planets, the five tightest alignments, and a
  three-part reading for your sign (remembered). Shown as traditional lore for reflection, with the disclaimer.
- Time controls: *Now* (live), *1 day / second*, *1 month / second* and a ±10-year scrubber. Running stops at the
  scrubber's ends, inside the 1800–2050 range the maths is valid for.
- `sibyl/orrery/core.py` is a line-by-line Python port of the package's `orrery-core.js` (JPL approximate elements,
  precession to the equinox of date, a short Moon series; within 0.3° of astronomy-engine for 2000–2049 per the
  package). The package's nine tests are ported to `tests/test_orrery.py` with the same expected values, plus a GUI
  test of selection, views, running and the reading.
- Home: *The sky today* now shows the gilded orrery as a night-sky medallion (also in light mode) with today's Sun
  and Moon signs and phase. Click it, or *Open*, for the full workspace. The old mean-motion orrery and its separate
  Moon formula are gone; the Saying card's Moon line uses the new core too.
- Bundled: the package's 10 cleaned sprites in 128/256/512 px (`sibyl/data/orrery`), and OFL fonts in
  `sibyl/data/fonts` (Cinzel, Cormorant Garamond, UnifrakturMaguntia, Noto Sans Symbols 1 and 2). They are loaded
  for the orrery only and do not change the rest of the app's type.
- Ctrl+1 … Ctrl+9 now switch workspaces (there are nine).
- Home: a deck choice on the reading, Rider-Waite-Smith or Oswald Wirth (Paris, 1889). Oswald Wirth has the 22 major
  arcana only, so it draws from those and shows each card's French title (e.g. *Le Bateleur*).
- Home: runes can fall reversed (merkstave), one time in four, but only the 15 runes that look different upside
  down. A reversed stone uses its own image, so the lighting stays right. Draws saved by 1.0.3 still load.
- Home: card and rune readings use the asset package's keywords and meanings (`sibyl/data/tarot/meanings.json`,
  `sibyl/data/runes/meanings.json`), with the old short phrases kept as a fallback. Space for the reading is sized
  before the animation ends, so the card no longer jumps when the text appears.

## 1.0.7 — 18 December 2026
The Gilded Orrery on top of 1.0.6 (new Orrery workspace and the Home sky medallion). Its details are listed under
1.0.8, which contains it.

## 1.0.6 — 18 December 2026
- Home: the Plate Vault statues are drawn in a light purple-blue that matches the suite's colours, instead of the
  original limestone, which read as a faint yellow. Light mode uses a deeper shade of the same ramp so the statue
  stays visible on a white card.

## 1.0.5 — 18 December 2026
Combines the tarot and rune art, Markets data sources, one-click converters and 1.0.4.

- Home: the three-card reading now shows the real Rider-Waite-Smith cards (Pamela Colman Smith, 1909, public
  domain), turned upside down when reversed, with the original card back before a draw. The rune cast shows carved
  Elder Futhark stones with a soft shadow. Art is in `sibyl/data/tarot` and `sibyl/data/runes`; if the files are
  missing, the old drawn cards and stones are used. Meanings under the cards now keep three lines of room, so a long
  meaning no longer shrinks its card.
- Home: drawing is animated. *Draw* shuffles each card as a small stack of backs, then turns the cards over left to
  right, and each meaning appears as its card lands. *Cast* tumbles three uncarved stones, then turns them over to
  show their runes. The day's saved draw still appears without animation at start-up.
- `tools/dev/record_draw.py` records either animation as a GIF with no display, stepping the clock frame by frame.
- Markets no longer says "no data" by default. Stocks, funds and indices used to need an API key (or the opt-in
  Yahoo source), so nothing loaded out of the box. They now load without setup from Yahoo Finance (two hosts),
  Nasdaq.com and CNBC; the keyed sources (Stooq, Tiingo, Twelve Data, Alpha Vantage) remain as extra fallbacks.
  The unofficial web sources are on by default and can be turned off in *Data sources*.
- More sources for everything: crypto adds Gemini, Bitfinex, Binance, OKX, Bybit and KuCoin (10 in all);
  currencies add Frankfurter's new host, the ECB Data Portal, FRED (H.10 rates), the fawazahmed0 currency API and
  Yahoo; FRED is also a fallback for the S&P 500, Nasdaq, Dow and VIX.
- The router asks three sources at once, best first, takes the best one that answers, then cross-checks its latest
  closes against a second, independent source. The chart's *Source details* says whether they agree, and a
  "Sources disagree" badge appears when they don't. If every source fails, the last saved copy is shown at any age
  (marked *Cached*) instead of nothing.
- Fixed: string volumes from Kraken and Bitstamp crashed the cleaner with a TypeError that escaped the router.
  A crash in one source's parser no longer stops the others.
- 108 markets (was 26): 15 more coins, 23 more stocks including 7 ASX shares in AUD, 9 more funds, 10 world indices,
  15 more currency pairs, and two new kinds: commodities (gold, silver, WTI, Brent, natural gas) and rates
  (US 3-month to 30-year Treasury yields and the effective Fed funds rate).
- Price projection: a *Projection* toggle beside Overlays (also in Ctrl+K) draws a speculative continuation after
  the last real bar: a damped log-linear trend with 50% and 80% lognormal bands from recent volatility. Hovering
  the projected area shows the median and ranges, marked speculative; the caption states the trend, volatility and
  window used. It never changes the real series.
- One-click converters, tuned for the smallest files at decent quality. The format, quality, speed, audio and
  container menus are gone.
  - Video › Convert always makes AV1 (SVT-AV1, CRF 32, preset 5, 10-bit) in MKV. Anything bigger than 720p
    (measured on the short side, so portrait phone videos too) is scaled down, and 50/60 fps (or faster) videos are
    halved to 25/30 fps; nothing is upscaled. Only the main audio track (the one marked default, else the first) is
    kept, as stereo Opus (128 kb/s; 64 kb/s for mono). Subtitles and attachments are kept; MP4 text subtitles
    become SRT. If the result is not at least 5% smaller than the source, it is thrown away and the original kept.
    The H.264, HEVC and GPU profiles were removed: they make bigger files.
  - Music › Convert always makes Opus at 80 kb/s VBR (40 kb/s for mono and for "stereo" files whose two channels
    are identical; surround is downmixed to stereo). Covers are no longer embedded in every song: each album folder
    gets one cover.jpg of at most 400 px, which Sibyl and most players read. If the Opus file would not be at least
    10% smaller, the original is copied instead.
  - Videos already queued by an older version run with the new recipe.
- Video player: Qt's built-in FFmpeg decodes AV1 only on graphics chips with AV1 decoding (roughly 2021 onward:
  NVIDIA RTX 30, AMD RX 6000, Intel 11th-gen and newer). When an AV1 video plays with sound but no picture, the
  player now says so and suggests VLC instead of showing a black screen.

## 1.0.4 — 18 December 2026
- Home: the bottom row is rebalanced. The Saying card takes one column instead of two, with the Latin line centred
  in a serif face under an accent quote mark, and *Jump to* moves up beside it as a 2×3 grid of tiles. The page is
  one row shorter and the Saying card is no longer mostly empty in wide windows.
- Windows: a failed start is no longer silent. With no console (pythonw or the stand-alone build) the app writes its
  output and any startup error to `%LOCALAPPDATA%\SibylSuite\launcher-log.txt`, records hard crashes there, and
  shows the error in a message box with the log's path. The `.bat` launcher now timestamps each start in the log.

## 1.0.3 — 17 December 2026
- Linux launcher: when double-clicked with setup still to do, it reopens itself in Konsole (or another terminal)
  so the first-run install is visible, and starts the app when done; startup errors are logged and shown in a
  dialog instead of failing silently.
- Smaller install: PySide6-Essentials and PySide6-Addons instead of the full PySide6 (no WebEngine download).

## 1.0.2 — 17 December 2026
- Home: the Marble gallery is replaced by the original Plate Vault, carried over from Marble Oracle 0.5.5 at the
  owner's request (14 statues from SMK Open casts, 36 frames per turn, with its raycast fallback).
- numpy is no longer required.

## 1.0.1 — 17 December 2026
- Home: new Marble gallery with rotating ASCII marble sculptures (the Veiled Oracle, the Discus Thrower,
  the Standing Goddess and the Winged Victory), drawn by a numpy ray-marcher in a background thread.
- numpy added to the requirements; the launchers install it on the next start.

## 1.0.0 — 16 December 2026
First release: a from-scratch rebuild of Marble Oracle 0.5.5's functionality in PySide6 with a new design.
See `docs/DESIGN.md` for the feature map and what changed.
