"""Qt models for track tables."""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QColor, QFont

from sibyl.core import theme
from sibyl.core.tools import human_time
from sibyl.music.library import Track

COLUMNS = [("track", "#"), ("title", "Title"), ("artist", "Artist"), ("album", "Album"), ("year", "Year"),
           ("genre", "Genre"), ("duration", "Time"), ("fmt", "Format")]


class TrackModel(QAbstractTableModel):
    def __init__(self, tracks: list[Track] | None = None):
        super().__init__()
        self.tracks: list[Track] = tracks or []
        self.playing_id: int | None = None

    def set_tracks(self, tracks: list[Track]) -> None:
        self.beginResetModel()
        self.tracks = list(tracks)
        self.endResetModel()

    def set_playing(self, tid: int | None) -> None:
        self.playing_id = tid
        if self.tracks:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.tracks) - 1, len(COLUMNS) - 1))

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.tracks)

    def columnCount(self, parent=QModelIndex()):
        return len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return COLUMNS[section][1]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        t = self.tracks[index.row()]
        key = COLUMNS[index.column()][0]
        if role == Qt.DisplayRole:
            if key == "duration":
                return human_time(t.duration)
            if key == "track":
                return str(t.track) if t.track else ""
            if key == "artist":
                return t.display_artist
            return getattr(t, key)
        if role == Qt.UserRole:  # sort key
            if key in ("duration", "track"):
                return getattr(t, key)
            if key == "artist":
                return t.display_artist.lower()
            return str(getattr(t, key)).lower()
        if role == Qt.UserRole + 1:
            return t
        if role == Qt.ToolTipRole:
            return t.path
        if role == Qt.TextAlignmentRole and key in ("track", "duration", "year"):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if t.id == self.playing_id:
            if role == Qt.ForegroundRole:
                return QColor(theme.tokens().accent)
            if role == Qt.FontRole:
                f = QFont()
                f.setBold(True)
                return f
        return None


class TrackFilter(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.words: list[str] = []
        self.setSortRole(Qt.UserRole)

    def set_query(self, text: str) -> None:
        self.words = text.lower().split()
        self.invalidateFilter()

    def filterAcceptsRow(self, row, parent):
        if not self.words:
            return True
        t = self.sourceModel().tracks[row]
        hay = f"{t.title} {t.artist} {t.album} {t.album_artist} {t.genre} {t.year}".lower()
        return all(w in hay for w in self.words)

    def track_at(self, proxy_index) -> Track:
        return self.sourceModel().tracks[self.mapToSource(proxy_index).row()]
