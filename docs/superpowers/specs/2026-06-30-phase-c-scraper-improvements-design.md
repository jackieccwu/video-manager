# Phase C: Scraper Improvements — Priority, Error Logging, Cache Cleanup

**Date:** 2026-06-30
**Status:** approved

## Changes

### 1. Explicit priority (`scraper/base.py`)

- `BaseScraper` gains `priority: int` property, default 0
- Updated `__init__.py` exports (unchanged — priority is a property on existing class)

### 2. Log warnings on scraper errors (`scraper/manager.py`)

- `search()`: `except Exception: continue` → `except Exception: log.warning(...)`
- `_load_cache()`: `except Exception: pass` → `except Exception: log.warning(...)`

### 3. Cleanup expired cache files (`scraper/manager.py`)

- `_load_cache()`: remove `.json` files older than `CACHE_TTL`

### Non-goals

- No change to cache key (remains `code.upper().strip()`)
- No change to `ScrapeResult` or `register()`

## Scraper priorities

| Scraper | Priority |
|---------|----------|
| JavBusScraper | 10 |
| NjavScraper | 5 |

Default is 0 — user-created scrapers without explicit priority run last.

## Testing

- Test priority ordering: register two fake scrapers with different priorities, verify higher-priority tried first
- Test error logging: register a throwing scraper, verify it doesn't crash and warning is logged
- Test cache cleanup: create expired cache files, call `_load_cache`, verify they're deleted
