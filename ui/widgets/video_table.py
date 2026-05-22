from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QTableView, QHeaderView, QAbstractItemView, QMenu
)
from PySide6.QtCore import Qt, Signal, QAbstractTableModel, QModelIndex, QSortFilterProxyModel
from PySide6.QtGui import QIcon, QAction
from models import Video
from services.file_utils import format_size

COLUMN_STATE_FILE = str(Path.home() / ".video-manager" / "column_state.json")

DEFAULT_COLUMNS = ["缩略图", "文件名", "番号", "影片名", "女优", "标签", "时长", "分辨率", "大小", "位置"]
DEFAULT_WIDTHS = [100, 280, 100, 220, 130, 130, 60, 80, 70, 250]


class VideoTableModel(QAbstractTableModel):
    COLUMNS = DEFAULT_COLUMNS

    def __init__(self, parent=None):
        super().__init__(parent)
        self._videos: list[Video] = []

    def set_videos(self, videos: list[Video]):
        self.beginResetModel()
        self._videos = videos
        self.endResetModel()

    def get_video(self, row: int) -> Video | None:
        if 0 <= row < len(self._videos):
            return self._videos[row]
        return None

    def rowCount(self, parent=QModelIndex()):
        return len(self._videos)

    def columnCount(self, parent=QModelIndex()):
        return len(self.COLUMNS)

    def headerData(self, section, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.COLUMNS[section]
        return None

    def data(self, index, role):
        if not index.isValid():
            return None
        video = self._videos[index.row()]
        col = index.column()

        if role == Qt.DisplayRole:
            return self._display_text(video, col)

        if role == Qt.DecorationRole and col == 0:
            if video.thumbnail_path:
                return QIcon(video.thumbnail_path)

        if role == Qt.UserRole:
            return video

        if role == Qt.ItemDataRole.UserRole + 1:
            return self._sort_value(video, col)

        return None

    def _display_text(self, video: Video, col: int) -> str:
        if col == 1:
            return video.file_name or ""
        elif col == 2:
            return video.code_number or ""
        elif col == 3:
            return video.title or ""
        elif col == 4:
            if video.actresses:
                return ", ".join(a.name for a in video.actresses)
            return ""
        elif col == 5:
            if video.tags:
                return ", ".join(t.tag_name for t in video.tags)
            return ""
        elif col == 6:
            if video.duration:
                m, s = divmod(int(video.duration), 60)
                return f"{m}:{s:02d}"
            return ""
        elif col == 7:
            if video.width and video.height:
                return f"{video.width}x{video.height}"
            return ""
        elif col == 8:
            return format_size(video.file_size or 0)
        elif col == 9:
            import os
            return os.path.dirname(video.file_path) or ""
        return ""

    def _sort_value(self, video: Video, col: int):
        if col == 0:
            return video.thumbnail_path or ""
        elif col == 1:
            return (video.file_name or "").lower()
        elif col == 2:
            return (video.code_number or "").lower()
        elif col == 3:
            return (video.title or "").lower()
        elif col == 4:
            if video.actresses:
                return ", ".join(a.name for a in video.actresses).lower()
            return ""
        elif col == 5:
            if video.tags:
                return ", ".join(t.tag_name for t in video.tags).lower()
            return ""
        elif col == 6:
            return video.duration or 0
        elif col == 7:
            return (video.width or 0) * (video.height or 0)
        elif col == 8:
            return video.file_size or 0
        elif col == 9:
            import os
            return os.path.dirname(video.file_path or "").lower()
        return ""



class VideoTableView(QWidget):
    video_selected = Signal(Video)
    video_double_clicked = Signal(Video)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sort_column = -1
        self._sort_order = Qt.AscendingOrder
        self._hidden_columns: set[int] = set()
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.table = QTableView()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)

        # Enable column customization
        hdr = self.table.horizontalHeader()
        hdr.setSectionsMovable(True)
        hdr.setStretchLastSection(True)
        hdr.setContextMenuPolicy(Qt.CustomContextMenu)
        hdr.customContextMenuRequested.connect(self._on_header_context_menu)

        self.model = VideoTableModel()
        self.proxy = QSortFilterProxyModel()
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(Qt.ItemDataRole.UserRole + 1)
        self.table.setModel(self.proxy)

        self.table.doubleClicked.connect(self._on_double_click)
        self.table.selectionModel().selectionChanged.connect(self._on_selection_changed)

        # Apply defaults or saved state
        self._restore_state()

        layout.addWidget(self.table)

    # ── Column persistence ──────────────────────────

    def _restore_state(self):
        """Restore column widths, visibility, and visual order from saved state."""
        hdr = self.table.horizontalHeader()
        # Set default widths first
        for i, w in enumerate(DEFAULT_WIDTHS):
            if i < len(self.model.COLUMNS):
                hdr.resizeSection(i, w)

        try:
            with open(COLUMN_STATE_FILE, "r", encoding="utf-8") as f:
                state = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return

        cols = state.get("columns", {})
        for name, info in cols.items():
            try:
                logical_idx = self.model.COLUMNS.index(name)
            except ValueError:
                continue

            if "width" in info:
                hdr.resizeSection(logical_idx, info["width"])

            if not info.get("visible", True):
                self.table.setColumnHidden(logical_idx, True)
                self._hidden_columns.add(logical_idx)

        # Restore visual column order
        ordering = []
        for name, info in cols.items():
            try:
                logical_idx = self.model.COLUMNS.index(name)
            except ValueError:
                continue
            if info.get("visible", True):
                desired_visual = info.get("visual", logical_idx)
                ordering.append((desired_visual, logical_idx))

        ordering.sort()
        for target_vis, (_, logical_idx) in enumerate(ordering):
            current_vis = hdr.visualIndex(logical_idx)
            if current_vis != target_vis:
                hdr.moveSection(current_vis, target_vis)

    def save_state(self):
        """Save column widths, visibility, and visual order."""
        hdr = self.table.horizontalHeader()
        state: dict[str, dict] = {"columns": {}}

        for logical_idx, name in enumerate(self.model.COLUMNS):
            info = {
                "width": hdr.sectionSize(logical_idx),
                "visible": not self.table.isColumnHidden(logical_idx),
                "visual": hdr.visualIndex(logical_idx),
            }
            state["columns"][name] = info

        try:
            Path(COLUMN_STATE_FILE).parent.mkdir(parents=True, exist_ok=True)
            with open(COLUMN_STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def _on_header_context_menu(self, pos):
        """Right-click header: toggle column visibility."""
        hdr = self.table.horizontalHeader()
        logical_idx = hdr.logicalIndexAt(pos)

        menu = QMenu(self)
        for i, name in enumerate(self.model.COLUMNS):
            action = QAction(name, self)
            action.setCheckable(True)
            action.setChecked(not self.table.isColumnHidden(i))
            action.setData(i)
            action.triggered.connect(lambda checked, idx=i: self._toggle_column(idx, checked))
            menu.addAction(action)

        menu.exec(hdr.viewport().mapToGlobal(pos))

    def _toggle_column(self, logical_idx: int, visible: bool):
        self.table.setColumnHidden(logical_idx, not visible)
        if not visible:
            self._hidden_columns.add(logical_idx)
        else:
            self._hidden_columns.discard(logical_idx)
        self.save_state()

    # ── Public ──────────────────────────────────────

    def set_videos(self, videos: list[Video]):
        self.model.set_videos(videos)
        if self._sort_column >= 0:
            self.proxy.sort(self._sort_column, self._sort_order)

    # ── Private slots ───────────────────────────────

    def _on_double_click(self, index):
        src_index = self.proxy.mapToSource(index)
        video = src_index.data(Qt.UserRole)
        if video:
            self.video_double_clicked.emit(video)

    def _on_selection_changed(self, selected, deselected):
        indexes = self.table.selectionModel().selectedRows()
        if indexes:
            src_index = self.proxy.mapToSource(indexes[0])
            video = src_index.data(Qt.UserRole)
            if video:
                self.video_selected.emit(video)
