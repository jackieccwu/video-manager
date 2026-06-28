from __future__ import annotations

import os
import shutil
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QSplitter,
    QMenuBar, QMenu, QStatusBar, QMessageBox, QProgressDialog,
    QFileDialog, QTabWidget, QToolBar, QApplication,
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QAction

from database import get_session
from models import Video, StorageDevice
from config import get_config, save_config
from services.device_manager import device_for_path, device_info_by_serial
from ui.widgets.device_panel import DevicePanelWidget
from ui.widgets.filter_tags import FilterTagsWidget
from ui.widgets.search_bar import SearchBarWidget
from ui.widgets.video_table import VideoTableView
from ui.widgets.video_grid import VideoGridWidget
from ui.widgets.detail_panel import DetailPanelWidget


# ── Shared progress-dialog dimensions ──────────────────
PROGRESS_WIDTH = 480
PROGRESS_HEIGHT = 160


def _make_progress_dialog(title: str, label: str, parent: QWidget) -> QProgressDialog:
    """Create a consistently-sized modal progress dialog."""
    dlg = QProgressDialog(label, "取消", 0, 0, parent)
    dlg.setWindowTitle(title)
    dlg.setWindowModality(Qt.WindowModal)
    dlg.setMinimumDuration(0)
    dlg.setAutoClose(False)
    dlg.resize(PROGRESS_WIDTH, PROGRESS_HEIGHT)
    dlg.setMinimumSize(PROGRESS_WIDTH, PROGRESS_HEIGHT)
    dlg.setValue(0)
    return dlg


# ── Workers ────────────────────────────────────────────

class ScanWorker(QThread):
    progress = Signal(int, int, str)  # current, total, filename
    finished = Signal(int)            # count

    def __init__(self, directories: list[str], parent=None):
        super().__init__(parent)
        self.directories = directories
        self._svc = None

    def run(self):
        from services.scanner import ScanService
        self._svc = ScanService()
        self._svc.set_progress_callback(lambda c, t, f: self.progress.emit(c, t, f))
        session = get_session()
        try:
            total = 0
            for d in self.directories:
                total += self._svc.scan_single_directory(d, session)
            self.finished.emit(total)
        finally:
            session.close()

    def cancel(self):
        if self._svc:
            self._svc.cancel()


class FetchMetadataWorker(QThread):
    progress = Signal(int, int, str)          # current, total, video_name
    finished = Signal(int, int, int)          # updated, skipped_no_code, not_found

    def __init__(self, video_ids: list[int], parent=None):
        super().__init__(parent)
        self.video_ids = video_ids
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        from scraper.manager import get_scraper_manager
        from models import Actress, Tag, Video as VideoModel
        from database import get_session

        manager = get_scraper_manager()
        session = get_session()
        updated = 0
        skipped_no_code = 0
        not_found = 0
        total = len(self.video_ids)

        try:
            for idx, vid in enumerate(self.video_ids):
                if self._cancelled:
                    break

                video = session.query(VideoModel).get(vid)
                if not video or not video.code_number:
                    skipped_no_code += 1
                    self.progress.emit(idx + 1, total,
                                       video.file_name if video else "")
                    continue

                self.progress.emit(idx + 1, total,
                                   f"查询: {video.code_number}")

                result = manager.search(video.code_number)
                if not result:
                    not_found += 1
                    self.progress.emit(idx + 1, total,
                                       f"未找到: {video.code_number}")
                    continue

                video = session.merge(video)
                if result.title and not video.title:
                    video.title = result.title
                if result.release_year and not video.release_year:
                    video.release_year = result.release_year

                for name in result.actresses:
                    actress = session.query(Actress).filter(
                        Actress.name == name
                    ).first()
                    if not actress:
                        actress = Actress(name=name)
                        session.add(actress)
                        session.flush()
                    if actress not in video.actresses:
                        video.actresses.append(actress)

                # Collect actress names for tag filtering
                actress_names = {a.name for a in video.actresses}

                for tag_name in result.tags:
                    # Skip tags that are actually actress names
                    if tag_name in actress_names:
                        continue
                    tag = session.query(Tag).filter(
                        Tag.tag_name == tag_name
                    ).first()
                    if not tag:
                        tag = Tag(tag_name=tag_name, category="genre")
                        session.add(tag)
                        session.flush()
                    if tag not in video.tags:
                        video.tags.append(tag)

                video.metadata_source = "scraper"
                session.commit()
                updated += 1
                self.progress.emit(idx + 1, total, video.file_name)
        finally:
            session.close()
        self.finished.emit(updated, skipped_no_code, not_found)


# ── Main Window ────────────────────────────────────────

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Video Archive Manager")
        self.resize(1280, 800)
        self.setMinimumSize(960, 600)
        self._current_filters: dict = {}

        self.setup_menu()
        self.setup_toolbar()
        self.setup_ui()
        self.setup_statusbar()
        self.device_panel.refresh()
        self._load_videos()
        self.showMaximized()

    # ── Menu ──────────────────────────────────────────
    def setup_menu(self):
        menubar = self.menuBar()

        file_menu = menubar.addMenu("文件(&F)")
        act_add_dir = QAction("添加扫描目录(&A)", self)
        act_add_dir.triggered.connect(self._add_directory)
        file_menu.addAction(act_add_dir)

        act_scan = QAction("开始扫描(&S)", self)
        act_scan.triggered.connect(self._start_scan)
        file_menu.addAction(act_scan)

        file_menu.addSeparator()
        act_exit = QAction("退出(&X)", self)
        act_exit.triggered.connect(self.close)
        file_menu.addAction(act_exit)

        tools_menu = menubar.addMenu("工具(&T)")
        act_dedup = QAction("去重分析(&D)", self)
        act_dedup.triggered.connect(self._open_dedup)
        tools_menu.addAction(act_dedup)

        act_organize = QAction("整理文件(&O)", self)
        act_organize.triggered.connect(self._open_organize)
        tools_menu.addAction(act_organize)

        help_menu = menubar.addMenu("帮助(&H)")
        act_about = QAction("关于(&A)", self)
        help_menu.addAction(act_about)

    def setup_toolbar(self):
        toolbar = QToolBar("主工具栏")
        self.addToolBar(toolbar)

        toolbar.addAction("添加目录", self._add_directory)
        toolbar.addAction("开始扫描", self._start_scan)
        toolbar.addSeparator()
        toolbar.addAction("获取元数据", self._fetch_metadata)
        toolbar.addAction("去重分析", self._open_dedup)
        toolbar.addAction("整理文件", self._open_organize)

    # ── Central UI ────────────────────────────────────
    def setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(6, 6, 6, 6)
        main_layout.setSpacing(4)

        self.search_bar = SearchBarWidget()
        self.search_bar.search_triggered.connect(self._on_search)
        self.search_bar.scan_triggered.connect(self._start_scan)
        self.search_bar.scope_changed.connect(self._on_scope_changed)
        main_layout.addWidget(self.search_bar)

        # Filter tags (checkable chips, shown when scope ≠ 全部)
        self.filter_tags = FilterTagsWidget()
        self.filter_tags.filters_changed.connect(self._on_tag_filters_changed)
        main_layout.addWidget(self.filter_tags)

        main_splitter = QSplitter(Qt.Horizontal)

        left_panel = QSplitter(Qt.Vertical)

        self.device_panel = DevicePanelWidget()
        self.device_panel.all_videos_selected.connect(lambda: self._load_videos(""))
        self.device_panel.device_selected.connect(self._on_device_selected)
        self.device_panel.directory_selected.connect(self._on_directory_selected)
        self.device_panel.add_directory_requested.connect(self._on_add_to_device)
        self.device_panel.scan_requested.connect(self._on_scan_directory)
        self.device_panel.device_remove_requested.connect(self._on_remove_device)
        left_panel.addWidget(self.device_panel)

        self.detail_panel = DetailPanelWidget()
        left_panel.addWidget(self.detail_panel)

        left_panel.setSizes([400, 300])
        left_panel.setStretchFactor(0, 1)
        left_panel.setStretchFactor(1, 0)
        main_splitter.addWidget(left_panel)

        self.view_tabs = QTabWidget()
        self.video_table = VideoTableView()
        self.video_grid = VideoGridWidget()
        self.view_tabs.addTab(self.video_table, "列表")
        self.view_tabs.addTab(self.video_grid, "缩略图")

        self.video_table.video_selected.connect(self._show_detail)
        self.video_table.move_video_requested.connect(self._on_move_video)
        self.video_table.delete_records_requested.connect(self._on_delete_records)
        self.video_table.delete_files_requested.connect(self._on_delete_files)
        self.video_table.fetch_metadata_requested.connect(self._on_fetch_metadata_batch)
        self.video_table.clear_metadata_requested.connect(self._on_clear_metadata)
        self.video_table.selection_summary.connect(self._on_selection_summary)
        self.video_grid.video_selected.connect(self._show_detail)

        main_splitter.addWidget(self.view_tabs)

        main_splitter.setSizes([260, 1000])
        main_splitter.setStretchFactor(0, 0)
        main_splitter.setStretchFactor(1, 1)
        main_layout.addWidget(main_splitter, 1)

    def setup_statusbar(self):
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("就绪")

    # ── Data Loading ──────────────────────────────────
    def _load_videos(self, keyword: str = "", sort_by: str = ""):
        session = get_session()
        try:
            query = session.query(Video)

            # Keyword search (always across all fields)
            if keyword:
                like = f"%{keyword}%"
                query = query.filter(
                    (Video.file_name.like(like)) |
                    (Video.title.like(like)) |
                    (Video.code_number.like(like)) |
                    (Video.file_path.like(like))
                )

            # Scope-based tag filters
            scope = self.search_bar.scope_combo.currentText()
            selected = self.filter_tags._selected
            if scope != "全部" and selected:
                query = self._apply_scope_filter(query, scope, selected, session)

            if sort_by == "文件大小":
                query = query.order_by(Video.file_size.desc())
            elif sort_by == "时长":
                query = query.order_by(Video.duration.desc())
            elif sort_by == "日期最旧":
                query = query.order_by(Video.created_at.asc())
            elif sort_by == "名称 A-Z":
                query = query.order_by(Video.file_name.asc())
            else:
                query = query.order_by(Video.created_at.desc())

            videos = query.all()
            self.video_table.set_videos(videos)
            self.video_grid.set_videos(videos)

            self.status_bar.showMessage(f"共 {len(videos)} 个视频")
        finally:
            session.close()

    # ── Slots ─────────────────────────────────────────
    def _add_directory(self):
        path = QFileDialog.getExistingDirectory(self, "选择要扫描的目录")
        if not path:
            return
        self._register_directory(path)

    def _on_add_to_device(self, drive_letter: str):
        start_dir = drive_letter if drive_letter else ""
        path = QFileDialog.getExistingDirectory(self, f"为 {drive_letter} 添加目录", start_dir)
        if not path:
            return
        self._register_directory(path)

    def _register_directory(self, path: str):
        norm = os.path.normpath(path)
        serial = device_for_path(norm)
        if not serial:
            QMessageBox.warning(self, "错误",
                                f"无法识别此目录所在的存储设备:\n{norm}")
            return
        cfg = get_config()
        # Check only this specific device — different physical drives
        # can share the same drive letter (Scenario 4).
        dev_cfg = cfg.devices.get(serial)
        if dev_cfg and norm in dev_cfg.dirs:
            QMessageBox.information(self, "提示", "该目录在此设备上已添加过。")
            return
        # Capture device metadata for offline display
        info = device_info_by_serial(serial)
        if info:
            cfg.update_device_info(serial, info.volume_name,
                                   info.drive_letter, info.device_type)
        cfg.add_directory(serial, norm)
        save_config()
        self.device_panel.refresh()
        self.status_bar.showMessage(f"已添加: {norm}")

    def _on_remove_device(self, serial: str):
        """Remove a device registration from config, with option to also delete videos."""
        cfg = get_config()
        dev_cfg = cfg.devices.get(serial)
        if not dev_cfg:
            return
        label = f"{dev_cfg.drive_letter.rstrip(chr(92))} ({dev_cfg.volume_name})"

        session = get_session()
        try:
            video_count = session.query(Video).filter(
                Video.source_device_serial == serial
            ).count()
        finally:
            session.close()

        msg = QMessageBox(self)
        msg.setWindowTitle("确认删除")
        msg.setIcon(QMessageBox.Warning)
        msg.setText(f'删除设备 "{label}"？')
        msg.setInformativeText(
            f"该设备在数据库中有 {video_count} 条视频记录。\n"
            "仅删除设备注册不会删除视频记录，重新添加目录后可恢复关联。"
        )
        btn_unregister = msg.addButton("仅删除设备注册", QMessageBox.AcceptRole)
        btn_delete_all = msg.addButton("删除设备及视频记录", QMessageBox.DestructiveRole)
        btn_cancel = msg.addButton("取消", QMessageBox.RejectRole)
        msg.setDefaultButton(btn_cancel)
        msg.exec()

        clicked = msg.clickedButton()
        if clicked == btn_cancel:
            return

        cfg.remove_device(serial)
        save_config()

        if clicked == btn_delete_all:
            session = get_session()
            try:
                deleted = session.query(Video).filter(
                    Video.source_device_serial == serial
                ).delete(synchronize_session=False)
                session.query(StorageDevice).filter(
                    StorageDevice.volume_serial == serial
                ).delete()
                session.commit()
            finally:
                session.close()
            self.device_panel.refresh()
            self._load_videos()
            self.status_bar.showMessage(
                f"已删除设备及 {deleted} 条视频记录: {label}")
        else:
            self.device_panel.refresh()
            self._load_videos()
            self.status_bar.showMessage(f"已删除设备: {label}")

    # ── Scan ──────────────────────────────────────────
    def _start_scan(self):
        cfg = get_config()
        dirs_to_scan = cfg.all_online_directories()
        if not dirs_to_scan:
            QMessageBox.warning(self, "提示", "请先添加扫描目录且确保设备在线。")
            return

        self._progress_dlg = _make_progress_dialog("扫描视频文件", "正在准备扫描...", self)

        self._worker = ScanWorker(dirs_to_scan)
        self._worker.progress.connect(self._on_scan_progress)
        self._worker.finished.connect(self._on_scan_finished)
        self._progress_dlg.canceled.connect(self._worker.cancel)
        self._worker.start()

    def _on_scan_progress(self, current: int, total: int, filename: str):
        if total > 0 and self._progress_dlg.maximum() != total:
            self._progress_dlg.setMaximum(total)
        if current >= 0 and total > 0:
            self._progress_dlg.setValue(current)
        self._progress_dlg.setLabelText(f"{filename}\n({current}/{total})")

    def _on_scan_directory(self, path: str):
        self._progress_dlg = _make_progress_dialog(f"扫描: {path}", "正在准备扫描...", self)

        self._worker = ScanWorker([path])
        self._worker.progress.connect(self._on_scan_progress)
        self._worker.finished.connect(self._on_scan_finished)
        self._progress_dlg.canceled.connect(self._worker.cancel)
        self._worker.start()

    def _on_scan_finished(self, count: int):
        self._progress_dlg.close()
        self.status_bar.showMessage(f"扫描完成，处理了 {count} 个新/更新文件")
        self.device_panel.refresh()
        self._load_videos()

    # ── Metadata fetch ────────────────────────────────
    def _collect_selected_ids(self) -> list[int]:
        """Collect video IDs from the currently-active view selection."""
        if self.view_tabs.currentIndex() == 0:
            indexes = self.video_table.table.selectionModel().selectedRows()
            ids: list[int] = []
            for idx in indexes:
                src_idx = self.video_table.proxy.mapToSource(idx)
                v = self.video_table.model.get_video(src_idx.row())
                if v:
                    ids.append(v.id)
            return ids
        else:
            items = self.video_grid.list_widget.selectedItems()
            return [it.data(Qt.UserRole).id for it in items if it.data(Qt.UserRole)]

    def _fetch_metadata(self):
        video_ids = self._collect_selected_ids()
        if not video_ids:
            QMessageBox.information(self, "提示", "请先在列表中选择要获取元数据的视频。")
            return

        self._progress_dlg = _make_progress_dialog("获取元数据", "正在准备...", self)
        self._worker = FetchMetadataWorker(video_ids)
        self._worker.progress.connect(self._on_metadata_progress)
        self._worker.finished.connect(self._on_metadata_finished)
        self._progress_dlg.canceled.connect(self._worker.cancel)
        self._worker.start()

    def _on_metadata_progress(self, current: int, total: int, name: str):
        if self._progress_dlg.maximum() != total:
            self._progress_dlg.setMaximum(total)
        self._progress_dlg.setValue(current)
        self._progress_dlg.setLabelText(f"{name}\n({current}/{total})")

    def _on_metadata_finished(self, updated: int, skipped: int, not_found: int):
        self._progress_dlg.close()
        if updated > 0:
            self._load_videos()
            self.device_panel.refresh()
        parts = [f"已获取 {updated} 个"]
        if skipped:
            parts.append(f"{skipped} 个无番号")
        if not_found:
            parts.append(f"{not_found} 个未找到")
        self.status_bar.showMessage("元数据: " + "，".join(parts))

    def _on_search(self, keyword: str, sort_by: str):
        self._load_videos(keyword, sort_by)

    @staticmethod
    def _apply_scope_filter(query, scope: str, values: set[str], session):
        """Apply scope-based filter to query. Returns modified query."""
        from models import Actress, Tag as TagModel, video_actresses, video_tags
        q = query

        if scope == "女优":
            q = q.filter(Video.actresses.any(Actress.name.in_(values)))
        elif scope == "标签":
            q = q.filter(Video.tags.any(TagModel.tag_name.in_(values)))
        elif scope == "解析度":
            conditions = []
            for v in values:
                if v == "4K":
                    conditions.append(Video.height >= 2160)
                elif v == "1080p":
                    conditions.append((Video.height >= 1080) & (Video.height < 2160))
                elif v == "720p":
                    conditions.append((Video.height >= 720) & (Video.height < 1080))
                elif v == "SD":
                    conditions.append(Video.height < 720)
            if conditions:
                from sqlalchemy import or_
                q = q.filter(or_(*conditions))
        elif scope == "档案大小":
            GB = 1073741824
            conditions = []
            for v in values:
                if v == "< 1 GB":
                    conditions.append(Video.file_size < GB)
                elif v == "1-5 GB":
                    conditions.append((Video.file_size >= GB) & (Video.file_size < 5 * GB))
                elif v == "5-10 GB":
                    conditions.append((Video.file_size >= 5 * GB) & (Video.file_size < 10 * GB))
                elif v == "> 10 GB":
                    conditions.append(Video.file_size > 10 * GB)
            if conditions:
                from sqlalchemy import or_
                q = q.filter(or_(*conditions))

        return q

    def _on_scope_changed(self, scope: str):
        self.filter_tags.set_scope(scope)

    def _on_tag_filters_changed(self, selected: list[str]):
        keyword = self.search_bar.search_input.text().strip()
        sort_by = self.search_bar.sort_combo.currentText()
        self._load_videos(keyword, sort_by)

    def _on_device_selected(self, serial: str):
        """Filter videos by device serial (not path prefix)."""
        session = get_session()
        try:
            query = session.query(Video).filter(
                Video.source_device_serial == serial
            )
            # Apply scope filter
            scope = self.search_bar.scope_combo.currentText()
            selected = self.filter_tags._selected
            if scope != "全部" and selected:
                query = self._apply_scope_filter(
                    query, scope, selected, session)
            query = query.order_by(Video.created_at.desc())
            videos = query.all()
            self.video_table.set_videos(videos)
            self.video_grid.set_videos(videos)
            self.status_bar.showMessage(f"共 {len(videos)} 个视频")
        finally:
            session.close()

    def _on_directory_selected(self, path: str, serial: str = ""):
        """Filter videos by directory path AND device serial."""
        session = get_session()
        try:
            query = session.query(Video)
            if serial:
                query = query.filter(Video.source_device_serial == serial)
            prefix = path if path.endswith("\\") else path + "\\"
            query = query.filter(Video.file_path.like(prefix + "%"))
            # Apply scope filter
            scope = self.search_bar.scope_combo.currentText()
            selected = self.filter_tags._selected
            if scope != "全部" and selected:
                query = self._apply_scope_filter(
                    query, scope, selected, session)
            query = query.order_by(Video.created_at.desc())
            videos = query.all()
            self.video_table.set_videos(videos)
            self.video_grid.set_videos(videos)
            self.status_bar.showMessage(f"共 {len(videos)} 个视频")
        finally:
            session.close()

    def _show_detail(self, video: Video):
        self.detail_panel.show_video(video)

    # ── Context menu handlers ────────────────────────

    def _on_move_video(self, video_ids: list):
        """Move one or more video files, preserving subdirectory structure."""
        from PySide6.QtWidgets import QFileDialog
        dest = QFileDialog.getExistingDirectory(self, "选择目标文件夹")
        if not dest:
            return

        # Resolve scan directories for relative-path calculation
        cfg = get_config()
        scan_dirs = cfg.all_directories()
        dest_root = os.path.normpath(dest)

        # Show progress (create with final max to avoid auto-close)
        total = len(video_ids)
        dlg = QProgressDialog("移动中...", "取消", 0, total, self)
        dlg.setWindowTitle("移动文件")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.resize(PROGRESS_WIDTH, PROGRESS_HEIGHT)
        dlg.show()
        QApplication.processEvents()

        # Cache device detection — expensive (vol command per drive)
        from services.device_manager import detect_devices as _detect_devices
        _online_devices = _detect_devices()

        def _serial_for_path(p: str) -> str | None:
            n = os.path.normpath(p)
            for dev in _online_devices:
                if n.upper().startswith(dev.drive_letter.upper()):
                    return dev.volume_serial
            return None

        # Fetch all videos in one query, skip relationships
        from sqlalchemy.orm import load_only, noload
        session = get_session()
        all_videos = (session.query(Video)
                      .options(load_only(Video.id, Video.file_path,
                                         Video.file_name),
                               noload(Video.actresses),
                               noload(Video.tags))
                      .filter(Video.id.in_(video_ids))
                      .all())
        video_map = {v.id: v for v in all_videos}

        moved = 0
        skipped_exists = 0
        errors: list[str] = []

        for i, vid in enumerate(video_ids):
            if dlg.wasCanceled():
                break
            dlg.setValue(i)
            dlg.setLabelText(f"移动中... ({i + 1}/{total})")
            QApplication.processEvents()

            video = video_map.get(vid)
            if not video or not os.path.exists(video.file_path):
                errors.append(f"文件不存在: {video.file_name if video else '?'}")
                continue

            src = os.path.normpath(video.file_path)

            # Preserve relative subdirectory from scan root
            target_dir = dest_root
            for sd in scan_dirs:
                sd_norm = os.path.normpath(sd)
                if os.path.normcase(src).startswith(os.path.normcase(sd_norm)):
                    rel = os.path.dirname(src[len(sd_norm):].lstrip("\\/"))
                    if rel and rel != sd_norm:
                        target_dir = os.path.normpath(
                            os.path.join(dest_root, rel))
                    break

            new_path = os.path.normpath(
                os.path.join(target_dir, os.path.basename(src)))

            if os.path.normcase(new_path) == os.path.normcase(src):
                continue
            if os.path.exists(new_path):
                skipped_exists += 1
                continue

            # Update DB FIRST so watcher won't delete the record
            video.file_path = new_path
            video.file_name = os.path.basename(new_path)
            serial = _serial_for_path(new_path)
            if serial:
                video.source_device_serial = serial

            try:
                os.makedirs(os.path.dirname(new_path), exist_ok=True)
                shutil.move(src, new_path)
                moved += 1
            except OSError as e:
                video.file_path = src
                video.file_name = os.path.basename(src)
                errors.append(f"{video.file_name}: {e}")

        session.commit()  # single commit for all moves

        dlg.setValue(total)
        session.close()

        self._load_videos()
        self.device_panel.refresh()

        msg = f"已移动 {moved} 个"
        if skipped_exists:
            msg += f"，{skipped_exists} 个跳过（目标已存在）"
        if errors:
            msg += f"，{len(errors)} 个失败"
            QMessageBox.warning(self, "部分失败", "\n".join(errors[:5]))
        self.status_bar.showMessage(msg)

    def _on_delete_records(self, video_ids: list[int]):
        """Remove video records from DB (keep files on disk)."""
        count = len(video_ids)
        reply = QMessageBox.question(
            self, "确认删除",
            f"确定要删除 {count} 个视频记录吗？\n（文件不会从磁盘删除）",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return

        session = get_session()
        try:
            deleted = session.query(Video).filter(
                Video.id.in_(video_ids)
            ).delete(synchronize_session=False)
            session.commit()
            self._load_videos()
            self.device_panel.refresh()
            self.status_bar.showMessage(f"已删除 {deleted} 条记录")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"删除失败:\n{e}")
        finally:
            session.close()

    def _on_delete_files(self, video_ids: list[int]):
        """Remove video records from DB AND delete files from disk."""
        count = len(video_ids)
        reply = QMessageBox.question(
            self, "确认删除",
            f"确定要删除 {count} 个视频及其文件吗？\n⚠ 文件将被永久删除！",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return

        session = get_session()
        try:
            videos = session.query(Video).filter(
                Video.id.in_(video_ids)
            ).all()
            deleted = 0
            for v in videos:
                if v.file_path and os.path.exists(v.file_path):
                    try:
                        os.remove(v.file_path)
                    except OSError:
                        pass
                session.delete(v)
                deleted += 1
            session.commit()
            self._load_videos()
            self.device_panel.refresh()
            self.status_bar.showMessage(f"已删除 {deleted} 个视频及文件")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"删除失败:\n{e}")
        finally:
            session.close()

    def _on_clear_metadata(self, video_ids: list[int]):
        """Clear metadata fields so they can be re-scraped."""
        reply = QMessageBox.question(
            self, "确认清除",
            f"确定要清除 {len(video_ids)} 个视频的元数据吗？\n（标题/女优/标签/年份将被清空，可重新获取）",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return

        session = get_session()
        try:
            videos = session.query(Video).filter(Video.id.in_(video_ids)).all()
            for v in videos:
                v.title = None
                v.release_year = None
                v.metadata_source = ""
                v.actresses.clear()
                v.tags.clear()
            session.commit()
            self._load_videos()
            self.device_panel.refresh()
            self.status_bar.showMessage(f"已清除 {len(videos)} 个视频的元数据")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"清除失败:\n{e}")
        finally:
            session.close()

    def _on_fetch_metadata_batch(self, video_ids: list[int]):
        """Fetch metadata for selected videos (called from context menu)."""
        if not video_ids:
            return
        self._progress_dlg = _make_progress_dialog("获取元数据", "正在准备...", self)
        self._worker = FetchMetadataWorker(video_ids)
        self._worker.progress.connect(self._on_metadata_progress)
        self._worker.finished.connect(self._on_metadata_finished)
        self._progress_dlg.canceled.connect(self._worker.cancel)
        self._worker.start()

    def _on_selection_summary(self, text: str):
        """Display selection summary in status bar, or restore video count."""
        if text:
            self.status_bar.showMessage(text)
        else:
            # Restore: count total from current view
            # (rely on _load_videos having set the count previously)
            pass

    def closeEvent(self, event):
        self.video_table.save_state()
        super().closeEvent(event)

    def _open_dedup(self):
        QMessageBox.information(self, "去重分析", "去重功能将在 Phase 5 实现")

    def _open_organize(self):
        QMessageBox.information(self, "整理文件", "整理功能将在 Phase 5 实现")
