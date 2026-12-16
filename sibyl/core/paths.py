"""Per-user folders. Data lives outside the program folder so upgrades keep it."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from sibyl import APP_ID

PACKAGE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PACKAGE_DIR / "data"


def _base(kind: str) -> Path:
    override = os.environ.get("SIBYL_HOME")
    if override:
        return Path(override) / kind
    if sys.platform.startswith("win"):
        root = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(root) / APP_ID / kind
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_ID / kind
    env = {"config": "XDG_CONFIG_HOME", "data": "XDG_DATA_HOME", "cache": "XDG_CACHE_HOME", "state": "XDG_STATE_HOME"}[kind]
    default = {"config": ".config", "data": ".local/share", "cache": ".cache", "state": ".local/state"}[kind]
    return Path(os.environ.get(env) or Path.home() / default) / APP_ID


def folder(kind: str, *parts: str) -> Path:
    """kind is config, data, cache or state. The folder is created if needed."""
    p = _base(kind).joinpath(*parts)
    p.mkdir(parents=True, exist_ok=True)
    return p


def data_file(name: str) -> Path:
    return DATA_DIR / name
