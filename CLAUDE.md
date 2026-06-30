# CLAUDE.md

## Karpathy's AI Coding Principles

### 1. Think Before Coding
- Surface assumptions before writing code. If unsure, ask — don't silently guess what the user wants.
- When requirements are ambiguous, present tradeoffs and let the user choose.
- Diagnose root causes before applying fixes. A bug repeated 4 times means the architecture is wrong — stop patching, redesign.

### 2. Simplicity First
- Minimal code to solve the problem. No speculative features ("what if they need…").
- If 50 lines can do it, don't write 200. Three similar lines is better than a premature abstraction.
- Don't add a new dependency when stdlib can do it. Delete dead code, don't comment it out.

### 3. Surgical Changes
- Change only what needs changing. Don't refactor unrelated code, fix unrelated indentation, or reorganize imports.
- A clean git diff shows exactly what was needed — no noise.
- When the user says "fix X", they don't mean "fix X and also rewrite Y and clean up Z."

### 4. Goal-Driven Execution
- Define verifiable success criteria before coding. A test that passes = done.
- Every change should have a clear before/after: "before this fix, E drive showed 795; after, it shows its own actual count."
- Don't just write code and move on — verify it works. Run the tests. Start the app. Check the actual behavior.

---

## Project: Video Archive Manager

PySide6 + SQLite desktop app for managing AV video archives.

### Architecture Overview

```
ui/                     # PySide6 UI layer
├── main_window.py      # MainWindow — orchestrates signals, delegates data to Repository
├── widgets/
│   ├── video_table.py  # VideoTableView + VideoTableModel + SortProxy (proxy sort fix)
│   ├── video_grid.py   # Thumbnail grid view (QListWidget, non-virtualized)
│   ├── device_panel.py # Device/directory tree panel
│   ├── detail_panel.py # Video detail + thumbnail display
│   ├── search_bar.py   # Keyword search + scope combo + sort combo
│   └── filter_tags.py  # Checkable filter chips (actress/tag/resolution/size)

services/               # Business logic (no Qt dependency)
├── video_repository.py # VideoRepository — all Video CRUD, injectable session factory
├── query_utils.py      # apply_scope_filter(), apply_sort() — pure functions
├── scanner.py          # ScanService — per-extension rglob + ThreadPoolExecutor(workers=4)
├── watcher.py          # Watchdog file monitor + 2s debounce → scan_file
├── device_manager.py   # Windows vol command / Unix df-based device detection
├── ffmpeg_utils.py     # ffprobe metadata + ffmpeg thumbnail (cached path lookup)
├── file_utils.py       # format_size() — human-readable byte formatting
├── hash_utils.py       # compute_file_hash() — sample-based SHA256 (head+tail)
├── dedup.py            # DedupService — 3-tier duplicate detection
└── organizer.py        # OrganizeService — pattern-based file move + undo

scraper/                # Metadata scraping (pluggable, priority-sorted)
├── base.py             # BaseScraper(ABC) + ScrapeResult dataclass + priority property
├── manager.py          # ScraperManager — priority-sorted search, 7-day TTL cache, error logging
├── code_parser.py      # parse_code_from_filename() — AV code number extraction
├── javbus.py           # JavBusScraper (priority=10)
└── njav.py             # NjavScraper (priority=5)

data/
├── config.json         # Device config: {serial: {dirs, volume_name, drive_letter, device_type}}
└── videos.db           # SQLite via SQLAlchemy ORM (WAL mode, check_same_thread=False)
```

### Key Design Decisions

**Device identity**: volume serial, NOT drive letter. Two USB drives can both be `E:\` at different times.

**Data model**:
- `config.json` → `{devices: {serial: {dirs, volume_name, drive_letter, device_type}}}`
- `videos` table → `source_device_serial` (indexed) is the key link to devices
- `metadata_source` → `""` / `"scraper"` / `"manual"` — user edits are preserved; scraper never overwrites manual

**Repository pattern** (Phase A):
- `VideoRepository(session_factory=None)` — default uses global `get_session()`, accepts injection for tests
- `services/query_utils.py` — `apply_scope_filter()` and `apply_sort()` are pure functions, independently testable
- `main_window.py` delegates all DB queries to Repository; no inline SQLAlchemy in UI layer

**Scanner parallelism** (Phase B):
- `_collect_video_files()` uses per-extension `rglob(f"*{ext}")` — skips non-video files during traversal
- `_scan_paths()` uses `ThreadPoolExecutor(workers=4)` for parallel ffprobe/thumbnail analysis
- Each worker opens its own SQLite session + commits in `finally`; main thread handles progress callbacks

**Sort proxy fix** (SortProxy in video_table.py):
- PySide6 QVariant comparison corrupts Python ints > 2^31-1 (~2 GB), breaking file_size sorting
- `SortProxy.lessThan()` override does direct Python int/float comparison, bypassing QVariant

**Scraper improvements** (Phase C):
- `BaseScraper.priority` property (default 0, higher = tried first): JavBus=10, Njav=5
- `ScraperManager.search()` logs exceptions as `log.warning()` instead of silently swallowing
- `_load_cache()` deletes expired cache files (7-day TTL), logs load failures

### Query Rules (enforced in tests)
- Always filter by `source_device_serial` first, path second. Never path-only.
- Scan only online device directories (`all_online_directories()`)
- Scraper only fills empty fields — never overwrites user edits

### Session Safety
- SQLite WAL mode + `check_same_thread=False` for multi-threaded access
- Repository methods: open session → execute → close in `finally` (no leaks)
- Scanner workers: each opens own session → commit → close (no cross-thread sharing)
- Mutation methods: commit on success, rollback on exception

### Running
```bash
pip install -r requirements.txt
python main.py

# Tests (all run without Qt except test_integration.py):
python tests/test_list_features.py       # 37 tests — filter/size/sort/format
python tests/test_metadata.py            # 22 tests — status/scrape/edit cycle
python tests/test_full_flow.py           # 60 tests — device/scan/count (1 env-specific skip)
python tests/test_video_repository.py    # 51 tests — Repository CRUD (in-memory SQLite)
python tests/test_scanner.py             # 10 tests — collection/parallel/cancel/scan_file
python tests/test_scraper_manager.py     # 9 tests — priority/logging/cache cleanup
# Total: ~189 tests
```

### Never
- Clear `config.json` or `videos.db` unless user explicitly requests it
- Add features not requested — ask first
- Run `test_integration.py` without `--clean` flag (it operates on real DB) — see file header for details
