"""Shared market state for the Markets workspace and the Home dashboard."""
from __future__ import annotations

from sibyl.core.store import Settings
from sibyl.markets.data import CATALOGUE, DEFAULT_WATCHLIST, Market, Router

_router: Router | None = None
prefs = Settings("markets", {"watchlist": DEFAULT_WATCHLIST, "custom": [], "interval": "1d", "range": "1y",
                             "style": "line", "layout": 1, "overlays": {"sma20": True, "sma50": False,
                                                                        "bollinger": False, "volume": True},
                             "slots": [], "unofficial_web": True})


def shared_router() -> Router:
    global _router
    if _router is None:
        _router = Router()
    return _router


def all_markets() -> dict[str, Market]:
    out = {m.symbol: m for m in CATALOGUE}
    for c in prefs.get("custom") or []:
        try:
            out[c["symbol"]] = Market(c["symbol"], c.get("label") or c["symbol"], c.get("kind", "stock"),
                                      c.get("currency", "USD"))
        except (KeyError, TypeError):
            continue
    return out


def watchlist() -> list[Market]:
    m = all_markets()
    return [m[s] for s in prefs.get("watchlist") if s in m]
