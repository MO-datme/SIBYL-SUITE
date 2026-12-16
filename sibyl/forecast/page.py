"""Forecast workspace: a pessimism-first, honestly scored news forecasting desk on a local model."""
from __future__ import annotations

import html
import time
import webbrowser
from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QTextCharFormat
from PySide6.QtWidgets import (QAbstractItemView, QCalendarWidget, QComboBox, QDateEdit, QFileDialog,
                               QGridLayout, QHeaderView, QInputDialog, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QPlainTextEdit, QSpinBox, QSplitter, QTableWidget, QTableWidgetItem, QTabWidget,
                               QTextBrowser, QWidget)

from sibyl.core import theme, ui
from sibyl.core.icons import icon
from sibyl.core.worker import run_async
from sibyl.forecast import engine, feeds, llm
from sibyl.forecast.db import Ledger, ics
from sibyl.shell.base import WorkspaceBase

METHODS = """
<h2>How the forecast desk works</h2>
<p><b>Pessimistic about what it examines, neutral about what it predicts.</b> Every outlook must include adverse and
tail-risk scenarios rated for severity, a pre-mortem, and early-warning signposts. Risks are ranked by chance ×
severity, and reports lead with the bad news. But probabilities are kept neutral: an outlook made only of bad
scenarios is rejected, scenario probabilities must add up to 100%, independent runs are averaged in code (never by
the model), and the prompts forbid inflating adverse odds.</p>
<h3>Broad outlooks</h3>
<p>A scope (for example <i>Crises &amp; disasters</i>) and a horizon become 3–4 mutually exclusive scenarios, 4–8
dated yes/no signposts with exact resolution criteria, the key drivers and a pre-mortem. Further independent runs
re-estimate the same scenarios and signposts; the app averages scenario probabilities and takes the median for
signposts. Signposts go into the ledger, so the outlook is scored as they resolve.</p>
<h3>Gloom index</h3>
<p>From −100 (stabilising) to +100 (adverse): the probability-weighted severity of the scenarios, positive for
adverse ones and negative for the rest.</p>
<h3>Keeping score</h3>
<p><b>Brier score</b>: the mean squared gap between the forecast probability and what happened (0 is perfect,
0.25 is what always saying 50% earns). <b>Log loss</b> punishes confident mistakes harder. <b>Gloom bias</b>
compares the average probability given to adverse outcomes with how often they happened: positive means too gloomy.
A question re-forecast several times counts once, using the last forecast made before it was resolved.</p>
<h3>What it will not claim</h3>
<p>The model reads cached headline excerpts and cannot verify them. Motives and links between events are hypotheses.
Nothing here is financial, legal or safety advice. There is no cloud model: everything runs on your computer.</p>
"""


class Bridge(QObject):
    progress = Signal(str)


def table(headers, stretch_col=None):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().hide()
    t.setShowGrid(False)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSortingEnabled(True)
    t.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    t.stretch_col = stretch_col
    if stretch_col is not None:
        t.horizontalHeader().setSectionResizeMode(stretch_col, QHeaderView.Stretch)
    return t


def pct(p):
    return "—" if p is None else f"{p * 100:.0f}%"


class Item(QTableWidgetItem):
    """Sorts by a hidden key."""

    def __init__(self, text, key=None):
        super().__init__(text)
        self.key = key if key is not None else text

    def __lt__(self, other):
        try:
            return self.key < other.key
        except TypeError:
            return str(self.key) < str(other.key)


class ForecastWorkspace(WorkspaceBase):
    COMMANDS = [("Broad outlook", "run_outlook"), ("Refresh news", "refresh_news"),
                ("Ask a forecasting question", "tab:2"), ("Open forecast ledger", "tab:3"),
                ("Forecast calendar", "tab:4"), ("Export forecast calendar", "export_ics"),
                ("Forecast model settings", "tab:6")]

    def __init__(self, shell=None):
        super().__init__(shell)
        self.ledger = Ledger()
        self.bridge = Bridge()
        self.bridge.progress.connect(self._progress)
        self.busy = False

        page = ui.Page("Forecast", "Mostly cloudy, with a chance of being right. Forecasts from the news, scored "
                                   "honestly, on a model running on your own computer.")
        self.setLayout(ui.vbox(page))
        self.scope = QComboBox()
        self.scope.addItems(feeds.SCOPES)
        self.horizon = QComboBox()
        for d in (30, 60, 90, 180, 365):
            self.horizon.addItem(f"{d} days", d)
        self.horizon.setCurrentIndex(2)
        self.outlook_btn = ui.button("Broad outlook", "sparkle", self.run_outlook, primary=True)
        self.refresh_btn = ui.button("Refresh news", "refresh", self.refresh_news)
        self.status = ui.label("", "Muted", wrap=True)
        self.model_badge = ui.Badge("Model: not checked")
        page.header.add(self.model_badge)
        self.status.setMinimumWidth(200)
        page.add(ui.hbox(self.scope, self.horizon, self.outlook_btn, self.refresh_btn, 8, self.status, "stretch"))

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._dashboard(), "Dashboard")
        self.tabs.addTab(self._outlooks(), "Outlooks")
        self.tabs.addTab(self._ask(), "Ask a question")
        self.tabs.addTab(self._ledger(), "Ledger")
        self.tabs.addTab(self._calendar(), "Calendar")
        self.tabs.addTab(self._news(), "News")
        self.tabs.addTab(self._settings(), "Settings")
        methods = QTextBrowser()
        methods.setHtml(METHODS)
        self.tabs.addTab(methods, "Methods")
        self.tabs.currentChanged.connect(lambda _: self.reload())
        page.add(self.tabs, stretch=1)
        self.auto = QTimer(self, timeout=self.refresh_news)
        self._auto_changed()
        self.reload()
        QTimer.singleShot(500, self.check_model)

    # ================================================================ tabs
    def _dashboard(self):
        w = QWidget()
        self.d_gloom = ui.StatTile("Gloom index", "—", "−100 stabilising · +100 adverse")
        self.d_open = ui.StatTile("Open forecasts", "0")
        self.d_due = ui.StatTile("Due for resolution", "0")
        self.d_brier = ui.StatTile("Brier score", "—", "0 is perfect · 0.25 = always 50%")
        self.d_risks = table(["Risk", "Chance", "Severity", "Chance × severity", "Deadline"], 0)
        self.d_upcoming = table(["Deadline", "Question", "Chance"], 1)
        self.d_track = ui.label("", "Muted", wrap=True)
        risks = ui.Card("Top open risks", "Adverse outcomes ranked by chance × severity. Bad news first.")
        risks.add(self.d_risks)
        upc = ui.Card("Coming up and due")
        upc.add(self.d_upcoming)
        track = ui.Card("Track record")
        track.add(self.d_track)
        grid = QGridLayout()
        grid.setSpacing(12)
        grid.addWidget(risks, 0, 0)
        grid.addWidget(upc, 0, 1)
        grid.addWidget(track, 1, 0, 1, 2)
        grid.setRowStretch(0, 1)
        w.setLayout(ui.vbox(ui.hbox(self.d_gloom, self.d_open, self.d_due, self.d_brier), grid,
                            margins=(0, 12, 0, 0)))
        self.d_risks.cellDoubleClicked.connect(lambda r, c: self._open_question_from(self.d_risks, r))
        self.d_upcoming.cellDoubleClicked.connect(lambda r, c: self._open_question_from(self.d_upcoming, r))
        return w

    def _outlooks(self):
        split = QSplitter()
        self.o_list = QListWidget()
        self.o_list.currentItemChanged.connect(lambda *_: self._show_outlook())
        self.o_view = QTextBrowser()
        self.o_view.setOpenExternalLinks(True)
        right = QWidget()
        self.o_revise = ui.button("Revise with fresh news", "refresh", self.revise_outlook)
        self.o_happened = ui.button("Record what happened…", "check", self.record_happened)
        self.o_export = ui.button("Export Markdown", "export", self.export_outlook)
        right.setLayout(ui.vbox(ui.hbox(self.o_revise, self.o_happened, self.o_export, "stretch"), self.o_view))
        split.addWidget(self.o_list)
        split.addWidget(right)
        split.setSizes([300, 900])
        w = QWidget()
        w.setLayout(ui.vbox(split, margins=(0, 12, 0, 0)))
        return w

    def _ask(self):
        w = QWidget()
        self.a_q = QLineEdit()
        self.a_q.setPlaceholderText("Will … happen by the deadline?")
        self.a_crit = QPlainTextEdit()
        self.a_crit.setPlaceholderText("Resolves YES if … (be exact: who reports it, what counts)")
        self.a_crit.setMaximumHeight(90)
        self.a_date = QDateEdit(QDate.currentDate().addDays(60))
        self.a_date.setCalendarPopup(True)
        self.a_go = ui.button("Forecast it", "target", self.ask_question, primary=True)
        self.a_result = QTextBrowser()
        card = ui.Card("A yes/no question", "Clear questions with dated, checkable criteria score best.")
        card.add(self.a_q, self.a_crit, ui.hbox(ui.label("Deadline"), self.a_date, "stretch", self.a_go))
        w.setLayout(ui.vbox(card, self.a_result, margins=(0, 12, 0, 0)))
        return w

    def _ledger(self):
        w = QWidget()
        self.l_filter = ui.Segmented([("all", "All"), ("open", "Open"), ("due", "Due"), ("resolved", "Resolved"),
                                      ("risks", "Top risks"), ("signposts", "Signposts")], "open")
        self.l_filter.changed.connect(lambda _: self._fill_ledger())
        self.l_search = QLineEdit()
        self.l_search.setPlaceholderText("Search questions…")
        self.l_search.textChanged.connect(lambda _: self._fill_ledger())
        self.l_table = table(["#", "Question", "Deadline", "Chance", "Adverse", "Severity", "Revisions", "Outcome"], 1)
        self.l_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.l_table.customContextMenuRequested.connect(self._ledger_menu)
        self.l_table.cellDoubleClicked.connect(lambda r, c: self._open_question_from(self.l_table, r))
        self.l_detail = QTextBrowser()
        self.l_detail.setMaximumHeight(170)
        self.l_table.itemSelectionChanged.connect(self._ledger_detail)
        actions = ui.hbox(ui.button("Resolved: yes", "check", lambda: self._resolve(True)),
                          ui.button("Resolved: no", "x", lambda: self._resolve(False)),
                          ui.button("Re-forecast", "refresh", self._reforecast),
                          ui.button("Mark bad news…", "info", self._mark_bad_news), "stretch",
                          ui.button("Export calendar (.ics)", "calendar", self.export_ics))
        w.setLayout(ui.vbox(ui.hbox(self.l_filter, self.l_search), self.l_table, actions, self.l_detail,
                            margins=(0, 12, 0, 0)))
        return w

    def _calendar(self):
        w = QWidget()
        self.cal = QCalendarWidget()
        self.cal.setGridVisible(False)
        self.cal.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        self.cal.selectionChanged.connect(self._cal_day)
        self.cal_list = QListWidget()
        self.cal_list.itemDoubleClicked.connect(lambda it: self._open_question(it.data(Qt.UserRole)))
        split = QSplitter()
        split.addWidget(self.cal)
        right = QWidget()
        self.cal_title = ui.label("", "SectionTitle")
        right.setLayout(ui.vbox(self.cal_title, self.cal_list,
                                ui.hbox("stretch", ui.button("Export calendar (.ics)", "calendar", self.export_ics))))
        split.addWidget(right)
        split.setSizes([600, 500])
        w.setLayout(ui.vbox(split, margins=(0, 12, 0, 0)))
        return w

    def _news(self):
        w = QWidget()
        self.n_scope = QComboBox()
        self.n_scope.addItems(["All"] + feeds.SCOPES)
        self.n_scope.currentIndexChanged.connect(lambda _: self._fill_news())
        self.n_search = QLineEdit()
        self.n_search.setPlaceholderText("Filter headlines…")
        self.n_search.textChanged.connect(lambda _: self._fill_news())
        self.n_table = table(["Published", "Source", "Headline"], 2)
        self.n_table.cellDoubleClicked.connect(self._open_news)
        self.n_note = ui.label("", "Faint")
        self.n_brief = ui.button("Write a briefing", "news", self.write_briefing,
                                 tip="Summarise the filtered headlines into a saved briefing")
        w.setLayout(ui.vbox(ui.hbox(self.n_scope, self.n_search, self.n_brief), self.n_table, self.n_note,
                            margins=(0, 12, 0, 0)))
        return w

    def _settings(self):
        w = QWidget()
        self.s_server = QLineEdit(llm.prefs.get("server"))
        self.s_model = QComboBox()
        self.s_model.setEditable(True)
        self.s_model.setCurrentText(llm.prefs.get("model"))
        self.s_ctx = QComboBox()
        for c in (4096, 8192, 16384, 32768, 65536):
            self.s_ctx.addItem(f"{c // 1024}K tokens", c)
        self.s_ctx.setCurrentIndex(max(0, self.s_ctx.findData(llm.prefs.get("context"))))
        self.s_runs = QSpinBox()
        self.s_runs.setRange(1, 9)
        self.s_runs.setValue(int(llm.prefs.get("runs")))
        self.s_timeout = QSpinBox()
        self.s_timeout.setRange(60, 3600)
        self.s_timeout.setSuffix(" s")
        self.s_timeout.setValue(int(llm.prefs.get("timeout")))
        self.s_auto = QComboBox()
        for label, mins in (("Never (only when I press Refresh)", 0), ("Every hour", 60), ("Every 3 hours", 180)):
            self.s_auto.addItem(label, mins)
        self.s_auto.setCurrentIndex(max(0, self.s_auto.findData(feeds.prefs.get("auto", 0))))
        save = ui.button("Save", "check", self.save_settings, primary=True)
        connect = ui.button("Connect", "refresh", self.check_model)
        model = ui.Card("Model", "Any OpenAI-compatible server on this computer: LM Studio (default, "
                                 "http://127.0.0.1:1234/v1), Ollama (http://127.0.0.1:11434/v1) or llama.cpp.")
        g = QGridLayout()
        for r, (lab, wid) in enumerate((("Server", self.s_server), ("Model", self.s_model), ("Context", self.s_ctx),
                                        ("Independent runs", self.s_runs), ("Time limit per call", self.s_timeout),
                                        ("Refresh news", self.s_auto))):
            g.addWidget(ui.label(lab), r, 0)
            g.addWidget(wid, r, 1)
        g.setColumnStretch(1, 1)
        model.add(g, ui.hbox(connect, save, "stretch"),
                  ui.label("Set Context to the length the model was loaded with. More runs give steadier "
                           "probabilities but take longer.", "Faint", wrap=True))
        fd = ui.Card("News feeds", "Untick a feed to skip it. Add any RSS or Atom feed.")
        self.f_list = QListWidget()
        self._fill_feeds()
        fd.add(self.f_list, ui.hbox(ui.button("Add feed…", "plus", self.add_feed),
                                    ui.button("Remove", "minus", self.remove_feed), "stretch"))
        w.setLayout(ui.hbox(model, fd, margins=(0, 12, 0, 0)))
        return w

    # ================================================================ data → views
    def reload(self):
        i = self.tabs.currentIndex()
        if i == 0:
            self._fill_dashboard()
        elif i == 1:
            self._fill_outlooks()
        elif i == 3:
            self._fill_ledger()
        elif i == 4:
            self._fill_calendar()
        elif i == 5:
            self._fill_news()

    def _fill_dashboard(self):
        s = self.ledger.summary()
        tr = self.ledger.track_record()
        self.d_gloom.set("—" if s["gloom"] is None else f"{s['gloom']:+.0f}",
                         "No outlooks yet" if s["gloom"] is None else
                         ("Leaning adverse" if s["gloom"] > 15 else "Leaning stable" if s["gloom"] < -15 else "Mixed"))
        self.d_open.set(str(s["open"]))
        self.d_due.set(str(s["due"]), "Resolve them in the Ledger" if s["due"] else "")
        self.d_brier.set("—" if tr["brier"] is None else f"{tr['brier']:.3f}",
                         f"over {tr['resolved']} resolved" if tr["resolved"] else "Nothing resolved yet")
        risks = self.ledger.top_risks()
        self._fill_table(self.d_risks, [(r["id"], [r["text"], Item(pct(r["prob"]), r["prob"]),
                                                   Item(str(r["severity"]), r["severity"]),
                                                   Item(f"{r['prob'] * r['severity']:.2f}", r["prob"] * r["severity"]),
                                                   r["deadline"]]) for r in risks])
        today = date.today().isoformat()
        rows = [r for r in self.ledger.questions() if r["resolved"] is None and r["deadline"]][:12]
        self._fill_table(self.d_upcoming, [(r["id"], [("⚠ " if r["deadline"] <= today else "") + r["deadline"],
                                                      r["text"], Item(pct(r["prob"]), r["prob"])]) for r in rows])
        lines = []
        if tr["resolved"]:
            lines.append(f"<b>Brier</b> {tr['brier']:.3f} · <b>log loss</b> {tr['logloss']:.3f} over "
                         f"{tr['resolved']} resolved questions (each counted once).")
            if tr["gloom_bias"] is not None:
                gb = tr["gloom_bias"]
                lines.append(f"<b>Gloom bias</b> {gb * 100:+.0f} points over {tr['adverse_n']} adverse questions: "
                             + ("forecasts have been too gloomy." if gb > 0.05 else
                                "not gloomy enough." if gb < -0.05 else "about right."))
            if tr["calibration"]:
                cal = " · ".join(f"{lo}–{lo + 10}%: said {p * 100:.0f}%, happened {o * 100:.0f}% (n={n})"
                                 for lo, n, p, o in tr["calibration"])
                lines.append(f"<b>Calibration</b> {cal}")
            if tr["resolved"] < 40:
                lines.append("<span style='color:gray'>Fewer than 40 resolved questions: treat these numbers as "
                             "early.</span>")
        else:
            lines.append("No resolved forecasts yet. When a deadline passes, resolve the question in the Ledger and "
                         "your track record appears here.")
        self.d_track.setText("<br>".join(lines))

    def _fill_table(self, t, rows):
        t.setSortingEnabled(False)
        t.setRowCount(len(rows))
        for r, (qid, cells) in enumerate(rows):
            for c, v in enumerate(cells):
                it = v if isinstance(v, QTableWidgetItem) else Item(str(v))
                it.setData(Qt.UserRole, qid)
                t.setItem(r, c, it)
        t.setSortingEnabled(True)
        t.resizeColumnsToContents()
        t.horizontalHeader().setStretchLastSection(False)
        if getattr(t, "stretch_col", None) is not None:
            t.horizontalHeader().setSectionResizeMode(t.stretch_col, QHeaderView.Stretch)

    def _fill_outlooks(self):
        cur = self.o_list.currentItem().data(Qt.UserRole) if self.o_list.currentItem() else None
        self.o_list.clear()
        for o in self.ledger.outlooks():
            it = QListWidgetItem(f"{o['title']}\n{time.strftime('%d %b %Y', time.localtime(o['created']))} · "
                                 f"{o['scope']} · gloom {o['gloom']:+.0f}" + (f" · rev {o['revision']}" if o["revision"] > 1 else ""))
            it.setData(Qt.UserRole, o["id"])
            self.o_list.addItem(it)
            if o["id"] == cur:
                self.o_list.setCurrentItem(it)
        if self.o_list.count() and not self.o_list.currentItem():
            self.o_list.setCurrentRow(0)
        if not self.o_list.count():
            self.o_view.setHtml("<h3>No outlooks yet</h3><p>Choose a scope and horizon above, press <b>Refresh "
                                "news</b>, then <b>Broad outlook</b>.</p>")

    def _outlook_html(self, o) -> str:
        import json
        b = json.loads(o["body"])
        t = theme.tokens()
        out = [f"<h2>{html.escape(b.get('title', ''))}</h2>",
               f"<p style='color:{t.muted}'>{o['scope']} · next {o['horizon']} days from "
               f"{time.strftime('%d %b %Y', time.localtime(o['created']))} · model {html.escape(o['model'] or '?')} · "
               f"{o['runs']} runs · revision {o['revision']}</p>",
               f"<p>{html.escape(b.get('summary', ''))}</p>",
               f"<p><b>Gloom index {o['gloom']:+.0f}</b></p>"]
        sc = sorted(b.get("scenarios", []), key=lambda x: (not x["adverse"], -x["probability"]))
        out.append("<h3>Scenarios (bad news first)</h3><table cellpadding=5 width='100%'>")
        for x in sc:
            col = t.bad if x["adverse"] else t.good
            bar = int(x["probability"] * 100)
            happened = " ✔ happened" if o["happened"] == x["label"] else ""
            out.append(f"<tr><td width='14%'><b style='color:{col}'>{x['probability'] * 100:.0f}%</b></td>"
                       f"<td><b>{html.escape(x['label'])}</b>{happened} · "
                       f"{'adverse' if x['adverse'] else 'not adverse'}, severity {x['severity']}/5<br>"
                       f"<span style='color:{t.muted}'>{html.escape(x['description'])}</span><br>"
                       f"<span style='background:{col}'>{'&nbsp;' * max(1, bar // 2)}</span></td></tr>")
        out.append("</table><h3>Signposts</h3><ul>")
        qs = {q["text"]: q for q in self.ledger.questions_for(o["id"])}
        for sp in b.get("signposts", []):
            q = qs.get(sp["question"])
            state = ""
            if q is not None and q["resolved"] is not None:
                state = " — resolved " + ("YES" if q["resolved"] else "NO")
            out.append(f"<li><b>{sp['probability'] * 100:.0f}%</b> {html.escape(sp['question'])} "
                       f"<span style='color:{t.muted}'>(by {sp['deadline']}; {html.escape(sp['criteria'])})"
                       f"{state}</span></li>")
        out.append("</ul><h3>Key drivers</h3><ul>" + "".join(f"<li>{html.escape(d)}</li>" for d in b.get("drivers", []))
                   + "</ul>")
        out.append(f"<h3>Pre-mortem</h3><p>{html.escape(b.get('premortem', ''))}</p>")
        ev = b.get("evidence", {})
        if ev:
            out.append(f"<p style='color:{t.faint}'>Evidence: {ev.get('used')} of {ev.get('matching')} matching "
                       f"recent headlines from {ev.get('sources')} sources.</p>")
        return "".join(out)

    def _show_outlook(self):
        it = self.o_list.currentItem()
        if not it:
            return
        o = self.ledger.outlook(it.data(Qt.UserRole))
        if o:
            self.o_view.setHtml(self._outlook_html(o))

    def _ledger_rows(self):
        f = self.l_filter.value()
        words = self.l_search.text().lower().split()
        today = date.today().isoformat()
        rows = self.ledger.questions()
        if f == "open":
            rows = [r for r in rows if r["resolved"] is None]
        elif f == "due":
            rows = [r for r in rows if r["resolved"] is None and r["deadline"] and r["deadline"] <= today]
        elif f == "resolved":
            rows = [r for r in rows if r["resolved"] is not None]
        elif f == "risks":
            rows = self.ledger.top_risks(50)
        elif f == "signposts":
            rows = [r for r in rows if r["kind"] == "signpost"]
        return [r for r in rows if all(w in r["text"].lower() for w in words)]

    def _fill_ledger(self):
        rows = self._ledger_rows()
        self._fill_table(self.l_table, [(r["id"], [
            Item(str(r["id"]), r["id"]), r["text"], r["deadline"] or "", Item(pct(r["prob"]), r["prob"] or 0),
            "yes" if r["adverse"] else "", Item(str(r["severity"]), r["severity"]), Item(str(r["revisions"]), r["revisions"]),
            "" if r["resolved"] is None else ("YES" if r["resolved"] else "NO")]) for r in rows])
        self.l_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)

    def _selected_qid(self, t=None):
        t = t or self.l_table
        r = t.currentRow()
        it = t.item(r, 0) if r >= 0 else None
        return it.data(Qt.UserRole) if it else None

    def _ledger_detail(self):
        qid = self._selected_qid()
        if qid is None:
            return
        q = next((r for r in self.ledger.questions() if r["id"] == qid), None)
        if not q:
            return
        hist = self.ledger.history(qid)
        lines = [f"<b>{html.escape(q['text'])}</b>", f"Resolves YES if: {html.escape(q['criteria'] or '—')} · "
                 f"deadline {q['deadline']}",
                 "History: " + " → ".join(f"{h['prob'] * 100:.0f}% ({time.strftime('%d %b', time.localtime(h['created']))})"
                                          for h in hist)]
        if q["rationale"]:
            lines.append(f"<span style='color:gray'>{html.escape(q['rationale'])}</span>")
        if q["evidence"]:
            lines.append(f"Resolution evidence: {html.escape(q['evidence'])}")
        self.l_detail.setHtml("<br>".join(lines))

    def _fill_calendar(self):
        self.cal.setDateTextFormat(QDate(), QTextCharFormat())
        fmt = QTextCharFormat()
        fmt.setBackground(QColor(theme.tokens().accent).darker(160) if theme.tokens().mode == "dark"
                          else QColor(theme.tokens().accent).lighter(170))
        fmt.setFontWeight(700)
        self._by_day = {}
        for r in self.ledger.questions():
            if r["deadline"]:
                self._by_day.setdefault(r["deadline"], []).append(r)
                self.cal.setDateTextFormat(QDate.fromString(r["deadline"], "yyyy-MM-dd"), fmt)
        self._cal_day()

    def _cal_day(self):
        d = self.cal.selectedDate().toString("yyyy-MM-dd")
        self.cal_title.setText(self.cal.selectedDate().toString("dddd d MMMM yyyy"))
        self.cal_list.clear()
        for r in getattr(self, "_by_day", {}).get(d, []):
            state = "open" if r["resolved"] is None else ("YES" if r["resolved"] else "NO")
            it = QListWidgetItem(f"{pct(r['prob'])}  ·  {r['text']}  ·  {state}")
            it.setData(Qt.UserRole, r["id"])
            self.cal_list.addItem(it)
        if not self.cal_list.count():
            self.cal_list.addItem("No deadlines on this day.")

    def _fill_news(self):
        scope = self.n_scope.currentText()
        words = self.n_search.text().lower().split()
        rows = [r for r in self.ledger.news(scope, days=30) if all(w in (r["title"] + r["summary"]).lower() for w in words)]
        self.n_rows = rows
        self.n_table.setSortingEnabled(False)
        self.n_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            self.n_table.setItem(i, 0, Item(time.strftime("%d %b %H:%M", time.localtime(r["published"])), r["published"]))
            self.n_table.setItem(i, 1, Item(r["feed"]))
            it = Item(r["title"])
            it.setToolTip(r["summary"])
            it.setData(Qt.UserRole, r["link"])
            self.n_table.setItem(i, 2, it)
        self.n_table.setSortingEnabled(True)
        self.n_table.resizeColumnToContents(0)
        self.n_table.resizeColumnToContents(1)
        total = len(self.ledger.news(None, days=30, limit=100000))
        self.n_note.setText(f"{len(rows)} headlines shown · {total} in the last 30 days · double-click to open in "
                            "your browser")

    def _fill_feeds(self):
        self.f_list.clear()
        for name, scope, url, on in feeds.feeds():
            it = QListWidgetItem(f"{name}  ·  {scope}")
            it.setToolTip(url)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if on else Qt.Unchecked)
            self.f_list.addItem(it)

    # ================================================================ actions
    def _progress(self, text):
        self.status.setText(text)

    def _set_busy(self, busy, text=""):
        self.busy = busy
        for b in (self.outlook_btn, self.refresh_btn, self.a_go, self.o_revise):
            b.setEnabled(not busy)
        if text:
            self.status.setText(text)

    def check_model(self):
        def done(models):
            self.s_model.clear()
            self.s_model.addItems(models)
            if llm.prefs.get("model") in models:
                self.s_model.setCurrentText(llm.prefs.get("model"))
            self.model_badge.setText(f"Model: {llm.prefs.get('model') or (models[0] if models else 'none loaded')}")
            self.model_badge.set_tone("good" if models else "warn")

        def fail(e):
            self.model_badge.setText("Model server offline")
            self.model_badge.set_tone("warn")
            self.model_badge.setToolTip(str(e))

        run_async(llm.list_models, done, fail)

    def save_settings(self):
        server = self.s_server.text().strip()
        try:
            llm._local_only(server)
        except llm.ModelError as e:
            ui.toast(str(e), 6000)
            return
        llm.prefs.update(server=server, model=self.s_model.currentText().strip(), context=self.s_ctx.currentData(),
                         runs=self.s_runs.value(), timeout=self.s_timeout.value())
        fl = feeds.feeds()
        for i in range(self.f_list.count()):
            if i < len(fl):
                n, s, u, _ = fl[i]
                fl[i] = (n, s, u, self.f_list.item(i).checkState() == Qt.Checked)
        feeds.prefs.update(feeds=[list(f) for f in fl], auto=self.s_auto.currentData())
        self._auto_changed()
        ui.toast("Forecast settings saved.")
        self.check_model()

    def _auto_changed(self):
        mins = int(feeds.prefs.get("auto", 0) or 0)
        if mins:
            self.auto.start(mins * 60_000)
        else:
            self.auto.stop()

    def add_feed(self):
        url, ok = QInputDialog.getText(self, "Add feed", "Feed address (RSS or Atom)")
        if not ok or not url.startswith(("http://", "https://")):
            return
        name, ok = QInputDialog.getText(self, "Add feed", "Name", text=url.split("/")[2])
        if not ok:
            return
        scope, ok = QInputDialog.getItem(self, "Add feed", "Scope", feeds.SCOPES, 0, False)
        if ok:
            fl = [list(f) for f in feeds.feeds()] + [[name, scope, url, True]]
            feeds.prefs.set("feeds", fl)
            self._fill_feeds()

    def remove_feed(self):
        r = self.f_list.currentRow()
        if r >= 0:
            fl = [list(f) for f in feeds.feeds()]
            del fl[r]
            feeds.prefs.set("feeds", fl)
            self._fill_feeds()

    def refresh_news(self):
        if self.busy:
            return
        self._set_busy(True, "Fetching headlines…")

        def work():
            return feeds.refresh(self.ledger, lambda i, n, name: self.bridge.progress.emit(
                f"Fetching {name} ({i + 1} of {n})…"))

        def done(res):
            added, errors = res
            self._set_busy(False, f"{added} new headlines." + (f" {len(errors)} feeds failed: " +
                                                               "; ".join(errors[:3]) if errors else ""))
            self.reload()

        run_async(work, done, lambda e: self._set_busy(False, f"Refresh failed: {e}"))

    def run_outlook(self, parent=None):
        if self.busy:
            return
        scope, horizon = self.scope.currentText(), self.horizon.currentData()
        runs = int(llm.prefs.get("runs"))
        if parent:
            o = self.ledger.outlook(parent)
            scope, horizon = o["scope"], o["horizon"]
        self._set_busy(True, f"Forecasting {scope}…")
        t0 = time.time()

        def done(oid):
            self._set_busy(False, f"Outlook ready in {time.time() - t0:.0f} s.")
            self.tabs.setCurrentIndex(1)
            self._fill_outlooks()
            for i in range(self.o_list.count()):
                if self.o_list.item(i).data(Qt.UserRole) == oid:
                    self.o_list.setCurrentRow(i)

        run_async(lambda: engine.broad_outlook(self.ledger, scope, horizon, runs, self.bridge.progress.emit, parent),
                  done, lambda e: self._set_busy(False, f"Could not finish the outlook: {e}"))

    def revise_outlook(self):
        it = self.o_list.currentItem()
        if it:
            self.run_outlook(parent=it.data(Qt.UserRole))

    def record_happened(self):
        import json
        it = self.o_list.currentItem()
        if not it:
            return
        o = self.ledger.outlook(it.data(Qt.UserRole))
        labels = [x["label"] for x in json.loads(o["body"]).get("scenarios", [])]
        label, ok = QInputDialog.getItem(self, "What happened?", "Which scenario happened?", labels, 0, False)
        if ok:
            self.ledger.record_scenario(o["id"], label)
            self._show_outlook()

    def export_outlook(self):
        it = self.o_list.currentItem()
        if not it:
            return
        o = self.ledger.outlook(it.data(Qt.UserRole))
        from PySide6.QtGui import QTextDocument
        doc = QTextDocument()
        doc.setHtml(self._outlook_html(o))
        f, _ = QFileDialog.getSaveFileName(self, "Export outlook", f"outlook-{o['id']}.md", "Markdown (*.md);;Text (*.txt)")
        if f:
            Path(f).write_text(doc.toMarkdown() if f.endswith(".md") else doc.toPlainText(), encoding="utf-8")
            ui.toast("Exported.")

    def ask_question(self, qid=None, text=None, criteria=None, deadline=None):
        if self.busy:
            return
        text = text or self.a_q.text().strip()
        criteria = criteria if criteria is not None else self.a_crit.toPlainText().strip()
        deadline = deadline or self.a_date.date().toString("yyyy-MM-dd")
        if not text:
            ui.toast("Write a yes/no question first.")
            return
        if deadline <= date.today().isoformat():
            ui.toast("Choose a deadline in the future.")
            return
        runs = int(llm.prefs.get("runs"))
        self._set_busy(True, "Forecasting…")

        def done(qid):
            self._set_busy(False, "Forecast recorded in the ledger.")
            q = next(r for r in self.ledger.questions() if r["id"] == qid)
            self.a_result.setHtml(f"<h2>{pct(q['prob'])}</h2><p><b>{html.escape(q['text'])}</b> by {q['deadline']}"
                                  f"</p><p>{html.escape(q['rationale'] or '').replace(chr(10), '<br>')}</p>")
            self.reload()

        run_async(lambda: engine.ask(self.ledger, text, criteria, deadline, runs, self.scope.currentText(),
                                     self.bridge.progress.emit, qid), done,
                  lambda e: self._set_busy(False, f"Could not forecast: {e}"))

    def _resolve(self, outcome):
        qid = self._selected_qid()
        if qid is None:
            return
        ev, ok = QInputDialog.getText(self, "Resolve", "Evidence (a link or a note), optional")
        if ok:
            self.ledger.resolve(qid, outcome, ev)
            self._fill_ledger()

    def _reforecast(self):
        qid = self._selected_qid()
        q = next((r for r in self.ledger.questions() if r["id"] == qid), None)
        if q and q["resolved"] is None:
            self.ask_question(qid, q["text"], q["criteria"] or "", q["deadline"])

    def _mark_bad_news(self):
        qid = self._selected_qid()
        if qid is None:
            return
        q = next(r for r in self.ledger.questions() if r["id"] == qid)
        sev, ok = QInputDialog.getInt(self, "Mark bad news", "If YES happens, how bad is it? (1 mild … 5 severe)",
                                      q["severity"] or 3, 1, 5)
        if ok:
            self.ledger.x("UPDATE questions SET adverse=1, severity=? WHERE id=?", (sev, qid))
            self._fill_ledger()

    def _ledger_menu(self, pos):
        qid = self._selected_qid()
        if qid is None:
            return
        m = QMenu(self)
        m.addAction(icon("check"), "Resolved: yes", lambda: self._resolve(True))
        m.addAction(icon("x"), "Resolved: no", lambda: self._resolve(False))
        m.addAction(icon("refresh"), "Undo resolution", lambda: (self.ledger.unresolve(qid), self._fill_ledger()))
        m.addAction(icon("refresh"), "Re-forecast", self._reforecast)
        m.addAction(icon("info"), "Mark bad news…", self._mark_bad_news)
        m.addSeparator()
        m.addAction(icon("trash"), "Void (ambiguous question; kept but not scored)",
                    lambda: (self.ledger.void(qid), self._fill_ledger()))
        m.exec(self.l_table.viewport().mapToGlobal(pos))

    def _open_question_from(self, t, r):
        it = t.item(r, 0)
        if it:
            self._open_question(it.data(Qt.UserRole))

    def _open_question(self, qid):
        if qid is None:
            return
        self.tabs.setCurrentIndex(3)
        self.l_filter.set_value("all")
        self._fill_ledger()
        for r in range(self.l_table.rowCount()):
            if self.l_table.item(r, 0).data(Qt.UserRole) == qid:
                self.l_table.selectRow(r)
                break

    def _open_news(self, r, _c):
        it = self.n_table.item(r, 2)
        if it and it.data(Qt.UserRole):
            webbrowser.open(it.data(Qt.UserRole))

    def write_briefing(self):
        rows = getattr(self, "n_rows", [])[:60]
        if not rows or self.busy:
            ui.toast("No headlines to brief from. Refresh news first.")
            return
        text = "\n".join(f"- ({r['feed']}) {r['title']}. {r['summary'][:200]}" for r in rows)
        self._set_busy(True, "Writing a briefing…")

        def work():
            r = llm.chat("You write short, neutral news briefings. Lead with the most consequential risks. "
                         "Separate facts reported from interpretation.",
                         f"Write a briefing of about 250 words with 3-5 headed sections from these headlines:\n{text}")
            return r["text"]

        def done(body):
            self._set_busy(False, "Briefing saved.")
            self.ledger.add_briefing(f"Briefing · {self.n_scope.currentText()} · {time.strftime('%d %b %Y %H:%M')}", body)
            from PySide6.QtWidgets import QDialog
            d = QDialog(self)
            d.setWindowTitle("Briefing")
            d.resize(700, 600)
            tb = QTextBrowser()
            tb.setMarkdown(body)
            d.setLayout(ui.vbox(tb, margins=(12, 12, 12, 12)))
            d.exec()

        run_async(work, done, lambda e: self._set_busy(False, f"Could not write the briefing: {e}"))

    def export_ics(self):
        f, _ = QFileDialog.getSaveFileName(self, "Export deadlines", "forecast-deadlines.ics", "Calendar (*.ics)")
        if f:
            rows = [r for r in self.ledger.questions() if r["resolved"] is None]
            Path(f).write_text(ics(rows), encoding="utf-8", newline="")
            ui.toast(f"Exported {len(rows)} deadlines.")

    def activated(self):
        self.reload()

