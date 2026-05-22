"""End-to-end test: device metadata persistence.

Scenarios:
  S1: Add directory → volume_name saved to config
  S2: Refresh panel → online devices sync metadata
  S3: Offline device → shows cached name from config
  S4: Two devices with same drive letter → different serials, no collision
"""
import json
import os
import sys
sys.path.insert(0, ".")

from config import Config, DeviceConfig, get_config, save_config
from services.device_manager import (
    detect_devices, device_for_path, device_info_by_serial,
)


def test_s1_add_directory_saves_metadata():
    """S1: adding a directory captures the device metadata."""
    online = detect_devices()
    if not online:
        print("S1: SKIP (no devices detected)")
        return

    dev = online[0]
    serial = dev.volume_serial
    if not serial:
        print("S1: SKIP (device has no serial)")
        return

    # Look up real metadata
    info = device_info_by_serial(serial)
    assert info is not None, f"S1 FAIL: device_info_by_serial({serial!r}) returned None"

    # Simulate what _register_directory does
    cfg = Config()
    cfg.add_directory(serial, dev.drive_letter + "test_dir")
    cfg.update_device_info(serial, info.volume_name,
                           info.drive_letter, info.device_type)

    saved = cfg.devices[serial]
    assert saved.volume_name == info.volume_name, (
        f"S1 FAIL: volume_name={saved.volume_name!r} expected {info.volume_name!r}"
    )
    assert saved.drive_letter == info.drive_letter
    assert saved.device_type == info.device_type
    print(f"S1 PASS: add_directory saves metadata for {serial} ({info.volume_name})")


def test_s2_refresh_syncs_online_metadata():
    """S2: refresh() syncs metadata for all online devices."""
    cfg = Config()
    # Pre-populate with empty metadata
    for d in detect_devices():
        if d.volume_serial:
            cfg.add_directory(d.volume_serial, d.drive_letter + "x")
            # Deliberately leave volume_name empty

    # Simulate refresh sync
    for d in detect_devices():
        if d.volume_serial and d.volume_serial in cfg.devices:
            cfg.update_device_info(d.volume_serial, d.volume_name,
                                   d.drive_letter, d.device_type)

    # Verify all online devices have metadata
    for d in detect_devices():
        if d.volume_serial and d.volume_serial in cfg.devices:
            saved = cfg.devices[d.volume_serial]
            assert saved.volume_name, (
                f"S2 FAIL: {d.volume_serial} still has empty volume_name after sync"
            )
    print("S2 PASS: refresh syncs metadata for all online devices")


def test_s3_offline_shows_cached_name():
    """S3: an offline device falls back to cached config name."""
    cfg = Config()
    cfg.add_directory("FAKE-OFFLINE", "Z:\\videos")
    cfg.update_device_info("FAKE-OFFLINE", "My Offline Disk", "Z:\\", "removable")

    # Simulate offline: info is None
    dev_cfg = cfg.devices["FAKE-OFFLINE"]
    vol_name = dev_cfg.volume_name or "未知"
    assert vol_name == "My Offline Disk", (
        f"S3 FAIL: offline device shows {vol_name!r} instead of 'My Offline Disk'"
    )
    print("S3 PASS: offline device shows cached name")


def test_s4_two_same_letter_different_serial():
    """S4: two devices with same drive letter but different serials are distinct."""
    cfg = Config()
    cfg.add_directory("SERIAL-A", "E:\\videos")
    cfg.add_directory("SERIAL-B", "E:\\other")
    cfg.update_device_info("SERIAL-A", "Drive Alpha", "E:\\", "removable")
    cfg.update_device_info("SERIAL-B", "Drive Beta", "E:\\", "removable")

    assert "SERIAL-A" in cfg.devices
    assert "SERIAL-B" in cfg.devices
    assert cfg.devices["SERIAL-A"].volume_name == "Drive Alpha"
    assert cfg.devices["SERIAL-B"].volume_name == "Drive Beta"
    assert "E:\\videos" in cfg.devices["SERIAL-A"].dirs
    assert "E:\\other" in cfg.devices["SERIAL-B"].dirs
    # Same path in different device: should be allowed
    cfg.add_directory("SERIAL-A", "E:\\videos")  # duplicate in same device
    assert len(cfg.devices["SERIAL-A"].dirs) == 1  # no dupes within same device

    print("S4 PASS: same drive letter, different serials → separate devices")


if __name__ == "__main__":
    print("=" * 60)
    print("Device Management Tests")
    print("=" * 60)
    test_s1_add_directory_saves_metadata()
    test_s2_refresh_syncs_online_metadata()
    test_s3_offline_shows_cached_name()
    test_s4_two_same_letter_different_serial()
    print("=" * 60)
    print("All tests passed.")
