# Phase A: Extract Repository Layer

**Date:** 2026-06-30
**Status:** approved

## Motivation

`main_window.py` directly creates SQLAlchemy sessions and constructs queries across 6 methods (~100 lines of DB code). This makes query logic untestable without Qt, duplicates code across view methods, and couples UI refreshes to data access.

## Goal

Extract all Video-table data access into a `VideoRepository` class and pure query-utility functions, so that `main_window.py` only orchestrates UI signals and delegates data access.

## Design

### New files

```
services/
├── query_utils.py        # Pure functions: apply_scope_filter, apply_sort
└── video_repository.py   # VideoRepository class
tests/
└── test_video_repository.py  # Tests (no Qt dependency)
```

### `services/query_utils.py`

Two pure functions extracted from `MainWindow._apply_scope_filter` and `MainWindow._apply_sort`:

- `apply_scope_filter(query, scope: str, values: set) -> query` — adds WHERE clauses for actress/tag/resolution/size filters
- `apply_sort(query, sort_by: str) -> query` — adds ORDER BY for the 5 sort options

No session, no imports from config or models beyond what's needed for filter conditions.

### `services/video_repository.py`

```python
class VideoRepository:
    def list_videos(keyword, scope, selected, sort_by) -> list[Video]
    def list_by_device(serial, scope, selected, sort_by) -> list[Video]
    def list_by_directory(path, serial, scope, selected, sort_by) -> list[Video]
    def get_by_ids(video_ids) -> list[Video]
    def count_by_device(serial) -> int
    def delete_records(video_ids) -> int
    def clear_metadata(video_ids) -> int
```

Each method opens its own session, executes, and closes in a finally block. No session leaks.

### `main_window.py` changes

| Original method | Change |
|---|---|
| `_load_videos` | Replace 25-line query block with `repo.list_videos(...)` |
| `_on_device_selected` | Replace inline query with `repo.list_by_device(...)` |
| `_on_directory_selected` | Replace inline query with `repo.list_by_directory(...)` |
| `_on_move_video` (query part) | Replace batch query with `repo.get_by_ids(...)` |
| `_on_delete_records` (DB part) | Replace with `repo.delete_records(...)` |
| `_on_clear_metadata` (DB part) | Replace with `repo.clear_metadata(...)` |
| `_apply_scope_filter` | Remove — moved to query_utils |
| `_apply_sort` | Remove — moved to query_utils |

`_on_move_video`, `_on_fetch_metadata_batch`, `ScanWorker`, `FetchMetadataWorker` remain unchanged (their DB logic involves cross-entity transactions better suited for future phases).

### Non-goals

- Introducing DI/IoC container (Phase B)
- Extracting move/delete file operations into services
- Changing the config.json ↔ videos.db dual-storage pattern

### Testing

New `tests/test_video_repository.py`:
- Uses real SQLite with `:memory:` or temp file — no Qt dependency
- Tests each Repository method with pre-seeded test data
- Tests scope filter combinations (actress + size, resolution + tag)
- Tests sort order correctness for all 5 sort options
- Tests edge cases: empty keyword, no results, all scopes with no matches
