from __future__ import annotations

import json
import os
from pathlib import Path
from dataclasses import dataclass, field

CONFIG_FILENAME = "config.json"


@dataclass
class DeviceConfig:
    """Per-device configuration stored in config.json."""
    dirs: list[str] = field(default_factory=list)
    volume_name: str = ""          # cached from last detection
    drive_letter: str = ""         # cached from last detection
    device_type: str = "local"     # cached from last detection


@dataclass
class Config:
    """Application configuration persisted to ~/.video-manager/config.json."""
    db_path: str = ""
    thumbnail_dir: str = ""
    devices: dict[str, DeviceConfig] = field(default_factory=dict)
    video_extensions: tuple[str, ...] = (
        ".mp4", ".avi", ".mkv", ".wmv", ".mov", ".flv", ".ts", ".m4v", ".webm",
    )

    def __post_init__(self):
        base = Path(os.getenv("VIDEO_MANAGER_DATA", str(Path.home() / ".video-manager")))
        base.mkdir(parents=True, exist_ok=True)
        self.db_path = str(base / "videos.db")
        self.thumbnail_dir = str(base / "thumbnails")
        Path(self.thumbnail_dir).mkdir(parents=True, exist_ok=True)

    # ── Directory management ────────────────────────

    def add_directory(self, device_serial: str, path: str) -> None:
        """Associate a scan directory with a physical device (by volume serial)."""
        norm = os.path.normpath(path)
        dev = self.devices.setdefault(device_serial, DeviceConfig())
        if norm not in dev.dirs:
            dev.dirs.append(norm)

    def remove_device(self, serial: str) -> None:
        """Remove a device registration by volume serial."""
        if serial in self.devices:
            del self.devices[serial]

    def remove_directory(self, path: str) -> None:
        """Remove a scan directory."""
        norm = os.path.normpath(path)
        for dev in self.devices.values():
            if norm in dev.dirs:
                dev.dirs.remove(norm)
        # Clean up empty devices
        empty = [s for s, d in self.devices.items() if not d.dirs]
        for s in empty:
            del self.devices[s]

    def all_directories(self) -> list[str]:
        """Return all scan directories across all devices (flat list)."""
        result: list[str] = []
        for dev in self.devices.values():
            result.extend(dev.dirs)
        return result

    def all_online_directories(self) -> list[str]:
        """Return scan directories belonging to currently-online devices."""
        from services.device_manager import detect_devices
        online_serials = {d.volume_serial for d in detect_devices()
                          if d.volume_serial}
        result: list[str] = []
        for serial, dev in self.devices.items():
            if serial in online_serials:
                result.extend(dev.dirs)
        return result

    def device_for_path(self, path: str) -> str | None:
        """Return the device serial that owns a given directory path."""
        norm = os.path.normpath(path)
        for serial, dev in self.devices.items():
            if norm in dev.dirs:
                return serial
        return None

    def update_device_info(self, serial: str, volume_name: str,
                           drive_letter: str, device_type: str) -> None:
        """Cache device metadata from runtime detection."""
        if serial in self.devices:
            dev = self.devices[serial]
            dev.volume_name = volume_name
            dev.drive_letter = drive_letter
            dev.device_type = device_type

    # ── Persistence ────────────────────────────────

    @classmethod
    def from_file(cls, path: str) -> Config:
        cfg = cls()
        if not os.path.exists(path):
            return cfg
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        devices_raw = data.get("devices", {})
        for serial, info in devices_raw.items():
            cfg.devices[serial] = DeviceConfig(
                dirs=info.get("dirs", []),
                volume_name=info.get("volume_name", ""),
                drive_letter=info.get("drive_letter", ""),
                device_type=info.get("device_type", "local"),
            )
        return cfg

    def save(self, path: str) -> None:
        devices_out: dict[str, dict] = {}
        for serial, dev in self.devices.items():
            devices_out[serial] = {
                "dirs": dev.dirs,
                "volume_name": dev.volume_name,
                "drive_letter": dev.drive_letter,
                "device_type": dev.device_type,
            }
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"devices": devices_out}, f, indent=2, ensure_ascii=False)


# ── Global singleton ────────────────────────────────────

_config: Config | None = None


def get_config() -> Config:
    global _config
    if _config is None:
        config_path = str(Path.home() / ".video-manager" / CONFIG_FILENAME)
        _config = Config.from_file(config_path)
    return _config


def save_config() -> None:
    cfg = get_config()
    config_path = str(Path.home() / ".video-manager" / CONFIG_FILENAME)
    cfg.save(config_path)
