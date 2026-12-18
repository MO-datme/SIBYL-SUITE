# Changelog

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
