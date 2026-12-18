# Changelog

## Unreleased — Gilded Orrery
Adds the owner's Gilded Orrery package (shipped as 1.0.7 in the combined build).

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
