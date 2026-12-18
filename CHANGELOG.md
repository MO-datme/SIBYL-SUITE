# Changelog

## Unreleased — Markets data you can rely on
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
