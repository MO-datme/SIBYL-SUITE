# Changelog

## Unreleased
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
