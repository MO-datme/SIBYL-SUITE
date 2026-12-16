"""The forecast ledger (SQLite). Forecasts are append-only: they can be superseded, never edited or deleted."""
from __future__ import annotations

import json
import math
import sqlite3
import threading
import time
from datetime import date, timedelta

from sibyl.core import paths

SCHEMA = """
CREATE TABLE IF NOT EXISTS outlooks (id INTEGER PRIMARY KEY, created REAL, scope TEXT, horizon INTEGER, title TEXT,
    summary TEXT, body TEXT, model TEXT, runs INTEGER, gloom REAL, happened TEXT, revision INTEGER DEFAULT 1,
    parent INTEGER);
CREATE TABLE IF NOT EXISTS questions (id INTEGER PRIMARY KEY, outlook_id INTEGER, text TEXT, criteria TEXT,
    deadline TEXT, adverse INTEGER DEFAULT 0, severity INTEGER DEFAULT 1, created REAL, resolved INTEGER,
    resolved_at REAL, evidence TEXT, voided INTEGER DEFAULT 0, kind TEXT DEFAULT 'question');
CREATE TABLE IF NOT EXISTS forecasts (id INTEGER PRIMARY KEY, question_id INTEGER, created REAL, prob REAL,
    rationale TEXT, model TEXT, runs INTEGER);
CREATE TABLE IF NOT EXISTS news (id TEXT PRIMARY KEY, feed TEXT, scope TEXT, title TEXT, link TEXT, summary TEXT,
    published REAL, fetched REAL);
CREATE INDEX IF NOT EXISTS news_pub ON news(published);
CREATE TABLE IF NOT EXISTS briefings (id INTEGER PRIMARY KEY, created REAL, title TEXT, body TEXT);
"""


class Ledger:
    def __init__(self, path=None):
        self.path = path or paths.folder("data", "forecast") / "ledger.sqlite3"
        self.lock = threading.RLock()
        self.db = sqlite3.connect(str(self.path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()

    def q(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def x(self, sql, args=()):
        with self.lock:
            cur = self.db.execute(sql, args)
            self.db.commit()
            return cur.lastrowid

    # ----------------------------------------------------------- writing
    def add_outlook(self, scope, horizon, body: dict, model, runs, gloom, parent=None) -> int:
        rev = 1
        if parent:
            r = self.q("SELECT revision FROM outlooks WHERE id=?", (parent,))
            rev = (r[0]["revision"] + 1) if r else 1
        return self.x("INSERT INTO outlooks (created, scope, horizon, title, summary, body, model, runs, gloom, revision,"
                      " parent) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (time.time(), scope, horizon, body.get("title", scope), body.get("summary", ""), json.dumps(body),
                       model, runs, gloom, rev, parent))

    def add_question(self, text, criteria, deadline, adverse=False, severity=1, outlook_id=None, kind="question") -> int:
        same = self.q("SELECT id FROM questions WHERE text=? AND deadline=? AND voided=0", (text, deadline))
        if same:
            if outlook_id:
                self.x("UPDATE questions SET outlook_id=? WHERE id=?", (outlook_id, same[0]["id"]))
            return same[0]["id"]
        return self.x("INSERT INTO questions (outlook_id, text, criteria, deadline, adverse, severity, created, kind) "
                      "VALUES (?,?,?,?,?,?,?,?)", (outlook_id, text, criteria, deadline, int(adverse), int(severity),
                                                   time.time(), kind))

    def add_forecast(self, qid, prob, rationale, model, runs) -> int:
        return self.x("INSERT INTO forecasts (question_id, created, prob, rationale, model, runs) VALUES (?,?,?,?,?,?)",
                      (qid, time.time(), float(prob), rationale, model, runs))

    def resolve(self, qid, outcome: bool, evidence: str = "") -> None:
        self.x("UPDATE questions SET resolved=?, resolved_at=?, evidence=? WHERE id=?",
               (int(outcome), time.time(), evidence, qid))

    def unresolve(self, qid) -> None:
        self.x("UPDATE questions SET resolved=NULL, resolved_at=NULL WHERE id=?", (qid,))

    def void(self, qid) -> None:
        self.x("UPDATE questions SET voided=1 WHERE id=?", (qid,))

    def record_scenario(self, outlook_id, label) -> None:
        self.x("UPDATE outlooks SET happened=? WHERE id=?", (label, outlook_id))

    # ----------------------------------------------------------- reading
    def outlooks(self):
        return self.q("SELECT * FROM outlooks ORDER BY created DESC")

    def outlook(self, oid):
        r = self.q("SELECT * FROM outlooks WHERE id=?", (oid,))
        return r[0] if r else None

    def questions(self, include_voided=False):
        rows = self.q("""SELECT q.*, (SELECT prob FROM forecasts f WHERE f.question_id=q.id ORDER BY created DESC
                         LIMIT 1) AS prob, (SELECT COUNT(*) FROM forecasts f WHERE f.question_id=q.id) AS revisions,
                         (SELECT rationale FROM forecasts f WHERE f.question_id=q.id ORDER BY created DESC LIMIT 1)
                         AS rationale FROM questions q """ + ("" if include_voided else "WHERE voided=0 ") +
                      "ORDER BY deadline")
        return rows

    def history(self, qid):
        return self.q("SELECT * FROM forecasts WHERE question_id=? ORDER BY created", (qid,))

    def questions_for(self, outlook_id):
        return [r for r in self.questions() if r["outlook_id"] == outlook_id]

    # ----------------------------------------------------------- scoring
    def scored(self):
        """One row per resolved question: the latest forecast made before it was resolved (counted once)."""
        out = []
        for r in self.q("SELECT * FROM questions WHERE resolved IS NOT NULL AND voided=0"):
            f = self.q("SELECT prob FROM forecasts WHERE question_id=? AND created<=? ORDER BY created DESC LIMIT 1",
                       (r["id"], r["resolved_at"] or time.time()))
            if f:
                out.append((f[0]["prob"], r["resolved"], bool(r["adverse"])))
        return out

    def track_record(self) -> dict:
        s = self.scored()
        n = len(s)
        res = {"resolved": n, "brier": None, "logloss": None, "gloom_bias": None, "calibration": []}
        if not n:
            return res
        res["brier"] = sum((p - o) ** 2 for p, o, _ in s) / n
        eps = 1e-4
        res["logloss"] = -sum(o * math.log(max(p, eps)) + (1 - o) * math.log(max(1 - p, eps)) for p, o, _ in s) / n
        adverse = [(p, o) for p, o, a in s if a]
        if adverse:
            res["gloom_bias"] = sum(p for p, _ in adverse) / len(adverse) - sum(o for _, o in adverse) / len(adverse)
            res["adverse_n"] = len(adverse)
        for lo in range(0, 100, 10):
            b = [(p, o) for p, o, _ in s if lo / 100 <= p < (lo + 10) / 100 or (lo == 90 and p == 1.0)]
            if b:
                res["calibration"].append((lo, len(b), sum(p for p, _ in b) / len(b), sum(o for _, o in b) / len(b)))
        return res

    def summary(self) -> dict:
        qs = self.questions()
        today = date.today().isoformat()
        open_ = [r for r in qs if r["resolved"] is None]
        due = [r for r in open_ if r["deadline"] and r["deadline"] <= today]
        upcoming = sorted((r for r in open_ if r["deadline"] and r["deadline"] > today), key=lambda r: r["deadline"])
        latest = self.q("SELECT gloom FROM outlooks ORDER BY created DESC LIMIT 5")
        tr = self.track_record()
        return {"open": len(open_), "due": len(due), "resolved": tr["resolved"], "brier": tr["brier"],
                "gloom": (sum(r["gloom"] for r in latest) / len(latest)) if latest else None,
                "next": f"{upcoming[0]['deadline']} — {upcoming[0]['text'][:60]}" if upcoming else ""}

    def top_risks(self, n=8):
        rows = [r for r in self.questions() if r["resolved"] is None and r["adverse"] and r["prob"] is not None]
        rows.sort(key=lambda r: r["prob"] * r["severity"], reverse=True)
        return rows[:n]

    # ----------------------------------------------------------- news
    def add_news(self, items) -> int:
        with self.lock:
            before = self.db.total_changes
            self.db.executemany("INSERT OR IGNORE INTO news VALUES (?,?,?,?,?,?,?,?)", items)
            self.db.commit()
            return self.db.total_changes - before

    def news(self, scope=None, days=30, limit=500):
        since = time.time() - days * 86400
        if scope and scope != "All":
            return self.q("SELECT * FROM news WHERE published>=? AND scope=? ORDER BY published DESC LIMIT ?",
                          (since, scope, limit))
        return self.q("SELECT * FROM news WHERE published>=? ORDER BY published DESC LIMIT ?", (since, limit))

    def prune_news(self, days=120):
        self.x("DELETE FROM news WHERE published < ?", (time.time() - days * 86400,))

    def add_briefing(self, title, body):
        return self.x("INSERT INTO briefings (created, title, body) VALUES (?,?,?)", (time.time(), title, body))

    def briefings(self):
        return self.q("SELECT * FROM briefings ORDER BY created DESC")


def ics(rows) -> str:
    """Deadlines as an iCalendar file."""
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Sibyl Suite//Forecast//EN"]
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    for r in rows:
        if not r["deadline"]:
            continue
        d = r["deadline"].replace("-", "")
        nd = (date.fromisoformat(r["deadline"]) + timedelta(days=1)).isoformat().replace("-", "")
        text = r["text"].replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", " ")
        prob = f" ({r['prob'] * 100:.0f}%)" if r["prob"] is not None else ""
        out += ["BEGIN:VEVENT", f"UID:sibyl-q{r['id']}@local", f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{d}",
                f"DTEND;VALUE=DATE:{nd}", f"SUMMARY:{text[:200]}{prob}", "END:VEVENT"]
    out.append("END:VCALENDAR")
    return "\r\n".join(out) + "\r\n"
