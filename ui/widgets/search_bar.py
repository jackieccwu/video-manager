from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QLineEdit, QComboBox, QPushButton
)
from PySide6.QtCore import Signal


class SearchBarWidget(QWidget):
    search_triggered = Signal(str, str, str)  # keyword, filter_type, sort_by
    scan_triggered = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setup_ui()

    def setup_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索文件名、番号、女优...")
        self.search_input.returnPressed.connect(self._on_search)
        layout.addWidget(self.search_input, 3)

        self.filter_combo = QComboBox()
        self.filter_combo.addItems(["全部", "按女优", "按标签", "按番号", "按年份"])
        layout.addWidget(self.filter_combo, 1)

        self.sort_combo = QComboBox()
        self.sort_combo.addItems(["日期最新", "日期最旧", "文件大小", "时长", "名称 A-Z"])
        layout.addWidget(self.sort_combo, 1)

        self.search_btn = QPushButton("搜索")
        self.search_btn.clicked.connect(self._on_search)
        layout.addWidget(self.search_btn)

        self.scan_btn = QPushButton("扫描")
        self.scan_btn.clicked.connect(self.scan_triggered.emit)
        layout.addWidget(self.scan_btn)

    def _on_search(self):
        keyword = self.search_input.text().strip()
        filter_type = self.filter_combo.currentText()
        sort_by = self.sort_combo.currentText()
        self.search_triggered.emit(keyword, filter_type, sort_by)
