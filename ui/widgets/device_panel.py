from __future__ import annotations

import os

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QTreeWidget, QTreeWidgetItem,
    QLabel, QPushButton, QHBoxLayout, QMenu,
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction

from database import get_session
from models import Video
from config import get_config, save_config
from services.device_manager import (
    DeviceInfo, detect_devices, device_for_path, device_info_by_serial,
)


ROLE_KIND = Qt.UserRole + 2   # "all" | "device" | "directory"
ROLE_PATH = Qt.UserRole + 1   # directory path / drive letter / serial
ROLE_SERIAL = Qt.UserRole + 3  # device serial for context-menu ops
ROLE_ONLINE = Qt.UserRole + 4  # bool: whether device is currently online

DEVICE_TYPE_ICONS = {"local": "💽", "removable": "💿", "network": "🌐"}
DEVICE_TYPE_LABELS = {"local": "本地磁盘", "removable": "可移动磁盘", "network": "网络驱动器"}


class DevicePanelWidget(QWidget):
    """Left sidebar: all-videos entry, then one item per known device (by serial)."""

    all_videos_selected = Signal()
    device_selected = Signal(str)              # serial
    directory_selected = Signal(str, str)      # path, serial
    add_directory_requested = Signal(str)      # drive_letter hint
    scan_requested = Signal(str)               # directory path
    device_remove_requested = Signal(str)      # serial

    def __init__(self, parent=None):
        super().__init__(parent)
        self._counts: dict[str, int] = {}  # dir path or serial → video count
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        header = QLabel("💽 存储设备")
        header.setStyleSheet("font-weight: bold; padding: 4px; color: #aaa;")
        layout.addWidget(header)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(True)
        self.tree.setIndentation(12)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.itemClicked.connect(self._on_item_clicked)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)
        layout.addWidget(self.tree, 1)

        btn_layout = QHBoxLayout()
        self.refresh_btn = QPushButton("🔄 刷新设备")
        self.refresh_btn.clicked.connect(self.refresh)
        btn_layout.addWidget(self.refresh_btn)
        layout.addLayout(btn_layout)

    # ── Public API ────────────────────────────────────

    def refresh(self):
        self._load_counts()
        self.tree.clear()
        cfg = get_config()

        # 1. "全部视频"
        total = self._counts.get("__all__", 0)
        all_item = QTreeWidgetItem([f"📋 全部视频 ({total})"])
        all_item.setData(0, ROLE_KIND, "all")
        font = all_item.font(0)
        font.setBold(True)
        all_item.setFont(0, font)
        self.tree.addTopLevelItem(all_item)

        # 2. Detect currently online devices, sync metadata to config
        online = detect_devices()
        online_info_by_serial: dict[str, DeviceInfo] = {}
        for d in online:
            if d.volume_serial:
                online_info_by_serial[d.volume_serial] = d
                # Always sync online device metadata to config so offline
                # display can use the cached values later.
                if d.volume_serial in cfg.devices:
                    cfg.update_device_info(
                        d.volume_serial, d.volume_name,
                        d.drive_letter, d.device_type,
                    )
        save_config()  # persist synced metadata

        # 3. Build tree: one item per serial in config
        for serial, dev_cfg in cfg.devices.items():
            if not dev_cfg.dirs:
                continue
            is_online = serial in online_info_by_serial
            info = online_info_by_serial.get(serial)
            current_letter = info.drive_letter if info else dev_cfg.drive_letter
            vol_name = (info.volume_name if info and info.volume_name
                        else dev_cfg.volume_name or "未知")
            dev_type = info.device_type if info else dev_cfg.device_type

            self._add_device_tree(serial, current_letter, vol_name, dev_type,
                                  dev_cfg.dirs, is_online)

        self.tree.expandAll()

    # ── Internal ──────────────────────────────────────

    def _load_counts(self):
        session = get_session()
        try:
            from sqlalchemy import func
            total = session.query(func.count(Video.id)).scalar() or 0
            self._counts.clear()
            self._counts["__all__"] = total

            cfg = get_config()
            for serial, dev_cfg in cfg.devices.items():
                for d in dev_cfg.dirs:
                    norm = os.path.normpath(d)
                    prefix = norm if norm.endswith("\\") else norm + "\\"
                    cnt = session.query(func.count(Video.id)).filter(
                        Video.source_device_serial == serial,
                        Video.file_path.like(prefix + "%"),
                    ).scalar() or 0
                    # Key by (serial, path) — different devices can share paths
                    self._counts[(serial, d)] = cnt
        finally:
            session.close()

    def _add_device_tree(self, serial: str, letter: str, vol_name: str,
                          dev_type: str, dirs: list[str], is_online: bool):
        icon = DEVICE_TYPE_ICONS.get(dev_type, "💽")
        drive = letter.rstrip("\\") if letter else "?"
        label = f"{icon} {drive} ({vol_name})"
        if not is_online:
            label += " (已离线)"

        dev_item = QTreeWidgetItem([label])
        dev_item.setData(0, ROLE_KIND, "device")
        dev_item.setData(0, ROLE_PATH, letter)
        dev_item.setData(0, ROLE_SERIAL, serial)
        dev_item.setData(0, ROLE_ONLINE, is_online)
        dev_item.setToolTip(0, f"序列号: {serial}\n盘符: {letter}\n卷标: {vol_name}")

        if not is_online:
            dev_item.setForeground(0, Qt.gray)

        self.tree.addTopLevelItem(dev_item)

        for d in dirs:
            d_count = self._counts.get((serial, d), 0)
            child = QTreeWidgetItem([f"📂 {d}  ({d_count})"])
            child.setData(0, ROLE_KIND, "directory")
            child.setData(0, ROLE_PATH, d)
            child.setData(0, ROLE_SERIAL, serial)
            child.setToolTip(0, d)
            dev_item.addChild(child)

    # ── Slots ─────────────────────────────────────────

    def _on_item_clicked(self, item: QTreeWidgetItem, column: int):
        kind = item.data(0, ROLE_KIND)
        path = item.data(0, ROLE_PATH) or ""
        serial = item.data(0, ROLE_SERIAL) or ""

        if kind == "all":
            self.all_videos_selected.emit()
        elif kind == "device":
            self.device_selected.emit(serial)
        elif kind == "directory":
            self.directory_selected.emit(path, serial)

    def _on_context_menu(self, pos):
        item = self.tree.itemAt(pos)
        if not item:
            return
        kind = item.data(0, ROLE_KIND)
        if kind not in ("device", "directory"):
            return

        menu = QMenu(self)
        path = item.data(0, ROLE_PATH) or ""
        serial = item.data(0, ROLE_SERIAL) or ""

        # Resolve the actual directory to scan
        scan_target = ""
        if kind == "directory" and path:
            scan_target = path
        elif kind == "device":
            cfg = get_config()
            dev_cfg = cfg.devices.get(serial)
            if dev_cfg and dev_cfg.dirs:
                scan_target = dev_cfg.dirs[0]

        if scan_target:
            act_scan = QAction(f"扫描: {scan_target}", self)
            can_scan = os.path.exists(scan_target)
            act_scan.setEnabled(can_scan)
            if not can_scan:
                act_scan.setText(f"扫描: {scan_target} (设备未连接)")
            act_scan.triggered.connect(
                lambda checked=False, t=scan_target: self.scan_requested.emit(t))
            menu.addAction(act_scan)

        if kind == "device":
            letter = item.data(0, ROLE_PATH) or ""
            if letter:
                act_add = QAction("为此设备添加目录", self)
                act_add.triggered.connect(
                    lambda checked=False, l=letter: self.add_directory_requested.emit(l))
                menu.addAction(act_add)

            is_online = item.data(0, ROLE_ONLINE)
            if not is_online:
                menu.addSeparator()
                act_remove = QAction("删除此设备", self)
                act_remove.triggered.connect(
                    lambda checked=False, s=serial: self.device_remove_requested.emit(s))
                menu.addAction(act_remove)

        menu.exec(self.tree.viewport().mapToGlobal(pos))
