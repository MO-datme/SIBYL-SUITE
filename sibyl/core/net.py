"""Plain HTTPS GET/POST with timeouts and a generic user agent."""
from __future__ import annotations

import json
import os
import ssl
import urllib.error
import urllib.request

from sibyl import APP_NAME, VERSION

USER_AGENT = f"{APP_NAME.replace(' ', '')}/{VERSION} (+desktop app)"
NETWORK_DISABLED = os.environ.get("SIBYL_OFFLINE") == "1"


class NetError(Exception):
    """kind is one of: network, http, rate_limited, auth, server, disabled, invalid."""

    def __init__(self, kind: str, message: str, status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.status = status


def _context():
    ctx = ssl.create_default_context()
    return ctx


def request(url: str, *, data: bytes | None = None, headers: dict | None = None, timeout: float = 20.0,
            method: str | None = None, max_bytes: int = 20_000_000) -> bytes:
    if NETWORK_DISABLED:
        raise NetError("disabled", "Network is turned off (SIBYL_OFFLINE=1).")
    hdrs = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    hdrs.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        ctx = _context() if url.startswith("https") else None
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            body = resp.read(max_bytes + 1)
            if len(body) > max_bytes:
                raise NetError("invalid", "Reply was larger than expected.")
            return body
    except urllib.error.HTTPError as exc:
        status = exc.code
        if status == 429:
            kind = "rate_limited"
        elif status in (401, 403):
            kind = "auth"
        elif status >= 500:
            kind = "server"
        else:
            kind = "http"
        raise NetError(kind, f"HTTP {status} from {urllib.request.urlparse(url).netloc}", status) from None
    except urllib.error.URLError as exc:
        raise NetError("network", f"Could not reach {urllib.request.urlparse(url).netloc}: {exc.reason}") from None
    except (TimeoutError, OSError) as exc:
        raise NetError("network", f"Network problem: {exc}") from None


def get_json(url: str, **kw):
    body = request(url, headers={"Accept": "application/json", **kw.pop("headers", {})}, **kw)
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise NetError("invalid", "The reply was not valid JSON.") from None


def post_json(url: str, payload: dict, **kw):
    body = request(url, data=json.dumps(payload).encode("utf-8"),
                   headers={"Content-Type": "application/json", "Accept": "application/json"}, method="POST", **kw)
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise NetError("invalid", "The reply was not valid JSON.") from None
