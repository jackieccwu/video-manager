"""Storage device manager: detects local and removable drives.

On Windows, uses wmic to enumerate logical disks.
On other platforms, uses os.listdir / mount points.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from sqlalchemy.orm import Session
from models import StorageDevice
from database import get_session

log = logging.getLogger("video-manager.devices")


@dataclass
class DeviceInfo:
    volume_name: str
    volume_serial: str
    drive_letter: str
    device_type: str  # "local" | "removable" | "network"


def detect_devices() -> list[DeviceInfo]:
    """Detect all available storage devices."""
    if sys.platform == "win32":
        return _detect_windows()
    else:
        return _detect_unix()


def _detect_windows() -> list[DeviceInfo]:
    """Use WMIC to enumerate drives on Windows."""
    devices = []
    try:
        import ctypes
        drives = ctypes.windll.kernel32.GetLogicalDrives()
        for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            if drives & (1 << (ord(letter) - ord("A"))):
                drive = f"{letter}:\\"
                dtype = ctypes.windll.kernel32.GetDriveTypeW(drive)
                if dtype == 3:  # DRIVE_FIXED
                    dev_type = "local"
                elif dtype == 2:  # DRIVE_REMOVABLE
                    dev_type = "removable"
                elif dtype == 4:  # DRIVE_REMOTE
                    dev_type = "network"
                else:
                    continue

                # Get volume name and serial
                vol_name = ""
                vol_serial = ""
                try:
                    result = subprocess.run(
                        ["cmd", "/c", f"vol {letter}:"],
                        capture_output=True, timeout=5
                    )
                    output = result.stdout.decode("gbk", errors="replace").strip()
                    for line in output.split("\n"):
                        # Chinese: "驱动器 F 中的卷是 Elements" or "卷标"
                        # English: "Volume in drive F is Elements" or "Volume Serial Number"
                        if "中的卷是" in line or "卷标" in line:
                            parts = line.split("是") if "是" in line else line.split(" is ")
                            if len(parts) > 1:
                                vol_name = parts[-1].strip()
                        elif "Volume" in line and "Serial" not in line:
                            parts = line.split(" is ")
                            if len(parts) > 1:
                                vol_name = parts[-1].strip()
                        if "序列号" in line or "Serial" in line:
                            parts = line.split("是") if "是" in line else line.split(" is ")
                            if len(parts) > 1:
                                vol_serial = parts[-1].strip()
                except Exception:
                    log.debug("vol command failed for %s:", letter, exc_info=True)

                devices.append(DeviceInfo(
                    volume_name=vol_name or f"Drive {letter}:",
                    volume_serial=vol_serial,
                    drive_letter=f"{letter}:\\",
                    device_type=dev_type,
                ))
    except Exception:
        log.warning("Device detection failed", exc_info=True)
    return devices


def _detect_unix() -> list[DeviceInfo]:
    """Enumerate mounted volumes on Linux/macOS."""
    devices = []
    try:
        result = subprocess.run(
            ["df", "-h"], capture_output=True, text=True, timeout=5
        )
        for line in result.stdout.strip().split("\n")[1:]:
            parts = line.split()
            if len(parts) >= 6:
                mount = parts[-1]
                if mount.startswith("/media/") or mount.startswith("/mnt/"):
                    devices.append(DeviceInfo(
                        volume_name=os.path.basename(mount),
                        volume_serial="",
                        drive_letter=mount,
                        device_type="removable",
                    ))
    except Exception:
        log.warning("Unix device detection failed", exc_info=True)
    return devices


def device_for_path(path: str) -> str | None:
    """Return the volume serial of the device that hosts *path*, or None."""
    detected = detect_devices()
    norm = os.path.normpath(path)
    # Match by drive letter prefix — the best we can do at runtime
    for dev in detected:
        if norm.upper().startswith(dev.drive_letter.upper()):
            return dev.volume_serial
    return None


def device_info_by_serial(serial: str) -> DeviceInfo | None:
    """Return detected device info for a given volume serial, or None if offline."""
    for dev in detect_devices():
        if dev.volume_serial == serial:
            return dev
    return None


def sync_devices(session: Session | None = None) -> list[StorageDevice]:
    """Sync detected devices with the database. Returns all known devices.

    Matching priority:
    1. volume_serial (unique hardware ID — survives drive letter changes)
    2. drive_letter (fallback for devices without serial, e.g. network drives)
    """
    if session is None:
        session = get_session()

    from datetime import datetime
    now = datetime.utcnow()
    detected = detect_devices()
    known = list(session.query(StorageDevice).all())

    # Index known devices by serial AND by letter
    known_by_serial: dict[str, StorageDevice] = {}
    known_by_letter: dict[str, StorageDevice] = {}
    for d in known:
        if d.volume_serial:
            known_by_serial[d.volume_serial] = d
        if d.drive_letter:
            known_by_letter[d.drive_letter] = d

    matched_ids: set[int] = set()

    for dev_info in detected:
        existing = None

        # 1. Try serial match first (survives drive letter reassignment)
        if dev_info.volume_serial and dev_info.volume_serial in known_by_serial:
            existing = known_by_serial[dev_info.volume_serial]
        # 2. Fall back to drive letter match (only if serial is empty)
        elif not dev_info.volume_serial and dev_info.drive_letter in known_by_letter:
            existing = known_by_letter[dev_info.drive_letter]

        if existing:
            # Update existing — drive letter may have changed (e.g. USB plugged into different port)
            existing.volume_name = dev_info.volume_name or existing.volume_name
            existing.volume_serial = dev_info.volume_serial or existing.volume_serial
            existing.drive_letter = dev_info.drive_letter
            existing.device_type = dev_info.device_type
            existing.last_seen = now
            matched_ids.add(existing.id)
        else:
            new_dev = StorageDevice(
                volume_name=dev_info.volume_name,
                volume_serial=dev_info.volume_serial,
                drive_letter=dev_info.drive_letter,
                device_type=dev_info.device_type,
                last_seen=now,
            )
            session.add(new_dev)
            session.flush()
            matched_ids.add(new_dev.id)

    # Update last_seen for all connected devices
    for dev in known:
        if dev.id in matched_ids:
            dev.last_seen = now

    session.commit()
    return list(session.query(StorageDevice).order_by(StorageDevice.device_type, StorageDevice.drive_letter).all())
