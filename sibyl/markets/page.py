"""Markets workspace: watchlist, 1 to 9 charts, signals, observations, source details and CSV."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QGridLayout,
                               QHeaderView, QLineEdit, QListWidget, QListWidgetItem, QMenu, QSplitter, QTableWidget,
                               QTableWidgetItem, QTabWidget, QTextBrowser, QWidget)

from sibyl.core import ui
from sibyl.core.icons import icon
from sibyl.core.worker import run_async
from sibyl.markets import data, service, signals
from sibyl.markets.chart import PriceChart, fmt_price
from sibyl.shell.base import WorkspaceBase

RANGES = [("1m", "1M", 22), ("3m", "3M", 66), ("6m", "6M", 130), ("1y", "1Y", 260), ("5y", "5Y", 1300),
          ("max", "Max", 0)]
INTERVALS = [("1h", "Hour"), ("1d", "Day"), ("1w", "Week"), ("1mo", "Month")]
KIND_NAMES = {"crypto": "Crypto", "fx": "Currencies", "stock": "Stocks", "etf": "Funds", "index": "Indices",
              "commodity": "Commodities", "rate": "Rates and yields"}


def range_bars(rng: str, interval: str) -> int:
    base = dict((k, n) for k, _, n in RANGES)[rng]
    if not base:
        return 0
    return {"1h": base * 7, "1d": base, "1w": max(4, base // 5), "1mo": max(3, base // 21)}[interval]


class AddMarketDialog(QDialog):
    def __init__(self, parent, existing):
        super().__init__(parent)
        self.setWindowTitle("Add a market")
        self.resize(460, 480)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search Bitcoin, EUR/USD, Apple…")
        self.list = QListWidget()
        self.sym = QLineEdit()
        self.sym.setPlaceholderText("Or type a symbol, e.g. AMD or SOL-USD or USD/SEK")
        self.kind = QComboBox()
        for k, v in KIND_NAMES.items():
            self.kind.addItem(v, k)
        self.kind.setCurrentIndex(2)
        for m in data.CATALOGUE:
            if m.symbol not in existing:
                it = QListWidgetItem(f"{m.label}   ·   {m.symbol}   ·   {KIND_NAMES[m.kind]}")
                it.setData(Qt.UserRole, m.symbol)
                self.list.addItem(it)
        self.search.textChanged.connect(self._filter)
        self.list.itemDoubleClicked.connect(lambda _: self.accept())
        ok = ui.button("Add", "plus", self.accept, primary=True)
        cancel = ui.button("Cancel", None, self.reject)
        self.setLayout(ui.vbox(self.search, self.list, ui.label("Custom symbol", "SectionTitle"),
                               ui.hbox(self.sym, self.kind), ui.label(
                                   "Crypto symbols look like BTC-USD, currencies like EUR/USD (any pair Frankfurter "
                                   "lists), stocks use their US ticker.", "Faint", wrap=True),
                               ui.hbox("stretch", cancel, ok), margins=(18, 18, 18, 18)))

    def _filter(self, text):
        words = text.lower().split()
        for i in range(self.list.count()):
            it = self.list.item(i)
            it.setHidden(not all(w in it.text().lower() for w in words))

    def result_market(self):
        sym = self.sym.text().strip().upper()
        if sym:
            return {"symbol": sym, "label": sym, "kind": self.kind.currentData()}
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None


class KeysDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Data sources")
        self.resize(620, 520)
        lay = ui.vbox(margins=(20, 18, 20, 18), spacing=10)
        lay.addWidget(ui.label("Crypto and currencies work without any key. Stocks and funds need one free key from "
                               "any of these providers. Keys are kept for this session, or in your system keychain "
                               "if you tick Remember.", "Muted", wrap=True))
        self.edits = {}
        grid = QGridLayout()
        for row, (name, help_) in enumerate(data.KEY_HELP.items()):
            e = QLineEdit(data.api_key(name))
            e.setEchoMode(QLineEdit.Password)
            e.setPlaceholderText(f"or set {data.KEY_ENV[name]}")
            self.edits[name] = e
            grid.addWidget(ui.label(data.PROVIDERS[name][0]), row * 2, 0)
            grid.addWidget(e, row * 2, 1)
            grid.addWidget(ui.label(help_, "Faint", wrap=True), row * 2 + 1, 1)
        lay.addLayout(grid)
        self.remember = QCheckBox("Remember keys in the system keychain")
        self.unofficial = QCheckBox("Use unofficial web sources (Yahoo Finance, Nasdaq.com, CNBC): keyless but "
                                    "undocumented; their terms restrict automated use")
        self.unofficial.setChecked(bool(service.prefs.get("unofficial_web")))
        lay.addWidget(self.remember)
        lay.addWidget(self.unofficial)
        lay.addStretch(1)
        lay.addLayout(ui.hbox("stretch", ui.button("Cancel", None, self.reject),
                              ui.button("Save", "check", self.accept, primary=True)))
        self.setLayout(lay)

    def apply(self) -> str:
        msgs = set()
        for name, e in self.edits.items():
            if e.text().strip() != data.api_key(name):
                msgs.add(data.set_api_key(name, e.text(), self.remember.isChecked()))
        service.prefs.set("unofficial_web", self.unofficial.isChecked())
        data._session_keys["unofficial"] = "1" if self.unofficial.isChecked() else "0"
        service.shared_router().clear_cooldowns()
        return " ".join(msgs) or "Saved."


class Bridge(QObject):
    loaded = Signal(str, str, object)   # symbol, interval, Series


class MarketsWorkspace(WorkspaceBase):
    COMMANDS = [("Refresh markets", "refresh_all"), ("Add a market", "add_market"),
                ("Market data sources and keys", "keys_dialog"), ("Export market CSV", "export_csv"),
                ("Toggle price projection", "toggle_projection")]

    def __init__(self, shell=None):
        super().__init__(shell)
        self.prefs = service.prefs
        data._session_keys["unofficial"] = "1" if self.prefs.get("unofficial_web") else "0"
        self.router = service.shared_router()
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(3)
        self.bridge = Bridge()
        self.bridge.loaded.connect(self._loaded)
        self.series: dict[tuple[str, str], data.Series] = {}
        self.active: str | None = None

        page = ui.Page("Markets", "Price history from named public sources. History, not live quotes or advice.")
        self.setLayout(ui.vbox(page))
        self.interval = ui.Segmented(INTERVALS, self.prefs.get("interval"))
        self.range = ui.Segmented([(k, t) for k, t, _ in RANGES], self.prefs.get("range"))
        self.style_sel = ui.Segmented([("line", "Line"), ("candles", "Candles")], self.prefs.get("style"))
        self.layout_sel = QComboBox()
        for n in (1, 2, 4, 6, 9):
            self.layout_sel.addItem(f"{n} chart{'s' if n > 1 else ''}", n)
        self.layout_sel.setCurrentIndex(max(0, self.layout_sel.findData(self.prefs.get("layout"))))
        self.overlay_btn = ui.button("Overlays", "chart")
        self.overlay_btn.clicked.connect(self._overlay_menu)
        self.proj_btn = ui.button("Projection", "sparkle", checkable=True,
                                  tip="Show a speculative projection of future prices from the recent trend and "
                                      "volatility, with 50% and 80% ranges. Not a forecast or advice.")
        self.proj_btn.setChecked(bool((self.prefs.get("overlays") or {}).get("projection", False)))
        self.proj_btn.toggled.connect(lambda on: self._set_overlay("projection", on))
        page.header.add(ui.button("Refresh", "refresh", lambda: self.load_all(force=True)),
                        ui.button("Export CSV", "export", self.export_csv),
                        ui.button("Data sources", "key", self.keys_dialog))
        toolbar = ui.flow(self.interval, self.range, self.style_sel, self.layout_sel, self.overlay_btn,
                          self.proj_btn)
        page.add(toolbar)

        # watchlist
        self.watch = QListWidget()
        self.watch.setDragDropMode(QAbstractItemView.InternalMove)
        self.watch.model().rowsMoved.connect(self._reordered)
        self.watch.currentItemChanged.connect(self._watch_selected)
        self.watch.setContextMenuPolicy(Qt.CustomContextMenu)
        self.watch.customContextMenuRequested.connect(self._watch_menu)
        left = QWidget()
        left.setLayout(ui.vbox(ui.hbox(ui.label("Watchlist", "SectionTitle"), "stretch",
                                       ui.icon_button("plus", "Add a market", self.add_market),
                                       ui.icon_button("minus", "Remove selected", self.remove_market)),
                               self.watch, ui.label("Drag to reorder. Right-click for CSV import.", "Faint", wrap=True)))
        left.setMinimumWidth(230)
        left.setMaximumWidth(320)

        # charts
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(10)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.charts: list[PriceChart] = []

        # bottom: signals / observations / source details
        self.info_tabs = QTabWidget()
        self.info_tabs.setDocumentMode(True)
        self.sig_table = self._table(["Measure", "Value", "What it means"])
        self.obs_table = self._table(["Date", "Open", "High", "Low", "Close", "Volume"])
        self.src_text = QTextBrowser()
        self.info_tabs.addTab(self.sig_table, "Signals")
        self.info_tabs.addTab(self.obs_table, "Observations")
        self.info_tabs.addTab(self.src_text, "Source details")

        right = QSplitter(Qt.Vertical)
        right.addWidget(self.grid_host)
        right.addWidget(self.info_tabs)
        right.setSizes([520, 220])
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        split.setSizes([250, 1000])
        page.add(split, stretch=1)

        self.interval.changed.connect(lambda v: (self.prefs.set("interval", v), self.load_all()))
        self.range.changed.connect(lambda v: (self.prefs.set("range", v), self._apply_view()))
        self.style_sel.changed.connect(lambda v: (self.prefs.set("style", v), self._apply_view()))
        self.layout_sel.currentIndexChanged.connect(lambda _: (self.prefs.set("layout", self.layout_sel.currentData()),
                                                               self._build_grid(), self._apply_view()))
        self._fill_watch()
        self._build_grid()
        self._loaded_once = False
        self.auto = QTimer(self, interval=15 * 60 * 1000, timeout=self.load_all)

    @staticmethod
    def _table(headers):
        t = QTableWidget(0, len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.verticalHeader().hide()
        t.setShowGrid(False)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        t.horizontalHeader().setSectionResizeMode(len(headers) - 1, QHeaderView.Stretch)
        return t

    # ------------------------------------------------------------ watchlist
    def _fill_watch(self):
        cur = self.active
        self.watch.blockSignals(True)
        self.watch.clear()
        for m in service.watchlist():
            it = QListWidgetItem(self._watch_text(m))
            it.setData(Qt.UserRole, m.symbol)
            self.watch.addItem(it)
        self.watch.blockSignals(False)
        syms = [self.watch.item(i).data(Qt.UserRole) for i in range(self.watch.count())]
        if syms:
            self.watch.setCurrentRow(syms.index(cur) if cur in syms else 0)

    def _watch_text(self, m):
        s = self.series.get((m.symbol, self.prefs.get("interval")))
        line2 = KIND_NAMES.get(m.kind, m.kind)
        if s and s.bars:
            last = s.bars[-1].close
            bars = s.bars[-range_bars(self.prefs.get("range"), s.interval) or 0:] if range_bars(self.prefs.get("range"), s.interval) else s.bars
            chg = (last / bars[0].close - 1) * 100 if bars else 0
            line2 = f"{fmt_price(last)}   {chg:+.1f}%"
        elif s:
            line2 = s.headline
        return f"{m.label}  ·  {m.symbol}\n{line2}"

    def _reordered(self, *_):
        syms = [self.watch.item(i).data(Qt.UserRole) for i in range(self.watch.count())]
        self.prefs.set("watchlist", syms)
        self._apply_view()

    def _watch_selected(self, it, _prev=None):
        if it:
            self.active = it.data(Qt.UserRole)
            self._apply_view()

    def add_market(self):
        d = AddMarketDialog(self, set(self.prefs.get("watchlist")))
        if d.exec() != QDialog.Accepted:
            return
        r = d.result_market()
        if not r:
            return
        if isinstance(r, dict):
            custom = [c for c in self.prefs.get("custom") if c.get("symbol") != r["symbol"]] + [r]
            self.prefs.set("custom", custom)
            sym = r["symbol"]
        else:
            sym = r
        wl = self.prefs.get("watchlist")
        if sym not in wl:
            wl.append(sym)
            self.prefs.set("watchlist", wl)
        self.active = sym
        self._fill_watch()
        self.load(service.all_markets()[sym])

    def remove_market(self):
        it = self.watch.currentItem()
        if it:
            wl = [s for s in self.prefs.get("watchlist") if s != it.data(Qt.UserRole)]
            self.prefs.set("watchlist", wl)
            self.active = None
            self._fill_watch()
            self._apply_view()

    def _watch_menu(self, pos):
        it = self.watch.itemAt(pos)
        if not it:
            return
        sym = it.data(Qt.UserRole)
        m = QMenu(self)
        m.addAction(icon("refresh"), "Refresh", lambda: self.load(service.all_markets()[sym], force=True))
        m.addAction(icon("import"), "Import daily history from CSV…", lambda: self.import_csv(sym))
        if data.imported(sym):
            m.addAction(icon("trash"), "Remove imported CSV", lambda: (data.remove_import(sym),
                                                                      self.load(service.all_markets()[sym], True)))
        m.addAction(icon("minus"), "Remove from watchlist", self.remove_market)
        m.exec(self.watch.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------ loading
    def activated(self):
        if not self._loaded_once:
            self._loaded_once = True
            self.load_all()
            self.auto.start()

    def refresh_all(self):
        self.load_all(force=True)

    def load_all(self, force=False):
        for m in service.watchlist():
            self.load(m, force)

    def load(self, m, force=False):
        iv = self.prefs.get("interval")
        if m.kind == "fx" and iv == "1h":
            pass  # the router reports "not supported" honestly
        run_async(lambda: self.router.history(m, iv, force=force),
                  lambda s, sym=m.symbol, iv=iv: self.bridge.loaded.emit(sym, iv, s),
                  lambda e, sym=m.symbol: ui.toast(f"{sym}: {e}"), pool=self.pool)

    def _loaded(self, sym, iv, s):
        self.series[(sym, iv)] = s
        for i in range(self.watch.count()):
            it = self.watch.item(i)
            if it.data(Qt.UserRole) == sym:
                it.setText(self._watch_text(service.all_markets()[sym]))
        self._apply_view()

    # ------------------------------------------------------------ view
    def _build_grid(self):
        for c in self.charts:
            c.deleteLater()
        self.charts = []
        n = self.layout_sel.currentData() or 1
        cols = {1: 1, 2: 2, 4: 2, 6: 3, 9: 3}[n]
        for i in range(n):
            c = PriceChart()
            c.clicked.connect(lambda c=c: self._chart_clicked(c))
            self.grid.addWidget(c, i // cols, i % cols)
            self.charts.append(c)

    def _chart_clicked(self, chart):
        sym = getattr(chart, "symbol", None)
        if sym and sym != self.active:
            syms = [self.watch.item(i).data(Qt.UserRole) for i in range(self.watch.count())]
            if sym in syms:
                self.watch.setCurrentRow(syms.index(sym))

    def _apply_view(self):
        iv = self.prefs.get("interval")
        wl = service.watchlist()
        if not wl:
            for c in self.charts:
                c.set_series(None, "Add a market to your watchlist")
            return
        syms = [m.symbol for m in wl]
        start = syms.index(self.active) if self.active in syms else 0
        order = syms[start:] + syms[:start]
        markets = service.all_markets()
        overlays = self.prefs.get("overlays")
        for i, c in enumerate(self.charts):
            if i >= len(order):
                c.set_series(None, "")
                c.symbol = None
                c.hide()
                continue
            c.show()
            m = markets[order[i]]
            s = self.series.get((m.symbol, iv))
            c.symbol = m.symbol
            c.style = self.prefs.get("style")
            c.overlays = dict(overlays)
            c.overlays.setdefault("projection", False)
            c.kind = m.kind
            c.selected = (i == 0 and len(self.charts) > 1)
            sub = ""
            badge = ""
            if s:
                if s.bars:
                    kind = "candles" if s.candles else "closes only"
                    sub = f"{s.source} · {kind} · {s.interval} · last {s.bars[-1].t.replace('T', ' ')}"
                    if c.style == "candles" and not s.candles:
                        sub += " · this source gives closes only, drawn as a line"
                badge = s.headline
            c.set_series(s, f"{m.label} ({m.symbol})", sub, badge)
            c.set_range(range_bars(self.prefs.get("range"), iv))
        self._update_details()

    def _overlay_menu(self):
        m = QMenu(self)
        ov = self.prefs.get("overlays")
        for key, label in (("sma20", "Moving average 20"), ("sma50", "Moving average 50"),
                           ("bollinger", "Bollinger bands"), ("volume", "Volume")):
            a = m.addAction(label)
            a.setCheckable(True)
            a.setChecked(bool(ov.get(key)))
            a.toggled.connect(lambda on, k=key: self._set_overlay(k, on))
        m.exec(self.overlay_btn.mapToGlobal(self.overlay_btn.rect().bottomLeft()))

    def toggle_projection(self):
        self.proj_btn.toggle()

    def _set_overlay(self, k, on):
        ov = dict(self.prefs.get("overlays") or {})
        if bool(ov.get(k, False)) == on:
            return
        ov[k] = on
        self.prefs.set("overlays", ov)
        self._apply_view()

    def _update_details(self):
        iv = self.prefs.get("interval")
        m = service.all_markets().get(self.active or "")
        s = self.series.get((self.active, iv)) if m else None
        self.sig_table.setRowCount(0)
        self.obs_table.setRowCount(0)
        if not m:
            self.src_text.setHtml("")
            return
        if s and s.bars:
            n = range_bars(self.prefs.get("range"), s.interval)
            bars = s.bars[-n:] if n else s.bars
            ppy = {"1h": 252 * 7 if m.kind != "crypto" else 365 * 24, "1d": 365 if m.kind == "crypto" else 252,
                   "1w": 52, "1mo": 12}[s.interval]
            rows = signals.summary([b.t for b in bars], [b.close for b in bars], ppy)
            self.sig_table.setRowCount(len(rows))
            for r, row in enumerate(rows):
                for c, v in enumerate(row):
                    self.sig_table.setItem(r, c, QTableWidgetItem(v))
            self.sig_table.resizeColumnsToContents()
            recent = list(reversed(bars[-250:]))
            self.obs_table.setRowCount(len(recent))
            for r, b in enumerate(recent):
                vals = [b.t.replace("T", " "), b.open, b.high, b.low, b.close, b.volume]
                for c, v in enumerate(vals):
                    txt = v if isinstance(v, str) else ("" if v is None else (f"{v:,.0f}" if c == 5 else fmt_price(v)))
                    self.obs_table.setItem(r, c, QTableWidgetItem(txt))
        html = [f"<h3>{m.label} ({m.symbol})</h3>"]
        if s:
            if s.bars:
                html.append(f"<p>Showing <b>{len(s.bars)}</b> observations from <b>{s.source}</b>, "
                            f"{'open/high/low/close candles' if s.candles else 'closing values only'}. "
                            f"Fetched {__import__('time').strftime('%Y-%m-%d %H:%M', __import__('time').localtime(s.fetched_at))}."
                            + (" Shown from the local cache because no source answered just now." if s.status == "cached" else "")
                            + (" The newest observation is older than expected for this market." if s.status == "stale" else "")
                            + "</p>")
                if s.note:
                    warn = s.status == "disputed"
                    html.append(f"<p>{'<b>Check:</b> ' if warn else ''}{s.note}."
                                + (" Both sources are shown as they reported; compare before relying on it." if warn else "")
                                + "</p>")
            if s.attempts:
                html.append("<table cellpadding=4><tr><th align=left>Source</th><th align=left>Result</th>"
                            "<th align=left>Detail</th></tr>")
                for a in s.attempts:
                    res = "OK" if a.kind == "ok" else data.ERROR_TEXT.get(a.kind, a.kind)
                    html.append(f"<tr><td>{a.source}</td><td>{res}</td><td>{a.message}</td></tr>")
                html.append("</table>")
            if not s.bars and s.status == "setup":
                html.append("<p><b>What to do:</b> open <i>Data sources</i> and turn on the unofficial web sources "
                            "or add a free key (Stooq, Tiingo, Twelve Data or Alpha Vantage), or right-click the "
                            "market and import a CSV.</p>")
        html.append("<p style='color:gray'>Sources are asked three at a time, best first, and the answer is "
                    "cross-checked against a second source: "
                    + " → ".join(data.PROVIDERS[k][0] for k in data.ROUTES.get(m.kind, [])) + ".</p>")
        self.src_text.setHtml("".join(html))

    # ------------------------------------------------------------ actions
    def keys_dialog(self):
        d = KeysDialog(self)
        if d.exec() == QDialog.Accepted:
            ui.toast(d.apply())
            self.load_all(force=True)

    def import_csv(self, sym):
        f, _ = QFileDialog.getOpenFileName(self, f"Import daily history for {sym}", "", "CSV files (*.csv *.txt)")
        if not f:
            return
        try:
            n = data.import_csv(sym, Path(f))
        except (OSError, ValueError) as e:
            ui.toast(f"Could not import: {e}", 6000)
            return
        ui.toast(f"Imported {n} daily observations for {sym}. They are used ahead of online sources.")
        self.load(service.all_markets()[sym], force=True)

    def export_csv(self):
        iv = self.prefs.get("interval")
        shown = [self.series.get((c.symbol, iv)) for c in self.charts if getattr(c, "symbol", None)]
        shown = [s for s in shown if s and s.bars]
        if not shown:
            ui.toast("Nothing to export yet.")
            return
        f, _ = QFileDialog.getSaveFileName(self, "Export the charts' data", "markets.csv", "CSV files (*.csv)")
        if f:
            n = data.export_csv(shown, Path(f))
            ui.toast(f"Exported {n} rows.")

