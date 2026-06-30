# Phase B: Scanner Parallelization — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Speed up video scanning 3-5x via per-extension file traversal and parallel ffprobe/thumbnail analysis using a thread pool.

**Architecture:** `_collect_video_files` switches from `rglob("*")` to per-extension `rglob`; `_scan_paths` submits files to `ThreadPoolExecutor` where each worker calls `_process_file` with its own SQLite session; main thread handles batch commits and progress callbacks.

**Tech Stack:** Python `concurrent.futures.ThreadPoolExecutor`, SQLAlchemy sessions, no new dependencies.

## Global Constraints

- Only `services/scanner.py` is modified; `ScanWorker(QThread)` and `watcher.py` are unchanged
- `scan_file()` API unchanged — synchronous single-file processing
- Each worker thread opens its own SQLite session (thread-safe)
- `_cancel_flag` checked at submit phase and consume phase
- `workers` defaults to 4, `batch_size` defaults to 20
- Use `from __future__ import annotations`

---

## File Structure

```
services/scanner.py           ← MODIFY: _collect_video_files, _process_file, _scan_paths, __init__
tests/test_scanner.py         ← CREATE: tests for new behavior
```

---

### Task 1: Refactor `_collect_video_files` — per-extension traversal

**Files:**
- Modify: `services/scanner.py`

**Interfaces:**
- Produces: `_collect_video_files(self, root: Path, extensions: frozenset) -> list[Path]` — same signature, faster implementation

- [ ] **Step 1: Replace the method body**

In `services/scanner.py`, find `_collect_video_files` (currently at line ~93). Replace:

```python
    def _collect_video_files(self, root: Path, extensions: frozenset[str]) -> list[Path]:
        collected: list[Path] = []
        try:
            for entry in root.rglob("*"):
                if self._cancel_flag.is_set():
                    break
                if entry.is_file() and entry.suffix.lower() in extensions:
                    collected.append(entry)
                    if self._progress_callback:
                        self._progress_callback(0, 0, f"发现: {entry.name}")
        except PermissionError:
            log.info("Permission denied scanning %s", root)
        return collected
```

With:

```python
    def _collect_video_files(self, root: Path, extensions: frozenset[str]) -> list[Path]:
        """Collect video files by per-extension glob (skips non-video files)."""
        collected: list[Path] = []
        try:
            for ext in extensions:
                if self._cancel_flag.is_set():
                    break
                pattern = f"*{ext}"
                for entry in root.rglob(pattern):
                    if self._cancel_flag.is_set():
                        break
                    if entry.is_file():
                        collected.append(entry)
                        if self._progress_callback:
                            self._progress_callback(0, 0, f"发现: {entry.name}")
        except PermissionError:
            log.info("Permission denied scanning %s", root)
        return collected
```

- [ ] **Step 2: Verify with existing tests**

```bash
python tests/test_full_flow.py
```
Expected: T5 scan test still passes (same files collected, just faster).

- [ ] **Step 3: Commit**

```bash
git add services/scanner.py
git commit -m "perf: per-extension rglob in _collect_video_files"
```

---

### Task 2: Thread pool in `_scan_paths` + thread-safe `_process_file`

**Files:**
- Modify: `services/scanner.py`

**Interfaces:**
- Consumes: `_collect_video_files` (from Task 1)
- Produces: `_scan_paths` with thread pool; `_process_file` with own session per call

- [ ] **Step 1: Add `workers` and `batch_size` to `__init__`**

Replace the `__init__` (lines 24-28):

```python
    def __init__(self, generate_thumbnails: bool = True,
                 workers: int = 4, batch_size: int = 20) -> None:
        self._cancel_flag = threading.Event()
        self._progress_callback: Callable[[int, int, str], None] | None = None
        self._generate_thumbnails = generate_thumbnails
        self._workers = workers
        self._batch_size = batch_size
```

- [ ] **Step 2: Add import for ThreadPoolExecutor**

At the top of `services/scanner.py`, add:

```python
from concurrent.futures import ThreadPoolExecutor, as_completed
```

- [ ] **Step 3: Refactor `_process_file` — own session, no progress callback**

Replace the `_process_file` method signature and session handling. The core logic (stat, DB lookup, hash, ffprobe, thumbnail) stays the same but wrapped in its own session:

```python
    def _process_file(self, file_path: Path) -> bool:
        """Process one file with its own session. Called from worker threads."""
        session = get_session()
        try:
            try:
                file_stat = file_path.stat()
            except OSError:
                return False

            file_name = file_path.name
            file_size = file_stat.st_size
            file_path_str = str(file_path)

            existing = session.query(Video).filter(
                Video.file_path == file_path_str
            ).first()

            if existing is not None:
                if existing.file_size == file_size and existing.thumbnail_path:
                    return False
                video = existing
            else:
                video = self._find_renamed(session, file_path)
                if video is None:
                    video = Video(file_path=file_path_str)
                    session.add(video)

            old_name = video.file_name
            video.file_name = file_name
            video.file_size = file_size
            video.file_path = file_path_str

            serial = device_for_path(file_path_str)
            if serial:
                video.source_device_serial = serial

            if not video.code_number or old_name != file_name:
                code = parse_code_from_filename(file_name)
                if code:
                    video.code_number = code

            if not video.file_hash:
                try:
                    video.file_hash = compute_file_hash(file_path)
                except OSError:
                    log.warning("Hash failed for %s", file_path_str)

            try:
                meta = get_video_metadata(file_path)
                video.duration = meta.get("duration")
                video.width = meta.get("width")
                video.height = meta.get("height")
                video.codec = meta.get("codec")
                video.bitrate = meta.get("bitrate")
            except Exception:
                log.warning("ffprobe failed for %s", file_path_str)

            if self._generate_thumbnails:
                try:
                    cfg = get_config()
                    thumb_name = f"{video.file_hash or file_path.stem}.jpg"
                    thumb_path = str(Path(cfg.thumbnail_dir) / thumb_name)
                    result = generate_thumbnail(file_path, thumb_path)
                    if result:
                        video.thumbnail_path = result
                except Exception:
                    log.warning("Thumbnail failed for %s", file_path_str)

            return True
        finally:
            session.close()
```

- [ ] **Step 4: Refactor `_scan_paths` — thread pool submission + consumption**

Replace `_scan_paths` (lines 55-81) with:

```python
    def _scan_paths(self, roots: list[Path], *, session=None) -> int:
        """Shared scan loop with thread pool for parallel analysis."""
        self._cancel_flag.clear()
        close_session = session is None
        if session is None:
            session = get_session()

        cfg = get_config()
        video_exts = frozenset(cfg.video_extensions)
        all_files = self._collect_all(roots, video_exts)
        total = len(all_files)
        completed = 0

        if self._progress_callback:
            self._progress_callback(0, total, "开始并行分析...")

        with ThreadPoolExecutor(max_workers=self._workers) as executor:
            futures = {}
            for file_path in all_files:
                if self._cancel_flag.is_set():
                    break
                future = executor.submit(self._process_file, file_path)
                futures[future] = file_path

            for future in as_completed(futures):
                if self._cancel_flag.is_set():
                    for f in futures:
                        f.cancel()
                    break
                try:
                    if future.result():
                        completed += 1
                except Exception:
                    log.warning("Worker failed", exc_info=True)

                if completed > 0 and completed % self._batch_size == 0:
                    session.commit()
                    if self._progress_callback:
                        self._progress_callback(completed, total,
                            f"已分析: {completed}/{total}")

        session.commit()
        if self._progress_callback:
            self._progress_callback(completed, total, f"完成: {completed}/{total}")

        if close_session:
            session.close()
        return completed
```

- [ ] **Step 5: Verify syntax**

```bash
python -c "import py_compile; py_compile.compile('services/scanner.py', doraise=True); print('OK')"
```

- [ ] **Step 6: Run existing tests**

```bash
python tests/test_full_flow.py
python tests/test_list_features.py
python tests/test_metadata.py
python tests/test_video_repository.py
```

Expected: all pass (with 1 pre-existing T5 serial mismatch).

- [ ] **Step 7: Commit**

```bash
git add services/scanner.py
git commit -m "feat: parallel file analysis with thread pool in scanner"
```

---

### Task 3: Add scanner tests

**Files:**
- Create: `tests/test_scanner.py`

**Interfaces:**
- Consumes: `ScanService` from `services.scanner`

- [ ] **Step 1: Write the test file**

```python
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
    # Use a real directory with known files
    test_dir = "D:/fetish/AV"
    if not os.path.isdir(test_dir):
        print("  SKIP  D:/fetish/AV not found")
        return

    # Sequential
    svc_seq = ScanService(generate_thumbnails=False, workers=1)
    count_seq = svc_seq.scan_single_directory(test_dir)

    # Parallel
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

    # Should have stopped early — count < total files
    all_mp4 = len(glob.glob(os.path.join(test_dir, "*.mp4"), recursive=False))
    check("cancelled early", count < all_mp4 or all_mp4 == 0,
          f"count={count}, total_mp4={all_mp4}")


# ── T4: scan_file still works ────────────────────

def test_t4_scan_file_sync():
    print("\n[T4] scan_file still works synchronously")
    with tempfile.TemporaryDirectory() as tmp:
        from database import init_db, get_session
        from models import Video

        # Create a tiny valid mp4 header (or any file for the test)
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
            test_file.unlink(missing_ok=True)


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
```

- [ ] **Step 2: Run scanner tests**

```bash
python tests/test_scanner.py
```
Expected: T1 passes (temp dir test always works); T2-T3 may skip if D:/fetish/AV missing; T4 passes.

- [ ] **Step 3: Run all other tests**

```bash
python tests/test_full_flow.py
python tests/test_list_features.py
python tests/test_metadata.py
python tests/test_video_repository.py
```

- [ ] **Step 4: Commit**

```bash
git add tests/test_scanner.py
git commit -m "test: add scanner thread pool and collection tests"
```
