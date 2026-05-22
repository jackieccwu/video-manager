"""Video Archive Manager - Entry point"""
import sys
import os
import logging
from pathlib import Path
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import QTimer

LOG_DIR = Path.home() / ".video-manager"
LOG_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(LOG_DIR / "app.log", encoding="utf-8"),
        logging.StreamHandler(),
    ],
)

log = logging.getLogger("video-manager")


def main():
    log.info("Starting Video Archive Manager")

    # Ensure database is initialized
    from database import init_db
    init_db()

    # Sync storage devices on startup
    from services.device_manager import sync_devices
    sync_devices()

    # Register scrapers
    from scraper.javbus import JavBusScraper
    from scraper.njav import NjavScraper
    from scraper.manager import get_scraper_manager
    manager = get_scraper_manager()
    manager.register(JavBusScraper())   # primary
    manager.register(NjavScraper())     # fallback

    app = QApplication(sys.argv)
    app.setApplicationName("Video Archive Manager")
    app.setOrganizationName("VideoManager")

    # Apply modern dark theme
    app.setStyleSheet("""
        /* ── Global ── */
        QMainWindow {
            background-color: #0f0f1a;
        }
        QWidget {
            font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
            font-size: 13px;
            color: #e0e0e0;
        }

        /* ── Menu Bar ── */
        QMenuBar {
            background-color: #16162a;
            color: #c0c0d0;
            border-bottom: 1px solid #252545;
            padding: 2px;
        }
        QMenuBar::item:selected {
            background-color: #2a2a50;
            border-radius: 4px;
        }
        QMenu {
            background-color: #1a1a30;
            color: #d0d0e0;
            border: 1px solid #303060;
            border-radius: 8px;
            padding: 4px;
        }
        QMenu::item {
            padding: 6px 32px 6px 16px;
            border-radius: 4px;
        }
        QMenu::item:selected {
            background-color: #3a3a70;
        }
        QMenu::separator {
            height: 1px;
            background: #303060;
            margin: 4px 12px;
        }

        /* ── Toolbar ── */
        QToolBar {
            background-color: #16162a;
            border: none;
            border-bottom: 1px solid #252545;
            padding: 4px 8px;
            spacing: 6px;
        }
        QToolBar QToolButton {
            background-color: #252550;
            color: #d0d0e0;
            border: none;
            padding: 6px 14px;
            border-radius: 6px;
        }
        QToolBar QToolButton:hover {
            background-color: #353570;
        }
        QToolBar QToolButton:pressed {
            background-color: #4a4a90;
        }

        /* ── Tree Widget ── */
        QTreeWidget {
            background-color: #12122a;
            color: #d0d0e0;
            border: none;
            outline: none;
            padding: 4px;
        }
        QTreeWidget::item {
            padding: 4px 6px;
            border-radius: 4px;
            margin: 1px 0;
        }
        QTreeWidget::item:selected {
            background-color: #2a2a60;
            color: #ffffff;
        }
        QTreeWidget::item:hover {
            background-color: #1e1e45;
        }
        QTreeWidget::branch {
            background-color: transparent;
        }

        /* ── Table / TableView ── */
        QTableView {
            background-color: #12122a;
            color: #d0d0e0;
            border: none;
            gridline-color: #1e1e3a;
            selection-background-color: #2a2a60;
            selection-color: #ffffff;
            alternate-background-color: #161635;
        }
        QTableView::item {
            padding: 6px 10px;
        }
        QTableView::item:selected {
            background-color: #2a2a60;
        }
        QHeaderView::section {
            background-color: #1a1a35;
            color: #a0a0c0;
            padding: 8px 10px;
            border: none;
            border-right: 1px solid #252550;
            border-bottom: 2px solid #353570;
            font-weight: bold;
        }
        QHeaderView::section:hover {
            background-color: #252550;
            color: #d0d0ff;
        }

        /* ── Tab Widget ── */
        QTabWidget::pane {
            border: none;
            background-color: #12122a;
        }
        QTabBar::tab {
            background-color: #1a1a35;
            color: #9090b0;
            padding: 8px 20px;
            border: none;
            border-top-left-radius: 6px;
            border-top-right-radius: 6px;
            margin-right: 2px;
        }
        QTabBar::tab:selected {
            background-color: #252550;
            color: #ffffff;
            font-weight: bold;
        }
        QTabBar::tab:hover {
            background-color: #202048;
        }

        /* ── Inputs ── */
        QLineEdit {
            background-color: #1a1a35;
            color: #e0e0f0;
            border: 1px solid #353570;
            border-radius: 6px;
            padding: 7px 12px;
            selection-background-color: #4a4a90;
        }
        QLineEdit:focus {
            border-color: #5050a0;
        }
        QComboBox {
            background-color: #1a1a35;
            color: #e0e0f0;
            border: 1px solid #353570;
            border-radius: 6px;
            padding: 7px 12px;
            min-width: 80px;
        }
        QComboBox:hover {
            border-color: #5050a0;
        }
        QComboBox::drop-down {
            border: none;
            padding-right: 8px;
        }
        QComboBox QAbstractItemView {
            background-color: #1a1a30;
            border: 1px solid #303060;
            border-radius: 4px;
            selection-background-color: #3a3a70;
            outline: none;
        }

        /* ── Buttons ── */
        QPushButton {
            background-color: #4040a0;
            color: #ffffff;
            border: none;
            padding: 7px 18px;
            border-radius: 6px;
            font-weight: bold;
        }
        QPushButton:hover {
            background-color: #5050c0;
        }
        QPushButton:pressed {
            background-color: #303080;
        }

        /* ── Progress Dialog ── */
        QProgressDialog {
            background-color: #1a1a30;
            border: 1px solid #303060;
            border-radius: 10px;
        }
        QProgressBar {
            background-color: #1e1e3a;
            border: none;
            border-radius: 4px;
            text-align: center;
            color: #ffffff;
        }
        QProgressBar::chunk {
            background-color: #5050c0;
            border-radius: 4px;
        }

        /* ── Status Bar ── */
        QStatusBar {
            background-color: #16162a;
            color: #8080a0;
            border-top: 1px solid #252545;
        }

        /* ── Splitter ── */
        QSplitter::handle {
            background-color: #1e1e40;
            width: 3px;
        }
        QSplitter::handle:hover {
            background-color: #404080;
        }

        /* ── Scroll Bar ── */
        QScrollBar:vertical {
            background-color: #12122a;
            width: 8px;
            border-radius: 4px;
        }
        QScrollBar::handle:vertical {
            background-color: #353570;
            border-radius: 4px;
            min-height: 30px;
        }
        QScrollBar::handle:vertical:hover {
            background-color: #5050a0;
        }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
            height: 0;
        }
        QScrollBar:horizontal {
            background-color: #12122a;
            height: 8px;
            border-radius: 4px;
        }
        QScrollBar::handle:horizontal {
            background-color: #353570;
            border-radius: 4px;
            min-width: 30px;
        }
        QScrollBar::handle:horizontal:hover {
            background-color: #5050a0;
        }
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
            width: 0;
        }

        /* ── Tooltip ── */
        QToolTip {
            background-color: #1a1a35;
            color: #e0e0f0;
            border: 1px solid #404080;
            border-radius: 4px;
            padding: 4px 8px;
        }

        /* ── QListWidget (grid view) ── */
        QListWidget {
            background-color: #12122a;
            color: #d0d0e0;
            border: none;
            outline: none;
        }
        QListWidget::item {
            border-radius: 6px;
            margin: 4px;
            padding: 4px;
        }
        QListWidget::item:selected {
            background-color: #2a2a60;
        }
        QListWidget::item:hover {
            background-color: #1e1e45;
        }

        /* ── QTextEdit ── */
        QTextEdit {
            background-color: #1a1a2e;
            color: #d0d0e0;
            border: 1px solid #252545;
            border-radius: 6px;
            padding: 8px;
        }

        /* ── QLabel in detail panel ── */
        QLabel {
            color: #d0d0e0;
        }
    """)

    try:
        from ui.main_window import MainWindow
        window = MainWindow()
        window.show()

        # Start file watcher
        from services.watcher import WatcherService
        watcher = WatcherService()

        def start_watcher():
            try:
                watcher.start()
                log.info("File watcher started")
            except Exception as e:
                log.warning(f"File watcher failed to start: {e}")

        # Start watcher after a short delay to let UI load
        QTimer.singleShot(3000, start_watcher)

        # Poll watcher for pending events
        poll_timer = QTimer()
        poll_timer.timeout.connect(watcher.poll)
        poll_timer.start(5000)  # Every 5 seconds

        rc = app.exec()

        watcher.stop()
        log.info("Video Archive Manager exiting")
        sys.exit(rc)

    except Exception as e:
        log.exception("Fatal error during startup")
        QMessageBox.critical(None, "错误", f"启动失败:\n{e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
