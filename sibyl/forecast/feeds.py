"""Public news feeds (RSS and Atom), fetched only when you press Refresh."""
from __future__ import annotations

import email.utils
import hashlib
import html
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime

from sibyl.core import net
from sibyl.core.store import Settings

SCOPES = ["World", "Markets & economy", "Trade & industry", "Crises & disasters", "Technology", "Science & climate"]

DEFAULT_FEEDS = [
    ("BBC World", "World", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("NPR World", "World", "https://feeds.npr.org/1004/rss.xml"),
    ("The Guardian World", "World", "https://www.theguardian.com/world/rss"),
    ("Al Jazeera", "World", "https://www.aljazeera.com/xml/rss/all.xml"),
    ("UN News", "World", "https://news.un.org/feed/subscribe/en/news/all/rss.xml"),
    ("BBC Business", "Markets & economy", "https://feeds.bbci.co.uk/news/business/rss.xml"),
    ("CNBC Economy", "Markets & economy", "https://www.cnbc.com/id/20910258/device/rss/rss.html"),
    ("The Guardian Business", "Markets & economy", "https://www.theguardian.com/business/rss"),
    ("NPR Economy", "Trade & industry", "https://feeds.npr.org/1017/rss.xml"),
    ("GDACS disaster alerts", "Crises & disasters", "https://www.gdacs.org/xml/rss.xml"),
    ("ReliefWeb updates", "Crises & disasters", "https://reliefweb.int/updates/rss.xml"),
    ("Crisis Group", "Crises & disasters", "https://www.crisisgroup.org/rss"),
    ("Ars Technica", "Technology", "https://feeds.arstechnica.com/arstechnica/index"),
    ("BBC Technology", "Technology", "https://feeds.bbci.co.uk/news/technology/rss.xml"),
    ("BBC Science", "Science & climate", "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"),
    ("The Guardian Environment", "Science & climate", "https://www.theguardian.com/environment/rss"),
]

prefs = Settings("forecast_feeds", {"feeds": [list(f) + [True] for f in DEFAULT_FEEDS]})


def feeds() -> list[tuple[str, str, str, bool]]:
    out = []
    for f in prefs.get("feeds"):
        try:
            name, scope, url, on = f
            out.append((name, scope, url, bool(on)))
        except (TypeError, ValueError):
            continue
    return out


def _text(el) -> str:
    if el is None:
        return ""
    t = "".join(el.itertext()) if len(el) else (el.text or "")
    t = re.sub(r"<[^>]+>", " ", html.unescape(t))
    return re.sub(r"\s+", " ", t).strip()


def _date(s: str) -> float:
    s = (s or "").strip()
    if not s:
        return time.time()
    try:
        return email.utils.parsedate_to_datetime(s).timestamp()
    except (TypeError, ValueError, IndexError):
        pass
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return time.time()


def parse(xml: bytes, feed: str, scope: str) -> list[tuple]:
    if b"<!ENTITY" in xml[:4096]:
        raise ValueError("Feed declares XML entities; refused.")
    root = ET.fromstring(xml)
    items = []
    tag = lambda e: e.tag.split("}")[-1]
    for el in root.iter():
        if tag(el) not in ("item", "entry"):
            continue
        fields = {tag(c): c for c in el}

        def first(*names):
            for n in names:
                if fields.get(n) is not None:  # Elements without children are falsy, so test for None
                    return fields[n]
            return None

        title = _text(fields.get("title"))
        link = ""
        if "link" in fields:
            l = fields["link"]
            link = l.get("href") or (l.text or "").strip()
        for c in el:
            if tag(c) == "link" and c.get("rel", "alternate") == "alternate" and c.get("href"):
                link = c.get("href")
        summary = _text(first("description", "summary", "content"))[:800]
        pub = _date(_text(first("pubDate", "published", "updated", "date")))
        if not title:
            continue
        uid = hashlib.sha1((link or title).encode()).hexdigest()
        items.append((uid, feed, scope, title, link, summary, min(pub, time.time()), time.time()))
    return items


def refresh(ledger, progress=None) -> tuple[int, list[str]]:
    added, errors = 0, []
    active = [f for f in feeds() if f[3]]
    for i, (name, scope, url, _on) in enumerate(active):
        if progress:
            progress(i, len(active), name)
        try:
            body = net.request(url, timeout=20, max_bytes=5_000_000,
                               headers={"Accept": "application/rss+xml, application/atom+xml, text/xml"})
            added += ledger.add_news(parse(body, name, scope))
        except (net.NetError, ET.ParseError, ValueError) as e:
            errors.append(f"{name}: {e}")
    ledger.prune_news()
    return added, errors


KEYWORDS = {
    "Markets & economy": "inflation rate rates central bank fed ecb recession gdp market stocks bond yield oil price "
                         "currency jobs unemployment earnings",
    "Trade & industry": "tariff trade export import supply chain factory industry sanctions shipping",
    "Crises & disasters": "earthquake flood storm hurricane cyclone wildfire drought famine outbreak conflict war "
                          "ceasefire refugees alert evacuation",
    "Technology": "ai chip semiconductor software cyber hack data regulation launch",
    "Science & climate": "climate emissions temperature heat research space study species",
    "World": "election government president minister talks summit protest military",
}


def evidence(ledger, scope: str, days: int, budget_chars: int) -> tuple[str, int, int, int]:
    """Pick the most relevant recent headlines for a scope within a character budget.
    Returns (text, used, matching, sources)."""
    rows = ledger.news(None, days=min(days, 30), limit=2000)
    words = set(KEYWORDS.get(scope, "").split())
    scored = []
    now = time.time()
    for r in rows:
        hay = f"{r['title']} {r['summary']}".lower()
        hits = sum(1 for w in words if w in hay)
        same_scope = r["scope"] == scope
        if not (hits or same_scope) and scope != "All":
            continue
        recency = max(0.0, 1 - (now - r["published"]) / (30 * 86400))
        scored.append((hits + (2 if same_scope else 0) + 2 * recency, r))
    scored.sort(key=lambda x: x[0], reverse=True)
    out, used, srcs = [], 0, set()
    total = 0
    for _, r in scored:
        line = f"- [{datetime.fromtimestamp(r['published']).date()}] ({r['feed']}) {r['title']}. {r['summary'][:240]}"
        if total + len(line) > budget_chars:
            break
        out.append(line)
        total += len(line)
        used += 1
        srcs.add(r["feed"])
    return "\n".join(out), used, len(scored), len(srcs)
