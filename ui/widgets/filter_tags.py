"""Checkable filter tags widget — shows below search bar when a scope is selected."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QPushButton, QScrollArea, QFrame,
)
from PySide6.QtCore import Qt, Signal


class FilterTagsWidget(QFrame):
    """Horizontal scrollable row of checkable filter chips."""

    filters_changed = Signal(list)  # list of selected values

    SCOPES = ["全部", "女优", "标签", "解析度", "档案大小"]

    RESOLUTION_OPTIONS = ["4K", "1080p", "720p", "SD"]
    SIZE_OPTIONS = ["< 1 GB", "1-5 GB", "5-10 GB", "> 10 GB"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._buttons: list[QPushButton] = []
        self._selected: set[str] = set()
        self._scope = "全部"
        self.setFrameStyle(QFrame.NoFrame)
        self.setVisible(False)
        self.setup_ui()

    def setup_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(4)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFixedHeight(36)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")

        self._container = QWidget()
        self._container.setStyleSheet("background: transparent;")
        self._tag_layout = QHBoxLayout(self._container)
        self._tag_layout.setContentsMargins(0, 0, 0, 0)
        self._tag_layout.setSpacing(4)
        self._tag_layout.addStretch()
        self._scroll.setWidget(self._container)

        layout.addWidget(self._scroll)

        self._btn_clear = QPushButton("✕ 清除")
        self._btn_clear.setFixedHeight(26)
        self._btn_clear.setStyleSheet(
            "QPushButton { background: #3a3a50; color: #aaa; border: none; "
            "border-radius: 4px; padding: 2px 8px; font-size: 11px; }"
            "QPushButton:hover { background: #555570; color: #fff; }"
        )
        self._btn_clear.clicked.connect(self._clear_all)
        layout.addWidget(self._btn_clear)

    # ── Public ──────────────────────────────────────

    def set_scope(self, scope: str):
        """Load options for the given scope. '全部' hides the widget."""
        self._scope = scope
        self._selected.clear()
        self._clear_buttons()

        if scope == "全部":
            self.hide()
            return

        options: list[str] = []
        if scope == "女优":
            options = self._load_actresses()
        elif scope == "标签":
            options = self._load_tags()
        elif scope == "解析度":
            options = list(self.RESOLUTION_OPTIONS)
        elif scope == "档案大小":
            options = list(self.SIZE_OPTIONS)

        if not options:
            placeholder = QPushButton("（暂无数据，请先扫描并获取元数据）")
            placeholder.setEnabled(False)
            placeholder.setFixedHeight(24)
            placeholder.setStyleSheet(
                "QPushButton { background: transparent; color: #666; border: none; "
                "padding: 2px 10px; font-size: 11px; }")
            self._buttons.append(placeholder)
            self._tag_layout.insertWidget(self._tag_layout.count() - 1, placeholder)
        else:
            for name in options:
                btn = QPushButton(name)
                btn.setCheckable(True)
                btn.setFixedHeight(24)
                btn.setStyleSheet(self._chip_style(False))
                btn.toggled.connect(lambda checked, n=name: self._on_toggle(n, checked))
                self._buttons.append(btn)
                self._tag_layout.insertWidget(self._tag_layout.count() - 1, btn)

        self.show()

    def clear(self):
        """Reset to '全部' scope."""
        self._selected.clear()
        self._clear_buttons()
        self._scope = "全部"
        self.hide()

    # ── Internal ────────────────────────────────────

    def _on_toggle(self, name: str, checked: bool):
        if checked:
            self._selected.add(name)
        else:
            self._selected.discard(name)
        # Update button style
        for btn in self._buttons:
            if btn.text() == name:
                btn.setStyleSheet(self._chip_style(checked))
                break
        self.filters_changed.emit(list(self._selected))

    def _clear_all(self):
        for btn in self._buttons:
            btn.setChecked(False)
        self._selected.clear()
        self.filters_changed.emit([])

    def _clear_buttons(self):
        for btn in self._buttons:
            self._tag_layout.removeWidget(btn)
            btn.deleteLater()
        self._buttons.clear()

    @staticmethod
    def _load_actresses() -> list[str]:
        from database import get_session
        from models import Actress
        from sqlalchemy import func
        session = get_session()
        try:
            rows = (session.query(Actress.name, func.count(Actress.id))
                    .join(Actress.videos)
                    .group_by(Actress.id)
                    .order_by(func.count(Actress.id).desc())
                    .limit(100)
                    .all())
            return [r[0] for r in rows]
        finally:
            session.close()

    @staticmethod
    def _load_tags() -> list[str]:
        from database import get_session
        from models import Tag as TagModel
        from sqlalchemy import func
        session = get_session()
        try:
            rows = (session.query(TagModel.tag_name, func.count(TagModel.id))
                    .join(TagModel.videos)
                    .group_by(TagModel.id)
                    .order_by(func.count(TagModel.id).desc())
                    .limit(100)
                    .all())
            return [r[0] for r in rows]
        finally:
            session.close()

    @staticmethod
    def _chip_style(checked: bool) -> str:
        if checked:
            return (
                "QPushButton { background: #5050c0; color: #fff; border: none; "
                "border-radius: 10px; padding: 2px 10px; font-size: 11px; }"
                "QPushButton:hover { background: #6060d0; }"
            )
        return (
            "QPushButton { background: #2a2a40; color: #aaa; border: none; "
            "border-radius: 10px; padding: 2px 10px; font-size: 11px; }"
            "QPushButton:hover { background: #3a3a60; color: #ddd; }"
        )
