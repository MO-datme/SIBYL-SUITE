# Sibyl Suite 1.0

A local-first desktop suite for **Windows 10/11** and **Linux (Fedora KDE first; also Ubuntu, Mint, Arch, openSUSE)**.
Seven workspaces in one window, no account, no telemetry:

| Workspace | What it does |
|---|---|
| **Home** | Daily dashboard: Latin word of the day (classical and Church pronunciation, read aloud), a gilded orrery medallion with the Sun and Moon signs and the Moon's phase, a three-card tarot reading, a three-rune cast, a saying, your watchlist at a glance and your forecast desk's gloom index. |
| **Music** | Library (MP3, FLAC, Opus, Ogg, AAC/M4A, WAV…), albums with cover art, artists, playlists (M3U import/export, smart playlists), an editable *Up next* queue, shuffle that never repeats early, repeat off/all/album/one, hold *Next* to fast-forward, resume where you left off, media keys, a mini player in the status bar, a one-click batch converter that shrinks music to Opus and a cover designer with online cover lookup. |
| **Video** | A real player (AV1, HEVC, VP9, H.264…) with audio-track and subtitle switching, external SRT/VTT with timing adjustment, speed, A–B loop, screenshots, frame stepping, resume, full screen and *compare two files at the same moment*. A one-click converter that shrinks videos to AV1 (720p and 30 fps at most) with the main audio track as Opus, a **20-second size estimate**, tidy TV/film names, and a queue that survives restarts, keeps going past a failed job and keeps per-job logs. Originals are never changed. |
| **Markets** | Price history for crypto, currencies, stocks and funds: 1–9 charts, line or candles, crosshair with OHLC read-out, mouse-wheel zoom and drag-to-pan, SMA 20/50, Bollinger bands, volume, signals (change, high/low, largest fall, volatility, RSI), an observation table, **Source details** showing what every source said, CSV import/export. |
| **Forecast** | *Mostly cloudy, with a chance of being right.* Public news feeds plus a model running on your own computer (LM Studio, Ollama or llama.cpp) produce broad outlooks with scenarios, a gloom index, dated signposts and a pre-mortem; ask your own yes/no questions; a permanent ledger; a deadline calendar with .ics export; and an honest track record (Brier score, log loss, gloom bias, calibration). |
| **Orrery** | The Gilded Orrery: the Sun, Moon and planets where they stand now, in a manuscript style, with each body's distance and sign, the day's sky read from them (traditional lore, for reflection), and controls to run time forward or scrub ten years either way. |
| **Passphrase** | Memorable passphrases (EFF word list), the *signature* phrase (alliterating pair + word + digits + symbol, each part re-rollable) and character passwords, with entropy and crack-time estimates. The clipboard is cleared after 60 seconds and clipboard managers (KDE Klipper, Windows clipboard history) are asked not to keep it. |
| **Typing** | Adaptive lessons that unlock letters as you get accurate and quick (weak keys get extra practice), a 60-second sprint, the Keyfall game, real-sentence practice, an on-screen keyboard with finger colours, and a progress page with a speed chart and per-key accuracy heatmap. |

**Ctrl+K** searches every workspace and action. **F1** opens the welcome guide. Dark and light appearance with five accent colours (Settings).

![Home](docs/screenshots/home.png)

## Install and start

### Windows 10 or 11
1. Extract the whole ZIP to a normal folder.
2. Double-click **`Start Sibyl Suite (Windows).bat`**.
   - If Python 3.10+ is missing it offers to install Python 3.12 for your account with `winget` (no admin rights).
   - The first start creates a private environment in `%LOCALAPPDATA%\SibylSuite\venv` and downloads the components (about 300 MB). Later starts are immediate.

### Fedora KDE (and other Linux)
1. Extract the ZIP, then in a terminal in that folder run `./start-sibyl-linux.sh` (or double-click it and choose *Run*).
   - Fedora already has everything it needs (`python3` with `venv`). The first start creates `~/.local/share/SibylSuite/venv`.
   - Ubuntu/Mint only: `sudo apt install python3-venv` first.
   - Double-clicked the first time, it opens a Konsole window that shows the one-off setup (about 250 MB of
     downloads, a few minutes); the app window opens when it is done. Later starts open the app directly.
   - If the app does not appear, run `./start-sibyl-linux.sh` from Konsole to see why, or read
     `~/.local/share/SibylSuite/launcher-log.txt`. Errors also appear in a dialog.
2. Optional: `tools/install-linux-menu.sh` adds Sibyl Suite to the KDE application menu (`--remove` takes it out).

### FFmpeg (for conversion only)
Playback needs nothing extra. Conversion uses FFmpeg: the launchers install a bundled build automatically
(`imageio-ffmpeg`). To use your own instead: Fedora `sudo dnf install ffmpeg-free` (or `ffmpeg` from RPM Fusion for
H.264/HEVC encoders); Windows `winget install Gyan.FFmpeg`. **Settings › Components** shows which FFmpeg is used and
which encoders it has; profiles your FFmpeg cannot run are hidden, and GPU profiles are only offered after a
one-second test encode succeeds.

### A stand-alone build
`python tools/build.py` (with the dependencies installed) makes `dist/SibylSuite/` with PyInstaller: run it on
Windows for a Windows `.exe`, on Linux for a Linux binary.

## Online features (only when you use them)

| Feature | Goes to | When |
|---|---|---|
| Markets | Coinbase, Kraken, Bitstamp, CoinGecko (crypto, no key); Frankfurter/ECB (currencies, no key); Stooq, Tiingo, Twelve Data, Alpha Vantage (stocks and funds, free key needed); Yahoo (unofficial, off unless you turn it on) | When the workspace opens and every 15 minutes while it is open; cached for 7 days |
| Forecast | The news feeds listed in Forecast › Settings | Only when you press *Refresh news* (or turn on hourly refresh) |
| Forecast model | Your own computer or local network only; cloud addresses are refused | When you ask for a forecast |
| Music | MusicBrainz and the Cover Art Archive | Only when you press *Find cover online* |
| Setup | PyPI (and python.org via winget if you accept) | First start |

Start with `--offline` (or set `SIBYL_OFFLINE=1`) to never use the network.

API keys can come from environment variables (`SIBYL_STOOQ_KEY`, `SIBYL_TIINGO_KEY`, `SIBYL_TWELVEDATA_KEY`,
`SIBYL_ALPHAVANTAGE_KEY`), be entered for the session, or be stored in your system keychain (KWallet, Windows
Credential Manager). They are never written to plain files.

## Where your data lives

Outside the program folder, so replacing the program keeps everything:

- Linux: `~/.config/SibylSuite`, `~/.local/share/SibylSuite`, `~/.cache/SibylSuite`, `~/.local/state/SibylSuite`
- Windows: `%LOCALAPPDATA%\SibylSuite\{config,data,cache,state}`

Settings › *Your data* opens each folder. `SIBYL_HOME=/some/folder` moves everything (useful for a USB stick).

## For developers

```bash
python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
python -m sibyl                                   # run
QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -t .   # tests (logic + GUI smoke tests)
```

Layout: `sibyl/core` (paths, settings, theme, icons, shared widgets, tools, networking, background tasks),
`sibyl/shell` (window, sidebar, command palette, settings), and one package per workspace with its logic kept
separate from its Qt screens. Design notes, the research behind them and the feature map from Marble Oracle are in
[`docs/DESIGN.md`](docs/DESIGN.md).

## Known limits

- Tested automatically on Linux (Qt offscreen). It has not yet been run on a physical Windows 10 or Fedora KDE desktop;
  please report anything that looks wrong there.
- Converted videos are AV1. Sibyl's player shows AV1 only on graphics chips with AV1 decoding (about 2021 onward);
  elsewhere the sound plays and the player suggests VLC.
- HDR videos play (without tone mapping) but are refused for conversion rather than converted with wrong colours.
- Free market sources throttle, change and disappear; the app says which source failed and why rather than inventing data.
- Forecasts are only as good as the local model and the headlines it reads. They are not advice.
