from __future__ import annotations

import math

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextEdit, QPushButton, QFrame
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from models import Video
from services.file_utils import format_size


class DetailPanelWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # Thumbnail on top
        self.thumbnail_label = QLabel()
        self.thumbnail_label.setFixedHeight(160)
        self.thumbnail_label.setMinimumWidth(200)
        self.thumbnail_label.setStyleSheet("background-color: #1a1a2e; border-radius: 6px;")
        self.thumbnail_label.setAlignment(Qt.AlignCenter)
        self.thumbnail_label.setText("缩略图")
        layout.addWidget(self.thumbnail_label)

        # Info text below
        self.info_text = QTextEdit()
        self.info_text.setReadOnly(True)
        self.info_text.setStyleSheet("background-color: #1a1a2e; border-radius: 4px; padding: 6px;")
        layout.addWidget(self.info_text, 1)

    def show_video(self, video: Video):
        """Display video details."""
        lines = []
        lines.append(f"文件名: {video.file_name}")
        if video.code_number:
            lines.append(f"番号: {video.code_number}")
        if video.title:
            lines.append(f"片名: {video.title}")
        if video.actresses:
            actress_names = ", ".join(a.name for a in video.actresses)
            lines.append(f"女优: {actress_names}")
        if video.tags:
            tag_names = ", ".join(t.tag_name for t in video.tags)
            lines.append(f"标签: {tag_names}")
        if video.duration and math.isfinite(video.duration):
            m, s = divmod(int(video.duration), 60)
            lines.append(f"时长: {m}:{s:02d}")
        if video.width and video.height:
            lines.append(f"分辨率: {video.width}x{video.height}")
        if video.codec:
            lines.append(f"编码: {video.codec}")
        lines.append(f"大小: {format_size(video.file_size or 0)}")
        lines.append(f"路径: {video.file_path}")

        self.info_text.setPlainText("\n".join(lines))

        if video.thumbnail_path:
            pixmap = QPixmap(video.thumbnail_path)
            if not pixmap.isNull():
                pixmap = pixmap.scaled(240, 180, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.thumbnail_label.setPixmap(pixmap)

    def clear(self):
        self.thumbnail_label.clear()
        self.thumbnail_label.setText("缩略图")
        self.thumbnail_label.setStyleSheet("background-color: #333;")
        self.info_text.clear()

