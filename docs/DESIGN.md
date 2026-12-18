# Sibyl Suite — design notes

Sibyl Suite is a from-scratch rebuild of the functionality of *Marble Oracle 0.5.5*. No code, artwork, fonts, sounds
or data files were taken from it, with one exception the owner asked for: the **Plate Vault** (rotating ASCII marble
statues) was carried over as it was, which covers `sibyl/home/marble_archive.py`, `sibyl/home/marble_raycast.py` and
`sibyl/data/marble_archive.zip` only (its statues are recoloured since 1.0.6).

Other bundled data: the EFF Long Wordlist (CC BY 3.0 US, obtained from the `xkcdpass` package); the tarot cards
(Rider-Waite-Smith, 1909, and Oswald Wirth, 1889, both public domain), rune stones and their meanings from the owner's
asset package; the Gilded Orrery's planet sprites (with its layout, maths and lore text) from the owner's Gilded
Orrery package; and OFL fonts used by the orrery (Cinzel, Cormorant Garamond, UnifrakturMaguntia, Noto Sans Symbols).
All are credited in `sibyl/data/CREDITS.md`. All icons, the app mark, the Latin word list and the sayings were
written or drawn in code for this project.

## 1. What the original did, and where it lives now

| Marble Oracle | Sibyl Suite | Notes |
|---|---|---|
| HOME: Latin word of the moment with IPA and recorded voices | Home › Word of the day | 60 hand-written entries, classical and Church IPA, example sentence; *Say it* uses the system's speech engine |
| HOME: tarot, runes | Home › Three-card reading, Rune cast | Full 78-card Rider-Waite-Smith deck (1909 art) or the Oswald Wirth majors (1889), reversed cards turned 180°; 24 carved Elder Futhark stones, 15 of which can fall reversed (merkstave); keywords and meanings from the asset package; shuffle-and-flip and tumble-and-turn animations on Draw/Cast; drawn fallback if the art is missing; today's draw is remembered |
| HOME: Plate Vault (rotating ASCII marble statues) | Home › Plate vault (right of Your desk) | Carried over from the original at the owner's request: the same 14-plate archive, loader, fit/downsample logic, micro-glyph rasteriser (inks recoloured from limestone to a light purple-blue ramp in 1.0.6, deeper in light mode), with the same 16 s dwell and 8 s turn. Adds previous/next/pause controls |
| HOME: the train "transmission" scene | Home › The sky today, and the Orrery workspace | Replaced by the owner's Gilded Orrery: a night-sky medallion on Home, and a full workspace with true planet directions, selected-body card, Today's sky reading and time controls. See "Gilded Orrery" below |
| HOME: rotating watchlist chart | Home › Markets card (Your desk) | Sparklines and change for the first four watchlist markets |
| OGGCULTIST: library, artists, albums, playlists | Music › Songs, Albums, Artists, Playlists | Plus smart playlists (most played, recently added), M3U import/export, drag-and-drop |
| OGGCULTIST: shuffle, repeat off/all/album/one, previous through history, click-to-seek, hold to fast-forward | Music player | Same behaviour, plus an editable *Up next* queue and resume |
| OGGCULTIST: FLAC→Opus converter, safe publishing, never overwrite | Music › Convert | One click: Opus 80 kb/s (fake stereo as mono), one 400 px cover.jpg per album folder, originals copied when Opus would not be smaller; `.partial` then rename; length check; existing outputs skipped |
| OGGCULTIST: album-art editor (colour, three lines, text colour) | Music › Cover designer | Four styles; saves `cover.jpg` beside the album instead of rewriting audio files; designs are used by the converter |
| OGGCULTIST: album lookups | Music › Find cover online | MusicBrainz + Cover Art Archive, only on request |
| EIDOLITH: player (12 fps preview) | Video › Player | A real hardware-accelerated player via Qt Multimedia, with tracks, subtitles, speed, A–B, screenshots, frame step, resume |
| EIDOLITH: AV1/HEVC/H.264 profiles, GPU probe, queue that continues past failures, per-job logs, tidy names, HDR refused, originals untouched | Video › Convert and Queue | One click: AV1 at most 720p/30 fps with the main audio track as stereo Opus in MKV (no profiles); queue, logs, tidy names, HDR refusal kept; plus a 20-second size/time estimate, compare source and result, copy diagnostics |
| AUGURSPEX: 1–9 charts, line/candles, signals, observation table, source details, status badges, CSV import/export with formula guard, keys never written to disk, cool-downs | Markets | Same rules ("never draw a value no source supplied"), plus crosshair read-out, zoom/pan, SMA 50 and Bollinger overlays, optional keychain storage, keyless sources for every kind of market (several per market, asked in parallel and cross-checked), commodities and rates, and a toggleable speculative projection |
| OVERCAST: broad outlooks, scenarios, gloom index, signposts, pre-mortem, ensemble runs averaged in code, ledger, calendar + .ics, Brier, gloom bias, calibration, news/briefings, methods | Forecast | Same method; works with LM Studio, Ollama or llama.cpp; the model server must be local |
| PASSPHRASE (DICEKEY): three words, alliterating pair, two digits and a symbol, per-part re-roll, 60 s clipboard clear | Passphrase › Signature phrase | Same rules and entropy (44.3 bits), plus classic passphrases and passwords, strength meter and crack-time estimate |
| TOUCH TYPE: Home Row, Word Sprint, Keyfall, Sentence Lab, finger guidance, best scores | Typing | Lessons are now adaptive (keybr-style), plus a progress chart and per-key heatmap |
| Appearance (dark/light/classic, accents), welcome guide (F1), keyboard navigation, responsive sidebar | Settings, Welcome guide, Ctrl+K | Dark/light with five accents; sidebar becomes an icon rail below 1100 px |
| Setup window, private environment, Linux menu entry | Launchers, `tools/install-linux-menu.sh`, `tools/build.py` | Requirements install once into a private venv; FFmpeg comes with it. A failed start is never silent: the Linux launcher logs it and shows a kdialog/zenity dialog; on Windows the app itself (`core/crash.py`) logs it and shows a native message box, since pythonw has no console |
| HOME: daily saying | Home › Saying of the day | A compact one-line strip under *Word of the day*: quote mark, Latin, English and source. No Moon line, since *The sky today* shows the Moon |

## 2. Research: what similar programs get right and wrong

**Music players** (MusicBee, foobar2000, Dopamine, AIMP, MediaMonkey; MajorGeeks and TechRadar round-ups):
reviewers praise strong library organisation, easy tagging and fetched metadata (MusicBee, MediaMonkey), and a
stylish, easy-to-navigate interface (Dopamine); foobar2000's deep configuration menus "may not suit everyone", and
AIMP's default layouts "take some getting used to". Conversion is a selling point only for a few (AIMP's
multi-threaded converter). → *Decisions:* a clean, conventional layout (tabs for Songs/Albums/Artists/Playlists) over
deep configuration; conversion and cover tools built in; covers fetched only on request; a visible, editable queue.

**Video converters** (HandBrake reviews on TechRadar, G2, VideoHelp): presets, a queue and batch conversion are
praised, and being able to keep queuing while encoding; criticised for a steep learning curve and for not explaining
encoding jargon, and for heavy CPU use. → *Decisions (1.0):* a few profiles named by purpose, a quality slider that
said what each value meant, and GPU profiles offered only after a test encode worked. In December 2026 the owner
asked for one click with no choices, so the one-click recipe below replaced the profiles, the slider and the GPU
encoders. Still kept from 1.0: a 20-second test encode estimates size and time before committing, and the queue
never starts on its own, keeps going past a failed job and survives restarts.

**Converters, one click (Dec 2026).** The owner asked for one fixed format per converter with no choices: file size
first, decent quality second. Research behind the fixed recipes:
* Video: AV1 gives the smallest files at a given quality; SVT-AV1 is the practical AV1 encoder, ships in the FFmpeg
  the app installs (imageio-ffmpeg: FFmpeg 9 with SVT-AV1 4.2), in Fedora's `ffmpeg-free` and in Gyan's Windows
  builds. Its own guide calls CRF 30 a good 1080p start and presets 4–6 the speed/size balance
  (github.com/AOMediaCodec/SVT-AV1, Docs/Ffmpeg.md). The 720p cap is the biggest single saving (about 44% of the
  pixels of 1080p). The owner then asked for every further saving: CRF 32 (about 15% smaller, a little softer),
  a 30 fps cap (halves 50/60 fps phone videos), only the main audio track (commentary and dubs cost 100+ MB per
  2-hour film each) and stereo instead of surround.
  10-bit avoids banding at no size cost; keyframes every 10 s. GPU encoders were dropped: fast, but bigger files.
  Copied DTS/TrueHD audio can be bigger than the whole AV1 picture, so the audio becomes Opus. Film-grain synthesis
  was left out: it helps grainy films but can add grain to clean ones, and one recipe has to suit everything.
* Music: Opus beat AAC, Vorbis and 128 kb/s MP3 at 96 kb/s in listening tests (wiki.hydrogenaudio.org, Opus) and
  Xiph recommends 96–128 kb/s for stored music (wiki.xiph.org/Opus_Recommended_Settings); the owner chose 80 kb/s
  for size. Full-size cover art could make a track half again as big, and an album stored it once per song, so
  each folder now gets one 400 px cover.jpg instead (Sibyl's library falls back to folder art; some phones and
  portable players show only embedded art). Stereo files whose channels are identical (difference 45 dB below the
  music) are encoded as mono at half the bitrate.
* Playback: PySide6's bundled FFmpeg has no software AV1 decoder (no dav1d), only FFmpeg's hardware-only `av1`
  decoder, so AV1 shows in Sibyl only on chips with AV1 decoding. The owner chose to keep AV1 for its size, and the
  player explains the black screen (no frames 4 s into playback) and suggests VLC. HEVC would play everywhere but
  is about 25% bigger.
* Both keep the original when converting would not make it meaningfully smaller (an already-small MP3, a video that
  is already AV1), because re-encoding then only loses quality.

**Charting** (TradingView reviews): praised for a sleek, intuitive layout, multi-chart layouts and watchlists;
criticised for paywalls on indicators/layouts and for overwhelming newcomers. → *Decisions:* everything free and
local, layouts of 1–9 charts, a small set of useful overlays behind one *Overlays* menu, and a crosshair read-out;
every chart names its source, and *Source details* says why a source failed.

**Market data reliability** (owner, December 2026: "often states there is no available data"): the cause was that
stocks, funds and indices had only keyed sources plus an opt-in Yahoo, so a fresh install had nothing to ask. →
*Decisions:* every market kind has at least two keyless sources from different organisations
(`sibyl/markets/providers_crypto.py`, `providers_equity.py`, `providers_macro.py`); the router asks three at a time
in priority order and keeps the best-ranked answer, then compares its last five shared closes with another source
(tolerances in `data.AGREE`; Yahoo's two hosts, and Frankfurter's two hosts, count as one source). A disagreement is
shown, not hidden or averaged, because averaging would draw values no source reported. Old cached data is shown,
marked, rather than an empty chart. Undocumented web endpoints (Yahoo, Nasdaq.com, CNBC) send a browser
User-Agent because they refuse unknown clients; they are on by default and can be switched off.

**Projection** (`sibyl/markets/projection.py`): a straight-line fit to log prices over the last 60–250 bars, with
the slope shrunk by how significant it is (w = t²/(1+t²)) and capped, volatility from a blend of sample and EWMA
variance, and lognormal 50% and 80% bands that widen with √t. It is drawn dashed and shaded after a "now" line,
labelled speculative, and never mixed into the real series, the signals or the CSV export.

**Forecasting** (Metaculus, prediction-market UI write-ups): what works is scoring that rewards early, updated
forecasts and a visible track record; the record "isn't visible by default" on Metaculus. → *Decisions:* the track
record (Brier, log loss, gloom bias, calibration) is on the dashboard, re-forecasts are recorded as history, and a
question counts once in the score.

**Passphrase generators** (Bitwarden, KeePassXC, community threads): users ask for word-count and separator choices,
and debate how entropy is shown. → *Decisions:* word count, separator, capitals and digit options; entropy is shown
for the *method*, with a note that re-rolling parts lowers it; crack time assumes a stated attacker speed.

**Typing tutors** (keybr, Monkeytype): keybr's adaptive unlocking and per-key statistics are its strength; its
weaknesses are non-dictionary practice words, no capitals/punctuation and no finger-placement teaching. →
*Decisions:* adaptive lessons use real words from unlocked letters where possible; Sentences mode covers capitals and
punctuation; an on-screen keyboard shows which finger to use.

## Home layout

The owner found the Home screen a jumbled mess: the cards sat in no particular order, the Plate Vault in the middle
left pushed rows apart, and the Moon's phase appeared twice. Since 1.0.10 Home reads in three labelled bands, with
small capitalised headings like the sidebar's groups:

- **Today**: *Word of the day* and *Saying of the day* (columns 1–2) beside *The sky today* (column 3).
- **Readings**: *Three-card reading* (columns 1–2) beside *Rune cast* (column 3).
- **Your desk**: *Markets* and *Forecast desk* side by side, *Jump to* below them, *Plate vault* on the right.

Every band uses the same three-column grid, with the wide content on the left and the picture on the right, so the
eye moves the same way down the page. Cards hold no empty space: the word card pins its controls to the bottom, the
saying is a one-line strip, and *Jump to* has four fixed-height tiles a row. The Plate Vault on Home is a small
subclass that asks for less height, so it fills the desk band instead of setting it; `marble_archive.py` is
untouched.

## Gilded Orrery

The owner supplied a complete feature package (design spec, data contract, JavaScript core, sprites, reference page).
Choices made fitting it into a PySide6 app:

- **Where it lives.** A workspace of its own (the spec's layout needs about 1300 px: a 900 px orrery, a 400 px side
  column and a three-column *Today's sky*), plus a compact medallion on Home's *The sky today* card that opens it.
- **Maths.** `orrery-core.js` ported line by line to `sibyl/orrery/core.py` (same names in the data, same test
  values). The package's rule is not to change the maths; the JS file stays the source of truth.
- **Look.** The workspace always uses the package's night-sky palette (sky, panel, gold, parchment, vermilion only
  for selection, lapis for the retrograde note), whatever the app theme: the orrery is art, and the spec's contrast
  figures are for that palette. Structure keeps the app's own sans-serif for data and controls; Cinzel,
  Cormorant Garamond and UnifrakturMaguntia are used for the manuscript parts only, as the spec splits old and new.
  Fonts are bundled because Qt can't fetch web fonts. Static weights were cut from the Google Fonts variable files
  (Qt registered the variable Cinzel only as Regular, so bold titles came out thin); the Cormorant cut is renamed
  "Sibyl Cormorant" so it never clashes with a system copy.
- **Drawing.** One `QPainter` pass (`sibyl/orrery/widgets.py`) in the spec's order: stars, zodiac rings and
  glyphs, dashed orbits (the selected one brighter), the Sun's glow, sprites (Sun first), each night side as the
  spec's CSS gradient clipped to an inset circle, the vermilion selection ring, label pills. Sprites come from the
  smallest bundled size that covers the device pixels (128, 256 or 512), so high-DPI screens stay sharp.
- **Motion.** Live mode redraws once a second; running redraws about 30 times a second (about 4 ms a frame here),
  with the text panels refreshed 4 times a second. There is no position easing, so nothing to turn off for
  reduced motion.
- **Narrow windows.** When the workspace is under about 1250 px wide the header and footer stack into two rows;
  under about 1140 px the side column moves under the orrery; under about 980 px the reading columns stack.
- **Differences from the reference page.** Labels keep a 7.8 px minimum gap at small sizes; clicking a body uses a
  hit circle (the Sun's is its face, so planets over its rays win); arrow keys move the selection.

## 3. Interface principles

- One window, a quiet sidebar grouped as Media / Insight / Tools, a large page title with a one-line description,
  rounded cards, segmented controls, thin scrollbars, sentence-case labels.
- Ctrl+K command palette reaches every workspace and action; Ctrl+1…9 switch workspaces.
- Background work never blocks the window; every failure says what happened and what to do.
- Safety rules are visible in the interface copy: "Originals are never changed", "History, not live quotes".
- Qt (PySide6) gives native file dialogs, high-DPI scaling and Wayland support on Fedora KDE, and the same look on
  Windows 10.

## Sources

- [MajorGeeks: Best Audio Players for Windows](https://www.majorgeeks.com/content/page/best_audio_players_for_windows.html)
- [TechRadar: The best free music player](https://www.techradar.com/news/the-best-free-music-player)
- [TechRadar: HandBrake review](https://www.techradar.com/reviews/handbrake)
- [G2: HandBrake reviews](https://www.g2.com/products/handbrake/reviews)
- [StockAnalysis: TradingView review](https://stockanalysis.com/article/tradingview-review)
- [Entropic Thoughts: First impressions of Metaculus](https://entropicthoughts.com/first-impressions-of-metaculus)
- [gHacks: keybr typing tutor](https://www.ghacks.net/2010/09/26/increase-your-typing-speed-with-typing-games-and-tests/)
- [Bitwarden passphrase generator](https://bitwarden.com/passphrase-generator/) and
  [community request for separator options](https://community.bitwarden.com/t/support-random-word-separator-for-passphrases/10739)
