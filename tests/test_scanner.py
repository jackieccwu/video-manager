"""Tests for scanner — per-extension collection, thread pool, cancellation."""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.scanner import ScanService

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


# ── T1: per-extension collection skips non-video files ─

def test_t1_collect_by_extension():
    print("\n[T1] _collect_video_files — per-extension rglob")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "a.mp4").touch()
        (root / "b.mkv").touch()
        (root / "c.avi").touch()
        (root / "d.srt").touch()
        (root / "e.jpg").touch()
        (root / "f.nfo").touch()
        sub = root / "subdir"
        sub.mkdir()
        (sub / "g.mp4").touch()
        (sub / "h.txt").touch()

        svc = ScanService(generate_thumbnails=False)
        extensions = frozenset({".mp4", ".mkv", ".avi"})
        files = svc._collect_video_files(root, extensions)

        names = {f.name for f in files}
        check("finds mp4 files", "a.mp4" in names and "g.mp4" in names)
        check("finds mkv", "b.mkv" in names)
        check("finds avi", "c.avi" in names)
        check("skips srt", "d.srt" not in names)
        check("skips jpg", "e.jpg" not in names)
        check("skips nfo", "f.nfo" not in names)
        check("skips txt", "h.txt" not in names)
        check("correct count", len(files) == 4, f"got {len(files)}")


# ── T2: thread pool produces correct count ──────

def test_t2_thread_pool_count():
    print("\n[T2] thread pool scan produces correct count")
    import glob
    test_dir = "D:/fetish/AV"
    if not os.path.isdir(test_dir):
        print("  SKIP  D:/fetish/AV not found")
        return

    svc_seq = ScanService(generate_thumbnails=False, workers=1)
    count_seq = svc_seq.scan_single_directory(test_dir)

    svc_par = ScanService(generate_thumbnails=False, workers=4)
    count_par = svc_par.scan_single_directory(test_dir)

    check("same count seq vs par", count_seq == count_par,
          f"seq={count_seq}, par={count_par}")


# ── T3: cancellation stops submission ────────────

def test_t3_cancellation():
    print("\n[T3] cancel during scan stops new submissions")
    import glob

    test_dir = "D:/fetish/AV"
    if not os.path.isdir(test_dir):
        print("  SKIP  D:/fetish/AV not found")
        return

    svc = ScanService(generate_thumbnails=False, workers=1)

    def cancel_soon():
        time.sleep(0.5)
        svc.cancel()

    t = threading.Thread(target=cancel_soon)
    t.start()
    count = svc.scan_single_directory(test_dir)
    t.join()

    all_mp4 = len(glob.glob(os.path.join(test_dir, "*.mp4"), recursive=False))
    check("cancelled early", count < all_mp4 or all_mp4 == 0,
          f"count={count}, total_mp4={all_mp4}")


# ── T4: scan_file still works ────────────────────

def test_t4_scan_file_sync():
    print("\n[T4] scan_file still works synchronously")
    with tempfile.TemporaryDirectory() as tmp:
        from database import init_db, get_session
        from models import Video
        init_db()

        test_file = Path(tmp) / "test-scan-file.mp4"
        test_file.write_bytes(b"\x00\x00\x00\x18ftypmp42")

        session = get_session()
        try:
            svc = ScanService(generate_thumbnails=False)
            svc.scan_file(test_file, session)
            session.commit()

            video = session.query(Video).filter(
                Video.file_path == str(test_file)
            ).first()
            check("video record created", video is not None)
            check("file_name correct", video.file_name == "test-scan-file.mp4")
        finally:
            session.close()


# ── Run ───────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 60)
    print("Scanner Test Suite")
    print("=" * 60)

    test_t1_collect_by_extension()
    test_t2_thread_pool_count()
    test_t3_cancellation()
    test_t4_scan_file_sync()

    print("\n" + "=" * 60)
    print(f"Results: {PASS} passed, {FAIL} failed")
    print("=" * 60)

    if FAIL > 0:
        sys.exit(1)
    print("All tests passed!")
