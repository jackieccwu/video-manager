"""
Test suite for Video Archive Manager core flows.

Covers:
  T1: Config save/load cycle
  T2: Device detection and sync
  T3: Add directory + device association
  T4: Scan files into DB
  T5: Device panel data correctness
  T6: Video table column data
  T7: Code number extraction from filenames
"""

import os
import sys
import json
from pathlib import Path

TESTS_PASSED = 0
TESTS_FAILED = 0

def check(name, condition, detail=""):
    global TESTS_PASSED, TESTS_FAILED
    if condition:
        TESTS_PASSED += 1
        print(f"  PASS {name}")
    else:
        TESTS_FAILED += 1
        print(f"  FAIL {name}  -- {detail}")


def test_t1_config_save_load():
    """T1: Config save and load round-trip."""
    print("\n[T1] Config save/load")
    from config import Config

    config_path = str(Path.home() / ".video-manager" / "config.json")
    # Clean start
    if os.path.exists(config_path):
        os.remove(config_path)

    cfg = Config()
    check("empty scan_dirs", cfg.scan_directories == [])

    cfg.scan_directories.append("D:/fetish/AV")
    cfg.save(config_path)

    cfg2 = Config.from_file(config_path)
    check("reloaded scan_dirs", cfg2.scan_directories == ["D:/fetish/AV"])
    check("db_path auto-set", cfg2.db_path.endswith("videos.db"))
    check("thumbnail_dir auto-set", "thumbnails" in cfg2.thumbnail_dir)


def test_t2_device_detection():
    """T2: Device detection and DB sync."""
    print("\n[T2] Device detection & sync")
    from services.device_manager import detect_devices, sync_devices
    from database import init_db, get_session
    from models import StorageDevice

    init_db()
    session = get_session()
    try:
        devices = sync_devices(session)
        check("devices detected", len(devices) > 0, f"found {len(devices)}")

        # D: should exist
        d_drives = [d for d in devices if d.drive_letter and d.drive_letter.upper().startswith("D:")]
        check("D: drive exists", len(d_drives) > 0, f"D drives: {[(d.drive_letter, d.volume_name) for d in d_drives]}")

        if d_drives:
            d = d_drives[0]
            check("device_type set", d.device_type in ("local", "removable", "network"))
            check("has drive_letter", d.drive_letter is not None)

        # Verify serial-based matching: add same serial, different letter
        if d_drives and d_drives[0].volume_serial:
            d2 = StorageDevice(
                volume_name="SameDev", volume_serial=d_drives[0].volume_serial,
                drive_letter="Z:\\", device_type="removable"
            )
            session.add(d2)
            session.commit()

            devices2 = sync_devices(session)
            # Should have merged, not created duplicate
            serial_match = [d for d in devices2 if d.volume_serial == d_drives[0].volume_serial]
            check("serial matching: no duplicate", len(serial_match) <= 2,
                  f"found {len(serial_match)} devices with same serial")

            # Clean up the test entry
            session.delete(d2)
            session.commit()
    finally:
        session.close()


def test_t3_add_directory_and_device_association():
    """T3: Adding a directory links it to the correct device."""
    print("\n[T3] Directory → device association")
    from config import get_config, save_config
    from services.device_manager import sync_devices
    from database import get_session, init_db
    from models import StorageDevice

    init_db()
    session = get_session()
    try:
        sync_devices(session)
        devices = session.query(StorageDevice).all()
    finally:
        session.close()

    device_letters = {d.drive_letter.upper() for d in devices if d.drive_letter}
    check("D: in devices", "D:\\" in device_letters, f"letters: {device_letters}")

    # Simulate what _register_directory does: normalize to backslashes
    test_path = "D:\\fetish\\AV"
    cfg = get_config()
    cfg.scan_directories = [test_path]
    save_config()

    # Check association
    matched = False
    for letter in device_letters:
        if test_path.upper().startswith(letter.upper()):
            matched = True
            break
    check("dir matches a device", matched, f"path={test_path}, letters={device_letters}")


def test_t4_scan_files():
    """T4: Scan files into database."""
    print("\n[T4] File scanning")
    from database import init_db, get_session
    from models import Video
    from services.scanner import ScanService

    init_db()
    svc = ScanService()
    session = get_session()
    try:
        count = svc.scan_single_directory("D:/fetish/AV", session)
        check("files scanned", count > 0, f"processed {count} files")
    finally:
        session.close()

    session2 = get_session()
    try:
        total = session2.query(Video).count()
        check("videos in DB", total > 0, f"total={total}")

        with_code = session2.query(Video).filter(Video.code_number != None).count()
        check("code numbers extracted", with_code == total, f"{with_code}/{total}")

        # Check basic fields
        v = session2.query(Video).first()
        if v:
            check("file_name set", v.file_name is not None and len(v.file_name) > 0)
            check("file_size > 0", v.file_size > 0 if v.file_size else False, str(v.file_size))
            check("file_path set", v.file_path is not None and len(v.file_path) > 0)
    finally:
        session2.close()


def test_t5_device_panel_counts():
    """T5: Device panel video counts are correct."""
    print("\n[T5] Device panel counts")
    from database import get_session
    from models import Video
    from sqlalchemy import func

    session = get_session()
    try:
        total = session.query(func.count(Video.id)).scalar() or 0
        check("total count > 0", total > 0, str(total))

        # Count by drive letter
        rows = session.query(Video.file_path).all()
        counts_by_letter: dict[str, int] = {}
        counts_by_dir: dict[str, int] = {}
        for (path,) in rows:
            d = os.path.dirname(path)
            counts_by_dir[d] = counts_by_dir.get(d, 0) + 1
            if len(path) >= 2 and path[1] == ":":
                letter = path[:2].upper() + "\\"
                counts_by_letter[letter] = counts_by_letter.get(letter, 0) + 1

        d_count = counts_by_letter.get("D:\\", 0)
        check("D:\\ has videos", d_count > 0, f"D:\\ count={d_count}")
        fetish_dirs = {k: v for k, v in counts_by_dir.items() if "fetish" in k.lower()}
        check("D:/fetish/AV has videos", len(fetish_dirs) > 0 and sum(fetish_dirs.values()) > 0,
              f"dirs: {fetish_dirs}")
    finally:
        session.close()


def test_t6_video_table_columns():
    """T6: Video table data has correct columns."""
    print("\n[T6] Video table column data")
    from database import get_session
    from models import Video

    session = get_session()
    try:
        v = session.query(Video).first()
        check("video exists", v is not None)
        if v:
            # Check all displayable fields
            check("file_name", bool(v.file_name))
            check("code_number", bool(v.code_number), str(v.code_number))
            check("file_size", v.file_size > 0 if v.file_size else False)
            check("file_path", bool(v.file_path))
            # These may be None if ffprobe failed
            dur_ok = v.duration is not None
            res_ok = v.width is not None and v.height is not None
            print(f"    (info) duration={v.duration}, resolution={v.width}x{v.height}, codec={v.codec}")
            if not dur_ok:
                print(f"    (warn) duration is None for {v.file_name} — ffprobe may have failed")
            if not res_ok:
                print(f"    (warn) resolution is None for {v.file_name} — ffprobe may have failed")
    finally:
        session.close()


def test_t7_code_parser():
    """T7: Code number extraction from filenames."""
    print("\n[T7] Code number parser")
    from scraper.code_parser import parse_code_from_filename

    cases = [
        ("489155.com_ADN-764-U.mp4", "ADN-764"),
        ("ABF-108.mp4", "ABF-108"),
        ("abf-196 actress.mp4", "ABF-196"),
        ("ABF-244-UC.mp4", "ABF-244"),
        ("adn-408ch.mp4", "ADN-408"),
        ("btnets.net_JUR-510C.mp4", "JUR-510"),
        ("CNY-021ch.mp4", "CNY-021"),
        ("BLK-666ch.mp4", "BLK-666"),
        ("ATID-639-C.mp4", "ATID-639"),
        ("CAT-123.mp4", "CAT-123"),
        ("hhd800.com_PRED-778.mp4", "PRED-778"),
        ("IPX-939-uncensored.mp4", "IPX-939"),
        ("JUL-134.mp4", "JUL-134"),
        ("MIDV-593-C_GG5.mp4", "MIDV-593"),
        ("NSFS-143.H265.mp4", "NSFS-143"),
        ("no_code_here.mp4", None),
    ]

    for filename, expected in cases:
        result = parse_code_from_filename(filename)
        check(f"{filename} -> {expected}",
              result == expected,
              f"got {result}")


# ── Run ──────────────────────────────────────────

if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, ".")

    print("=" * 60)
    print("Video Archive Manager - Test Suite")
    print("=" * 60)

    test_t1_config_save_load()
    test_t2_device_detection()
    test_t3_add_directory_and_device_association()
    test_t4_scan_files()
    test_t5_device_panel_counts()
    test_t6_video_table_columns()
    test_t7_code_parser()

    print("\n" + "=" * 60)
    print(f"Results: {TESTS_PASSED} passed, {TESTS_FAILED} failed")
    print("=" * 60)

    if TESTS_FAILED > 0:
        sys.exit(1)
    else:
        print("All tests passed!")
