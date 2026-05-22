from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QListWidget, QListWidgetItem, QAbstractItemView
)
from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QIcon, QPixmap
from models import Video


class VideoGridWidget(QWidget):
    video_selected = Signal(Video)
    video_double_clicked = Signal(Video)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.list_widget = QListWidget()
        self.list_widget.setViewMode(QListWidget.IconMode)
        self.list_widget.setIconSize(QSize(240, 180))
        self.list_widget.setResizeMode(QListWidget.Adjust)
        self.list_widget.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list_widget.itemClicked.connect(self._on_item_clicked)
        self.list_widget.itemDoubleClicked.connect(self._on_item_double_clicked)

        layout.addWidget(self.list_widget)

    def set_videos(self, videos: list[Video]):
        self.list_widget.clear()
        for video in videos:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, video)
            if video.thumbnail_path:
                item.setIcon(QIcon(video.thumbnail_path))
            item.setToolTip(video.file_name)
            # Display name: code_number or file_name
            display_name = video.code_number or video.file_name
            item.setText(display_name)
            self.list_widget.addItem(item)

    def _on_item_clicked(self, item: QListWidgetItem):
        video = item.data(Qt.UserRole)
        if video:
            self.video_selected.emit(video)

    def _on_item_double_clicked(self, item: QListWidgetItem):
        video = item.data(Qt.UserRole)
        if video:
            self.video_double_clicked.emit(video)
