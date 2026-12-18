# Changelog

## Unreleased
- Home: the three-card reading now shows the real Rider-Waite-Smith cards (Pamela Colman Smith, 1909, public
  domain), turned upside down when reversed, with the original card back before a draw. The rune cast shows carved
  Elder Futhark stones with a soft shadow. Art is in `sibyl/data/tarot` and `sibyl/data/runes`; if the files are
  missing, the old drawn cards and stones are used. Meanings under the cards now keep three lines of room, so a long
  meaning no longer shrinks its card.
- Home: drawing is animated. *Draw* shuffles each card as a small stack of backs, then turns the cards over left to
  right, and each meaning appears as its card lands. *Cast* tumbles three uncarved stones, then turns them over to
  show their runes. The day's saved draw still appears without animation at start-up.
- `tools/dev/record_draw.py` records either animation as a GIF with no display, stepping the clock frame by frame.
- Home: a deck choice on the reading, Rider-Waite-Smith or Oswald Wirth (Paris, 1889). Oswald Wirth has the 22 major
  arcana only, so it draws from those and shows each card's French title (e.g. *Le Bateleur*).
- Home: runes can fall reversed (merkstave), one time in four, but only the 15 runes that look different upside
  down. A reversed stone uses its own image, so the lighting stays right. Draws saved by 1.0.3 still load.
- Home: card and rune readings use the asset package's keywords and meanings (`sibyl/data/tarot/meanings.json`,
  `sibyl/data/runes/meanings.json`), with the old short phrases kept as a fallback. Space for the reading is sized
  before the animation ends, so the card no longer jumps when the text appears.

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
