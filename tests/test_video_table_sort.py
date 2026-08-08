"""Isolated checks for table sort indicators and two-level header sorting."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from models import Actress, Video
from ui.widgets.video_table import VideoTableView


class VideoTableSortTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.view = VideoTableView()
        videos = [
            Video(file_path="a", file_name="a", file_size=1,
                  code_number="ZZZ-002", actresses=[Actress(name="Alice")]),
            Video(file_path="b", file_name="b", file_size=1,
                  code_number="AAA-001", actresses=[Actress(name="Bob")]),
            Video(file_path="c", file_name="c", file_size=1,
                  code_number="AAA-001", actresses=[Actress(name="Alice")]),
        ]
        self.view.set_videos(videos)

    def tearDown(self):
        self.view.close()

    def _visible_codes(self):
        return [self.view.proxy.index(row, 3).data()
                for row in range(self.view.proxy.rowCount())]

    def _visible_actresses(self):
        return [self.view.proxy.index(row, 5).data()
                for row in range(self.view.proxy.rowCount())]

    def test_latest_header_is_primary_and_previous_header_breaks_ties(self):
        header = self.view.table.horizontalHeader()
        header.setSortIndicator(3, Qt.AscendingOrder)
        header.setSortIndicator(5, Qt.AscendingOrder)

        self.assertEqual(self._visible_actresses(), ["Alice", "Alice", "Bob"])
        self.assertEqual(self._visible_codes(), ["AAA-001", "ZZZ-002", "AAA-001"])

    def test_code_then_actress_with_descending_primary(self):
        header = self.view.table.horizontalHeader()
        header.setSortIndicator(3, Qt.DescendingOrder)
        header.setSortIndicator(5, Qt.AscendingOrder)

        self.assertEqual(self._visible_actresses(), ["Alice", "Alice", "Bob"])
        self.assertEqual(self._visible_codes(), ["ZZZ-002", "AAA-001", "AAA-001"])

    def test_header_click_restores_sort_arrow(self):
        header = self.view.table.horizontalHeader()
        header.setSortIndicatorShown(False)

        self.view._on_sort_indicator_changed(5, Qt.DescendingOrder)

        self.assertTrue(header.isSortIndicatorShown())
        self.assertEqual(header.sortIndicatorSection(), 5)
        self.assertEqual(header.sortIndicatorOrder(), Qt.DescendingOrder)


if __name__ == "__main__":
    unittest.main()
