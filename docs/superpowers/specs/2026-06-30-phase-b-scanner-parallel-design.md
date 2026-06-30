# Phase B: Scanner Refactoring — File Collection Optimization + Thread Pool Analysis

**Date:** 2026-06-30
**Status:** approved

## Motivation

`ScanService._scan_paths()` has two bottlenecks:
1. `_collect_video_files()` uses `root.rglob("*")` and filters by suffix — traverses every file in the directory tree including non-video files (subtitles, cover art, nfo)
2. `_process_file()` runs sequentially — each file waits for the previous one to finish DB query → hash → ffprobe → ffmpeg

## Goal

Speed up scanning by 3-5x through per-extension file traversal and parallel ffprobe/thumbnail analysis.

## Design

### Architecture

```
Before:  ScanService._scan_paths()
         ├── _collect_all()           <- rglob("*") all files
         └── for file in files:       <- single thread
             └── _process_file()

After:   ScanService._scan_paths()
         ├── _collect_all()           <- rglob("*.mp4"), rglob("*.mkv"), ...
         ├── ThreadPoolExecutor(N workers)
         │   ├── thread 1: _process_file(file)  [own session]
         │   ├── thread 2: _process_file(file)  [own session]
         │   └── ...
         ├── main thread: batch commit every N completed files
         ├── main thread: progress callback (thread-safe)
         └── cancel support at both submit and consume phases
```

### Scope changes

`services/scanner.py` only:
- `__init__`: add `workers=4`, `batch_size=20` parameters
- `_collect_video_files`: per-extension `rglob` instead of `rglob("*")`
- `_scan_paths`: thread pool consumption + batch commit in main thread
- `_process_file`: own session per call (thread-safe), no progress callback
- `scan_file`: unchanged — synchronous single-file processing

### Non-goals

- No change to `ScanWorker(QThread)` in `main_window.py`
- No change to `watcher.py`
- No change to ffprobe/ffmpeg timeout handling
- No process pool (thread pool sufficient — ffprobe/ffmpeg are subprocess, release GIL during I/O)

### Thread safety

- Each worker call to `_process_file` opens its own SQLite session
- SQLite WAL mode (`check_same_thread=False` already set in `database.py`) allows concurrent reads
- Main thread session used only for periodic `commit()` — no concurrent writes to the same session
- Progress callback invoked from main thread (not worker threads)

### Cancellation

- Before submitting new tasks: check `_cancel_flag`
- During `as_completed` loop: break on cancel, let inflight tasks finish
- Inflight ffprobe/ffmpeg processes are not killed — they timeout naturally (30s/60s). Kill can be added later if needed.

### Config

- `workers` defaults to 4, tunable via constructor
- `batch_size` defaults to 20, tunable via constructor

## Testing

Update `tests/test_full_flow.py` T4/T5 to verify:
- Scanning with thread pool produces same results as sequential
- Cancel stops new files from being submitted
- `scan_file` still works synchronously

Add `tests/test_scanner.py`:
- Test `_collect_video_files` with temp directory of mixed file types
- Test thread pool produces correct count
- Test cancellation mid-scan
