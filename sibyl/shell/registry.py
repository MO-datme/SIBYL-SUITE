"""The workspaces, in sidebar order. Each is imported only when first opened."""
from __future__ import annotations

import importlib
from dataclasses import dataclass


@dataclass(frozen=True)
class Workspace:
    key: str
    title: str
    icon: str
    group: str
    module: str
    cls: str
    blurb: str


WORKSPACES = (
    Workspace("home", "Home", "home", "", "sibyl.home.page", "HomeWorkspace",
              "Your daily dashboard: word of the day, tarot, runes, the sky, the Plate Vault and markets."),
    Workspace("music", "Music", "music", "Media", "sibyl.music.page", "MusicWorkspace",
              "Play your music library, build playlists and a queue, convert albums and design cover art."),
    Workspace("video", "Video", "video", "Media", "sibyl.video.page", "VideoWorkspace",
              "Watch video with real playback, then shrink files to AV1 in one click, in a safe queue."),
    Workspace("markets", "Markets", "chart", "Insight", "sibyl.markets.page", "MarketsWorkspace",
              "Price history for crypto, currencies, stocks, commodities and rates, with signals and a projection."),
    Workspace("forecast", "Forecast", "cloud", "Insight", "sibyl.forecast.page", "ForecastWorkspace",
              "Turn the news into scored forecasts with a model running on your own computer."),
    Workspace("orrery", "Orrery", "orbit", "Insight", "sibyl.orrery.page", "OrreryWorkspace",
              "The Sun, Moon and planets where they stand now, with the day's sky read from them."),
    Workspace("keys", "Passphrase", "key", "Tools", "sibyl.keys.page", "KeysWorkspace",
              "Memorable passphrases and strong passwords from your system's secure random source."),
    Workspace("typing", "Typing", "keyboard", "Tools", "sibyl.typing_trainer.page", "TypingWorkspace",
              "Learn touch typing with guided lessons, games and per-key progress."),
    Workspace("settings", "Settings", "settings", "_footer", "sibyl.shell.settings_page", "SettingsWorkspace",
              "Appearance, components such as FFmpeg, data folders and keyboard shortcuts."),
)

BY_KEY = {w.key: w for w in WORKSPACES}


def load(ws: Workspace):
    mod = importlib.import_module(ws.module)
    return getattr(mod, ws.cls)
