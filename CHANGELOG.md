# Changelog

## Unreleased
- One-click converters, tuned for the smallest files at decent quality. The format, quality, speed, audio and
  container menus are gone.
  - Video › Convert always makes AV1 (SVT-AV1, CRF 30, preset 5, 10-bit) in MKV. Anything bigger than 720p
    (measured on the short side, so portrait phone videos too) is scaled down; smaller videos are never upscaled.
    Every audio track is re-encoded to Opus (64 kb/s mono, 128 kb/s stereo, 192 kb/s 5.1; 7.1 becomes 5.1) instead
    of copying large DTS/TrueHD tracks. All subtitles and attachments are kept; MP4 text subtitles become SRT.
    If the result is not at least 5% smaller than the source, it is thrown away and the original kept.
    The H.264, HEVC and GPU profiles were removed: they make bigger files.
  - Music › Convert always makes Opus at 96 kb/s VBR (48 kb/s for mono; surround is downmixed to stereo).
    Embedded covers are re-saved as JPEG at most 400 px (they were copied full size, up to 16 MB per track).
    If the Opus file would not be at least 10% smaller, the original is copied instead.
  - Videos already queued by an older version run with the new recipe.
- Video player: Qt's built-in FFmpeg decodes AV1 only on graphics chips with AV1 decoding (roughly 2021 onward:
  NVIDIA RTX 30, AMD RX 6000, Intel 11th-gen and newer). When an AV1 video plays with sound but no picture, the
  player now says so and suggests VLC instead of showing a black screen.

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
