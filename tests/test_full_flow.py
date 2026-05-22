"""Comprehensive test suite: add-directory → scan → count → display.

Tests the full device/directory management pipeline against the design spec.
All tests run WITHOUT Qt — they test the data layer and business logic only.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import Config, DeviceConfig, get_config, save_config
from services.device_manager import (
    detect_devices, device_for_path, device_info_by_serial,
)
from database import init_db, get_session
from models import Video
from sqlalchemy import func

PASS = 0
FAIL = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name}  -- {detail}")


# ────────────────────────────────────────────────────────
# T1: Config persistence round-trip
# ────────────────────────────────────────────────────────
def test_t1_config_roundtrip():
    print("\n[T1] Config persistence round-trip")
    cfg = Config()

    # Add a device with metadata
    cfg.add_directory("SERIAL-X", "X:\\videos")
    cfg.update_device_info("SERIAL-X", "MyDrive", "X:\\", "removable")

    # Serialize to temp file
    tmp = str(Path.home() / ".video-manager" / "_test_config.json")
    cfg.save(tmp)

    # Reload
    cfg2 = Config.from_file(tmp)
    check("device count", len(cfg2.devices) == 1,
          f"got {len(cfg2.devices)}")
    check("serial preserved", "SERIAL-X" in cfg2.devices)

    dev = cfg2.devices["SERIAL-X"]
    check("dirs preserved", dev.dirs == ["X:\\videos"],
          f"got {dev.dirs}")
    check("volume_name preserved", dev.volume_name == "MyDrive",
          f"got {dev.volume_name!r}")
    check("drive_letter preserved", dev.drive_letter == "X:\\",
          f"got {dev.drive_letter!r}")
    check("device_type preserved", dev.device_type == "removable",
          f"got {dev.device_type!r}")

    # Cleanup
    os.remove(tmp)


# ────────────────────────────────────────────────────────
# T2: Device detection
# ────────────────────────────────────────────────────────
def test_t2_device_detection():
    print("\n[T2] Device detection")
    devices = detect_devices()
    check("devices detected", len(devices) > 0,
          f"found {len(devices)}")

    for d in devices:
        check(f"  {d.drive_letter}: has serial",
              bool(d.volume_serial),
              f"serial={d.volume_serial!r}")
        check(f"  {d.drive_letter}: has volume_name",
              bool(d.volume_name),
              f"name={d.volume_name!r}")
        check(f"  {d.drive_letter}: has device_type",
              d.device_type in ("local", "removable", "network"),
              f"type={d.device_type!r}")

    # Test device_for_path on a real drive
    if devices:
        d0 = devices[0]
        test_path = d0.drive_letter + "Windows" if d0.drive_letter.endswith(":\\") else d0.drive_letter + "\\Windows"
        serial = device_for_path(test_path)
        check(f"device_for_path({test_path})",
              serial == d0.volume_serial,
              f"expected {d0.volume_serial!r}, got {serial!r}")

    # Test device_info_by_serial
    if devices and devices[0].volume_serial:
        info = device_info_by_serial(devices[0].volume_serial)
        check("device_info_by_serial (online)",
              info is not None)
        if info:
            check("  serial match",
                  info.volume_serial == devices[0].volume_serial)

    # Test offline/fake serial
    info = device_info_by_serial("NONEXISTENT-SERIAL-99999")
    check("device_info_by_serial (offline)",
          info is None)


# ────────────────────────────────────────────────────────
# T3: Add directory flow
# ────────────────────────────────────────────────────────
def test_t3_add_directory():
    print("\n[T3] Add directory flow")
    online = detect_devices()
    if not online:
        print("  SKIP: no devices detected")
        return

    d0 = online[0]
    serial = d0.volume_serial
    if not serial:
        print("  SKIP: device has no serial")
        return

    cfg = Config()
    test_dir = d0.drive_letter + "_test_vm_dir_"

    # Simulate _register_directory
    norm = os.path.normpath(test_dir)
    resolved = device_for_path(norm)
    check("serial resolved", resolved == serial,
          f"expected {serial!r}, got {resolved!r}")

    cfg.add_directory(serial, norm)
    check("dir added", norm in cfg.devices[serial].dirs,
          f"dirs={cfg.devices[serial].dirs}")

    # Capture metadata
    info = device_info_by_serial(serial)
    if info:
        cfg.update_device_info(serial, info.volume_name,
                               info.drive_letter, info.device_type)

    dev = cfg.devices[serial]
    check("volume_name captured", bool(dev.volume_name),
          f"got {dev.volume_name!r}")
    check("drive_letter captured", bool(dev.drive_letter),
          f"got {dev.drive_letter!r}")

    # Duplicate detection (same path, same device)
    cfg.add_directory(serial, norm)
    check("no duplicate dirs",
          cfg.devices[serial].dirs.count(norm) == 1,
          f"count={cfg.devices[serial].dirs.count(norm)}")


# ────────────────────────────────────────────────────────
# T4: Two devices, same drive letter, different serials
# ────────────────────────────────────────────────────────
def test_t4_same_letter_different_serial():
    print("\n[T4] Same drive letter, different serials")
    cfg = Config()

    cfg.add_directory("SERIAL-ALPHA", "E:\\videos")
    cfg.add_directory("SERIAL-BETA", "E:\\other")
    cfg.update_device_info("SERIAL-ALPHA", "DriveA", "E:\\", "removable")
    cfg.update_device_info("SERIAL-BETA", "DriveB", "E:\\", "removable")

    check("two devices", len(cfg.devices) == 2)
    check("ALPHA dirs", cfg.devices["SERIAL-ALPHA"].dirs == ["E:\\videos"])
    check("BETA dirs", cfg.devices["SERIAL-BETA"].dirs == ["E:\\other"])
    check("ALPHA name", cfg.devices["SERIAL-ALPHA"].volume_name == "DriveA")
    check("BETA name", cfg.devices["SERIAL-BETA"].volume_name == "DriveB")

    # all_directories returns everything
    all_d = cfg.all_directories()
    check("all_directories includes both",
          "E:\\videos" in all_d and "E:\\other" in all_d,
          f"got {all_d}")

    # all_online_directories: only online device's dirs
    # SERIAL-ALPHA and SERIAL-BETA are fake serials that won't be online
    online_d = cfg.all_online_directories()
    check("all_online_directories excludes fake serials",
          "E:\\videos" not in online_d and "E:\\other" not in online_d,
          f"got {online_d}")


# ────────────────────────────────────────────────────────
# T5: Scan files → serial assignment
# ────────────────────────────────────────────────────────
def test_t5_scan_serial_assignment():
    print("\n[T5] Scan files → serial assignment")
    from services.scanner import ScanService

    init_db()
    svc = ScanService(generate_thumbnails=False)
    session = get_session()
    try:
        cfg = get_config()
        all_dirs = cfg.all_directories()
        has_dirs = bool(all_dirs)
        check("config has directories", has_dirs,
              f"got {len(all_dirs)} dirs")

        if not has_dirs:
            return

        # Scan the first directory
        test_dir = all_dirs[0]
        exists = os.path.exists(test_dir)
        check(f"directory exists: {test_dir}", exists)

        if not exists:
            return

        count = svc.scan_single_directory(test_dir, session)
        check(f"files scanned", count > 0, f"{count} files")

        # Verify ALL scanned files have source_device_serial
        prefix = test_dir if test_dir.endswith("\\") else test_dir + "\\"
        scanned = session.query(Video).filter(
            Video.file_path.like(prefix + "%")
        ).all()
        all_have_serial = all(v.source_device_serial is not None
                              for v in scanned)
        check("all videos have source_device_serial",
              all_have_serial and len(scanned) > 0,
              f"{sum(1 for v in scanned if v.source_device_serial)}/{len(scanned)} have serial")

        # Verify serial matches expected device
        expected_serial = device_for_path(test_dir)
        if expected_serial and scanned:
            match = all(v.source_device_serial == expected_serial
                       for v in scanned)
            check("serial matches expected device",
                  match,
                  f"expected {expected_serial!r}")
    finally:
        session.close()


# ────────────────────────────────────────────────────────
# T6: Video counting per device (by serial)
# ────────────────────────────────────────────────────────
def test_t6_count_per_device():
    print("\n[T6] Video counting per device (by serial)")
    init_db()
    session = get_session()
    try:
        # Get distinct serials and their counts
        serials = session.query(Video.source_device_serial).distinct().all()
        check("videos have serials", len(serials) > 0,
              f"{len(serials)} distinct serials")

        for (serial,) in serials:
            if not serial:
                continue
            cnt = session.query(func.count(Video.id)).filter(
                Video.source_device_serial == serial
            ).scalar()
            check(f"  serial {serial}: count > 0", cnt > 0,
                  f"count={cnt}")

        # Test: count for a non-existent serial should be 0
        fake_cnt = session.query(func.count(Video.id)).filter(
            Video.source_device_serial == "NONEXISTENT-99999"
        ).scalar()
        check("non-existent serial → 0", fake_cnt == 0,
              f"got {fake_cnt}")

        # Test: total = sum of per-serial counts
        total = session.query(func.count(Video.id)).scalar()
        per_serial_sum = sum(
            session.query(func.count(Video.id)).filter(
                Video.source_device_serial == s
            ).scalar()
            for (s,) in serials if s
        )
        check("total = sum(per-serial counts)",
              total == per_serial_sum,
              f"total={total}, sum={per_serial_sum}")
    finally:
        session.close()


# ────────────────────────────────────────────────────────
# T7: Directory-level counting
# ────────────────────────────────────────────────────────
def test_t7_count_per_directory():
    print("\n[T7] Directory-level counting")
    init_db()
    session = get_session()
    try:
        cfg = get_config()
        for serial, dev_cfg in cfg.devices.items():
            for d in dev_cfg.dirs:
                prefix = d if d.endswith("\\") else d + "\\"
                dir_cnt = session.query(func.count(Video.id)).filter(
                    Video.source_device_serial == serial,
                    Video.file_path.like(prefix + "%"),
                ).scalar()
                device_cnt = session.query(func.count(Video.id)).filter(
                    Video.source_device_serial == serial,
                ).scalar()
                check(f"  dir {d}: count <= device total",
                      (dir_cnt or 0) <= (device_cnt or 0),
                      f"dir={dir_cnt}, device={device_cnt}")
    finally:
        session.close()


# ────────────────────────────────────────────────────────
# T8: _load_counts logic simulation
# ────────────────────────────────────────────────────────
def test_t8_load_counts():
    print("\n[T8] _load_counts logic")
    # This is what device_panel._load_counts does
    init_db()
    session = get_session()
    try:
        cfg = get_config()
        # Count per directory using the same query pattern
        counts: dict[str, int] = {}
        for serial, dev_cfg in cfg.devices.items():
            for d in dev_cfg.dirs:
                norm = os.path.normpath(d)
                prefix = norm if norm.endswith("\\") else norm + "\\"
                cnt = session.query(func.count(Video.id)).filter(
                    Video.source_device_serial == serial,
                    Video.file_path.like(prefix + "%"),
                ).scalar() or 0
                counts[d] = cnt

        for path, cnt in counts.items():
            check(f"  count({path}) = {cnt}", cnt >= 0,
                  f"negative count: {cnt}")

        # total of per-dir counts should be <= global total
        total = session.query(func.count(Video.id)).scalar()
        dir_sum = sum(counts.values())
        check("per-dir sum <= total",
              dir_sum <= total,
              f"dir_sum={dir_sum}, total={total}")
    finally:
        session.close()


# ────────────────────────────────────────────────────────
# T9: all_online_directories behavior
# ────────────────────────────────────────────────────────
def test_t9_online_vs_all_directories():
    print("\n[T9] all_online_directories vs all_directories")
    cfg = get_config()

    all_d = cfg.all_directories()
    online_d = cfg.all_online_directories()

    check("all_directories includes everything",
          len(all_d) >= len(online_d),
          f"all={len(all_d)}, online={len(online_d)}")

    # Fake offline serial should NOT appear in online list
    fake_cfg = Config()
    fake_cfg.add_directory("FAKE-OFFLINE-99999", "Z:\\videos")
    fake_online = fake_cfg.all_online_directories()
    check("fake offline serial not in online list",
          "Z:\\videos" not in fake_online,
          f"got {fake_online}")

    # Directory from real online device SHOULD appear
    online_devices = detect_devices()
    online_serials = {d.volume_serial for d in online_devices
                      if d.volume_serial}
    for serial in cfg.devices:
        if serial in online_serials:
            for d in cfg.devices[serial].dirs:
                check(f"online device dir in online_directories: {d}",
                      d in online_d,
                      f"all_online_directories={online_d}")


# ────────────────────────────────────────────────────────
# T10: Offline device metadata fallback
# ────────────────────────────────────────────────────────
def test_t10_offline_metadata():
    print("\n[T10] Offline device metadata fallback")
    cfg = Config()
    cfg.add_directory("OFFLINE-DEV", "Y:\\movies")
    cfg.update_device_info("OFFLINE-DEV", "OfflineDisk", "Y:\\", "local")

    # Simulate offline: device_info_by_serial returns None
    info = device_info_by_serial("OFFLINE-DEV")
    is_online = info is not None
    check("fake device is offline", not is_online)

    # Fallback to config cache
    dev_cfg = cfg.devices.get("OFFLINE-DEV")
    vol_name = info.volume_name if info and info.volume_name \
        else dev_cfg.volume_name if dev_cfg else ""
    check("offline volume_name from cache",
          vol_name == "OfflineDisk",
          f"got {vol_name!r}")

    # Also test online case: real device should have metadata
    online = detect_devices()
    if online:
        d0 = online[0]
        if d0.volume_serial:
            live_info = device_info_by_serial(d0.volume_serial)
            check("online device has live info",
                  live_info is not None and live_info.volume_name,
                  f"name={live_info.volume_name!r}" if live_info else "None")


# ────────────────────────────────────────────────────────
# Run all tests
# ────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 60)
    print("Video Manager - Full Flow Test Suite")
    print("=" * 60)

    test_t1_config_roundtrip()
    test_t2_device_detection()
    test_t3_add_directory()
    test_t4_same_letter_different_serial()
    test_t5_scan_serial_assignment()
    test_t6_count_per_device()
    test_t7_count_per_directory()
    test_t8_load_counts()
    test_t9_online_vs_all_directories()
    test_t10_offline_metadata()

    print("\n" + "=" * 60)
    print(f"Results: {PASS} passed, {FAIL} failed")
    print("=" * 60)

    if FAIL > 0:
        sys.exit(1)
    else:
        print("All tests passed!")
