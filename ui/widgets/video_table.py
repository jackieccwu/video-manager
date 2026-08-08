from __future__ import annotations

import json
import math
import os
from pathlib import Path

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QTableView, QHeaderView, QAbstractItemView,
    QMenu, QApplication,
)
from PySide6.QtCore import Qt, Signal, QAbstractTableModel, QModelIndex, QSortFilterProxyModel
from PySide6.QtGui import QIcon, QAction
from PySide6.QtWidgets import QStyledItemDelegate, QLineEdit
from models import Video, Actress, Tag as TagModel
from services.file_utils import format_size


class SortProxy(QSortFilterProxyModel):
    """QSortFilterProxyModel with Python-side numeric comparison.

    PySide6's default QVariant comparison corrupts Python ints larger than
    2^31-1 (~2 GB), so file_size sorting breaks for large files.
    Overriding lessThan ensures Python int/float values compare correctly.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sort_keys: list[tuple[int, Qt.SortOrder]] = []

    def set_sort_keys(self, keys: list[tuple[int, Qt.SortOrder]]) -> None:
        self._sort_keys = keys
        self.invalidate()

    def sort(self, column: int, order: Qt.SortOrder = Qt.AscendingOrder) -> None:
        """Run Qt's stable sort without applying a second global reversal."""
        super().sort(column, Qt.AscendingOrder)

    def lessThan(self, left, right):
        keys = self._sort_keys or [(left.column(), self.sortOrder())]
        model = self.sourceModel()
        for column, order in keys:
            lv = model.data(model.index(left.row(), column), self.sortRole())
            rv = model.data(model.index(right.row(), column), self.sortRole())
            if lv == rv:
                continue
            result = lv < rv
            return result if order == Qt.AscendingOrder else not result
        return False


COLUMN_STATE_FILE = str(Path.home() / ".video-manager" / "column_state.json")

# Col 0=status, 1=thumbnail, 2=filename, 3=code, 4=title, 5=actresses, 6=tags,
# 7=duration, 8=resolution, 9=size, 10=location
DEFAULT_COLUMNS = ["状态", "缩略图", "文件名", "番号", "影片名", "女优", "标签", "时长", "分辨率", "大小", "位置", "磁碟名称"]
DEFAULT_WIDTHS = [40, 100, 280, 100, 220, 130, 130, 60, 80, 70, 250, 100]

# Columns that are editable via double-click
EDITABLE_COLS = {3, 4, 5, 6}  # 番号, 影片名, 女优, 标签


def _compute_status(video: Video) -> tuple[str, str]:
    """Return (icon, tooltip) for the status column."""
    if not video.code_number:
        return "🔴", "无番号"
    has_title = bool(video.title and video.title.strip())
    if has_title:
        if video.metadata_source == "manual":
            return "🔵", "手动补充"
        return "🟢", "自动完整"
    return "🟡", "缺元数据"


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

    def flags(self, index):
        f = super().flags(index)
        if index.column() in EDITABLE_COLS:
            f |= Qt.ItemIsEditable
        return f

    def data(self, index, role):
        if not index.isValid():
            return None
        video = self._videos[index.row()]
        col = index.column()

        if role == Qt.DisplayRole:
            return self._display_text(video, col)

        if role == Qt.ToolTipRole and col == 0:
            _, tip = _compute_status(video)
            return tip

        if role == Qt.DecorationRole and col == 1:
            if video.thumbnail_path:
                return QIcon(video.thumbnail_path)

        if role == Qt.EditRole and col in EDITABLE_COLS:
            return self._display_text(video, col)

        if role == Qt.UserRole:
            return video

        if role == Qt.ItemDataRole.UserRole + 1:
            return self._sort_value(video, col)

        return None

    def setData(self, index, value, role=Qt.EditRole):
        if not index.isValid() or role != Qt.EditRole:
            return False
        video = self._videos[index.row()]
        col = index.column()
        text = str(value).strip()

        try:
            self._save_edit(video, col, text)
            self.dataChanged.emit(index, index, [Qt.DisplayRole])
            return True
        except Exception:
            import traceback
            traceback.print_exc()
            return False

    def _save_edit(self, video: Video, col: int, text: str):
        """Persist an inline edit to the DB by ID lookup."""
        from database import get_session
        session = get_session()
        try:
            v = session.query(Video).get(video.id)
            if v is None:
                return

            if col == 3:  # 番号
                v.code_number = text if text else None

            elif col == 4:  # 影片名
                v.title = text if text else None
                if text:
                    v.metadata_source = "manual"

            elif col == 5:  # 女优
                names = [n.strip() for n in text.split(",") if n.strip()]
                v.actresses.clear()
                for name in names:
                    a = session.query(Actress).filter(Actress.name == name).first()
                    if not a:
                        a = Actress(name=name)
                        session.add(a)
                        session.flush()
                    v.actresses.append(a)
                if names:
                    v.metadata_source = "manual"

            elif col == 6:  # 标签
                names = [n.strip() for n in text.split(",") if n.strip()]
                actress_names = {a.name for a in v.actresses}
                v.tags.clear()
                for name in names:
                    if name in actress_names:
                        continue
                    t = session.query(TagModel).filter(TagModel.tag_name == name).first()
                    if not t:
                        t = TagModel(tag_name=name)
                        session.add(t)
                        session.flush()
                    v.tags.append(t)
                if names:
                    v.metadata_source = "manual"

            session.commit()
            # Update the detached object so view refreshes correctly
            if col == 3:
                video.code_number = v.code_number
            elif col == 4:
                video.title = v.title
                video.metadata_source = v.metadata_source
            elif col == 5:
                video.actresses = list(v.actresses)
                video.metadata_source = v.metadata_source
            elif col == 6:
                video.tags = list(v.tags)
                video.metadata_source = v.metadata_source
        finally:
            session.close()

    def _display_text(self, video: Video, col: int) -> str:
        if col == 0:  icon, _ = _compute_status(video); return icon
        # col 1 = thumbnail (decoration only)
        if col == 2:  return video.file_name or ""
        if col == 3:  return video.code_number or ""
        if col == 4:  return video.title or ""
        if col == 5:  return ", ".join(a.name for a in video.actresses) if video.actresses else ""
        if col == 6:  return ", ".join(t.tag_name for t in video.tags) if video.tags else ""
        if col == 7:
            if video.duration and math.isfinite(video.duration):
                m, s = divmod(int(video.duration), 60)
                return f"{m}:{s:02d}"
            return ""
        if col == 8:
            if video.width and video.height:
                return f"{video.width}x{video.height}"
            return ""
        if col == 9:  return format_size(video.file_size or 0)
        if col == 10: return Path(video.file_path).parent.as_posix() if video.file_path else ""
        if col == 11:
            if video.source_device_serial:
                from config import get_config
                cfg = get_config()
                dev = cfg.devices.get(video.source_device_serial)
                if dev and dev.volume_name:
                    return dev.volume_name
            return ""
        return ""

    @staticmethod
    def _status_sort_key(video: Video) -> int:
        """RED=0 < YELLOW=1 < GREEN=2 < BLUE=3"""
        if not video.code_number:
            return 0  # RED
        if not video.title or not video.title.strip():
            return 1  # YELLOW
        if video.metadata_source == "manual":
            return 3  # BLUE
        return 2  # GREEN

    def _sort_value(self, video: Video, col: int):
        if col == 0:  return self._status_sort_key(video)
        if col == 1:  return video.thumbnail_path or ""
        if col == 2:  return (video.file_name or "").lower()
        if col == 3:  return (video.code_number or "").lower()
        if col == 4:  return (video.title or "").lower()
        if col == 5:  return ", ".join(a.name for a in video.actresses).lower() if video.actresses else ""
        if col == 6:  return ", ".join(t.tag_name for t in video.tags).lower() if video.tags else ""
        if col == 7:  return video.duration or 0
        if col == 8:  return (video.width or 0) * (video.height or 0)
        if col == 9:  return video.file_size or 0
        if col == 10: return Path(video.file_path).parent.as_posix() if video.file_path else ""
        if col == 11:
            if video.source_device_serial:
                from config import get_config
                cfg = get_config()
                dev = cfg.devices.get(video.source_device_serial)
                if dev:
                    return dev.volume_name or ""
            return ""
        return ""


class WideEditDelegate(QStyledItemDelegate):
    """Delegate that opens a wide editor for text-heavy columns;
    falls back to default behavior for non-editable columns."""

    def createEditor(self, parent, option, index):
        if index.column() not in EDITABLE_COLS:
            return super().createEditor(parent, option, index)
        editor = QLineEdit(parent)
        text = index.data(Qt.EditRole) or ""
        editor.setText(text)
        editor.selectAll()
        return editor

    def updateEditorGeometry(self, editor, option, index):
        if index.column() not in EDITABLE_COLS:
            super().updateEditorGeometry(editor, option, index)
            return
        # Expand editor, anchored to the cell position
        width = max(DEFAULT_WIDTHS[index.column()], 300)
        rect = option.rect
        rect.setWidth(width)
        rect.setHeight(max(rect.height(), 26))
        editor.setGeometry(rect)


class VideoTableView(QWidget):
    video_selected = Signal(Video)
    video_double_clicked = Signal(Video)
    move_video_requested = Signal(list)
    delete_records_requested = Signal(list)
    delete_files_requested = Signal(list)
    fetch_metadata_requested = Signal(list)
    clear_metadata_requested = Signal(list)   # list of video_ids
    selection_summary = Signal(str)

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
        # Double-click: for editable cols it enters edit mode;
        # for non-editable cols we emit video_double_clicked
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked)

        hdr = self.table.horizontalHeader()
        hdr.setSectionsMovable(True)
        hdr.setStretchLastSection(True)
        hdr.setContextMenuPolicy(Qt.CustomContextMenu)
        hdr.customContextMenuRequested.connect(self._on_header_context_menu)
        hdr.sortIndicatorChanged.connect(self._on_sort_indicator_changed)

        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_row_context_menu)

        self.model = VideoTableModel()
        self.proxy = SortProxy()
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(Qt.ItemDataRole.UserRole + 1)
        self.table.setModel(self.proxy)

        # Wide editor for editable columns (global delegate)
        self.table.setItemDelegate(WideEditDelegate(self))

        self.table.doubleClicked.connect(self._on_double_click)
        self.table.selectionModel().selectionChanged.connect(self._on_selection_changed)

        self._restore_state()
        layout.addWidget(self.table)

    # ── Column persistence ──────────────────────────

    def _restore_state(self):
        hdr = self.table.horizontalHeader()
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
        hdr = self.table.horizontalHeader()
        state: dict[str, dict] = {"columns": {}}
        for logical_idx, name in enumerate(self.model.COLUMNS):
            state["columns"][name] = {
                "width": hdr.sectionSize(logical_idx),
                "visible": not self.table.isColumnHidden(logical_idx),
                "visual": hdr.visualIndex(logical_idx),
            }
        try:
            Path(COLUMN_STATE_FILE).parent.mkdir(parents=True, exist_ok=True)
            with open(COLUMN_STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def _on_header_context_menu(self, pos):
        hdr = self.table.horizontalHeader()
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

    # ── Row context menu ────────────────────────────

    def _on_row_context_menu(self, pos):
        index = self.table.indexAt(pos)
        src_index = self.proxy.mapToSource(index)

        selected_rows = self.table.selectionModel().selectedRows()
        selected_videos: list[Video] = []
        for idx in selected_rows:
            s = self.proxy.mapToSource(idx)
            v = self.model.get_video(s.row())
            if v:
                selected_videos.append(v)

        if not selected_videos:
            return

        clicked_video = self.model.get_video(src_index.row()) if src_index.isValid() else None
        if not clicked_video:
            clicked_video = selected_videos[0]

        video = clicked_video
        ids = [v.id for v in selected_videos]  # define early, used by multiple actions
        menu = QMenu(self)

        # File actions
        act_play = QAction("▶ 播放", self)
        act_play.triggered.connect(lambda: self._play_file(video))
        menu.addAction(act_play)

        act_open = QAction("📂 打开文件夹", self)
        act_open.triggered.connect(lambda: self._open_folder(video))
        menu.addAction(act_open)

        act_move = QAction(f"📦 移动到... ({len(selected_videos)} 个)", self)
        act_move.triggered.connect(lambda: self.move_video_requested.emit(ids))
        menu.addAction(act_move)

        menu.addSeparator()

        # Copy
        act_copy_code = QAction("📋 复制番号", self)
        act_copy_code.triggered.connect(lambda: self._copy_to_clipboard(video.code_number or ""))
        menu.addAction(act_copy_code)
        act_copy_name = QAction("📋 复制文件名", self)
        act_copy_name.triggered.connect(lambda: self._copy_to_clipboard(video.file_name or ""))
        menu.addAction(act_copy_name)
        act_copy_path = QAction("📋 复制完整路径", self)
        act_copy_path.triggered.connect(lambda: self._copy_to_clipboard(video.file_path or ""))
        menu.addAction(act_copy_path)

        menu.addSeparator()

        # Metadata
        act_fetch = QAction(f"🔍 获取元数据 ({len(selected_videos)} 个)", self)
        act_fetch.triggered.connect(lambda: self.fetch_metadata_requested.emit(ids))
        menu.addAction(act_fetch)

        act_clear = QAction(f"🧹 清除元数据 ({len(selected_videos)} 个)", self)
        act_clear.triggered.connect(lambda: self.clear_metadata_requested.emit(ids))
        menu.addAction(act_clear)

        menu.addSeparator()

        # Delete
        act_del_rec = QAction(f"🗑 删除记录 ({len(selected_videos)} 个)", self)
        act_del_rec.triggered.connect(lambda: self.delete_records_requested.emit(ids))
        menu.addAction(act_del_rec)
        act_del_file = QAction(f"🗑 删除记录+文件 ({len(selected_videos)} 个)", self)
        act_del_file.triggered.connect(lambda: self.delete_files_requested.emit(ids))
        menu.addAction(act_del_file)

        menu.exec(self.table.viewport().mapToGlobal(pos))

    @staticmethod
    def _play_file(video: Video):
        if video.file_path and os.path.exists(video.file_path):
            os.startfile(video.file_path)

    @staticmethod
    def _open_folder(video: Video):
        if video.file_path and os.path.exists(video.file_path):
            import subprocess
            subprocess.run(["explorer", "/select,", video.file_path])

    @staticmethod
    def _copy_to_clipboard(text: str):
        if text:
            QApplication.clipboard().setText(text)

    # ── Public ──────────────────────────────────────

    def set_videos(self, videos: list[Video], sort_by: str = ""):
        self.model.set_videos(videos)
        if sort_by:
            self._sync_sort(sort_by)
        elif self._sort_column >= 0:
            self.proxy.sort(self._sort_column, self._sort_order)
        self._emit_selection_summary()

    def _sync_sort(self, sort_by: str):
        """Sync proxy sort and header indicator to match sort_by dropdown."""
        hdr = self.table.horizontalHeader()
        if sort_by == "文件大小":
            col, order = 9, Qt.DescendingOrder
        elif sort_by == "时长":
            col, order = 7, Qt.DescendingOrder
        elif sort_by == "名称 A-Z":
            col, order = 2, Qt.AscendingOrder
        elif sort_by == "日期最旧":
            col, order = -1, Qt.AscendingOrder
        else:
            col, order = -1, Qt.DescendingOrder  # "日期最新" or default

        if col >= 0:
            self.proxy.set_sort_keys([(col, order)])
            self.proxy.sort(col, order)
            hdr.setSortIndicator(col, order)
        else:
            self.proxy.set_sort_keys([])
            self.proxy.sort(-1, Qt.AscendingOrder)
            hdr.setSortIndicatorShown(False)

    # ── Private slots ───────────────────────────────

    def _on_sort_indicator_changed(self, logical_index: int, order: Qt.SortOrder):
        self._sort_column = logical_index
        self._sort_order = order
        previous = [key for key in self.proxy._sort_keys
                    if key[0] != logical_index]
        self.proxy.set_sort_keys([(logical_index, order)] + previous[:1])
        header = self.table.horizontalHeader()
        if (header.sortIndicatorSection() != logical_index or
                header.sortIndicatorOrder() != order):
            header.setSortIndicator(logical_index, order)
        header.setSortIndicatorShown(True)
        self.proxy.sort(logical_index, order)

    def _on_double_click(self, index):
        src_index = self.proxy.mapToSource(index)
        col = src_index.column()
        video = src_index.data(Qt.UserRole)
        if video is None:
            return
        if col == 2:
            self._copy_to_clipboard(video.file_name or "")
        elif col not in EDITABLE_COLS:
            self.video_double_clicked.emit(video)

    def _on_selection_changed(self, selected, deselected):
        indexes = self.table.selectionModel().selectedRows()
        if indexes:
            src_index = self.proxy.mapToSource(indexes[0])
            video = src_index.data(Qt.UserRole)
            if video:
                self.video_selected.emit(video)
        self._emit_selection_summary()

    def _emit_selection_summary(self):
        selected_rows = self.table.selectionModel().selectedRows()
        videos: list[Video] = []
        for idx in selected_rows:
            s = self.proxy.mapToSource(idx)
            v = self.model.get_video(s.row())
            if v:
                videos.append(v)

        if not videos:
            self.selection_summary.emit("")
            return

        count = len(videos)
        total_size = sum(v.file_size or 0 for v in videos)
        total_dur = sum(v.duration or 0 for v in videos)
        heights = [v.height for v in videos if v.height]
        avg_res = f"{int(sum(heights) / len(heights))}p" if heights else "—"

        d_h, d_rem = divmod(int(total_dur), 3600)
        d_m, d_s = divmod(d_rem, 60)
        dur_str = f"{d_h}:{d_m:02d}:{d_s:02d}" if d_h else f"{d_m}:{d_s:02d}"

        summary = (f"已选 {count} 个 | "
                   f"总大小: {format_size(total_size)} | "
                   f"总时长: {dur_str} | "
                   f"平均: {avg_res}")
        self.selection_summary.emit(summary)
