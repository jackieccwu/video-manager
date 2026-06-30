# Phase C: Scraper Improvements — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development

**Goal:** Add priority to scrapers, log errors instead of silently swallowing, clean up expired cache files.

**Architecture:** `BaseScraper` gets a `priority` property (default 0, higher first). `ScraperManager.search()` sorts by priority and logs failures. `_load_cache()` deletes expired files.

**Tech Stack:** Python stdlib logging, JSON cache files.

## Global Constraints

- Only `scraper/` directory files changed + new test file
- `register()` signature unchanged
- `ScrapeResult` unchanged
- Cache key remains `code.upper().strip()`
- JavBus priority=10, Njav priority=5

---

### Task 1: BaseScraper priority + error logging + cache cleanup

**Files:**
- Modify: `scraper/base.py` — add `priority` property to `BaseScraper`
- Modify: `scraper/manager.py` — sort by priority, log errors, delete expired cache
- Modify: `scraper/javbus.py` — set `priority = 10`
- Modify: `scraper/njav.py` — set `priority = 5`

- [ ] **Step 1: Add `priority` to `BaseScraper` in `scraper/base.py`**

```python
class BaseScraper(ABC):
    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @property
    def priority(self) -> int:
        """Higher values are tried first. Default 0."""
        return 0

    @abstractmethod
    def search(self, code_number: str) -> ScrapeResult | None:
        ...
```

- [ ] **Step 2: Set priorities on JavBus and Njav**

In `scraper/javbus.py`, inside the class, add:
```python
    @property
    def priority(self) -> int:
        return 10
```

In `scraper/njav.py`, add:
```python
    @property
    def priority(self) -> int:
        return 5
```

- [ ] **Step 3: Sort by priority + log errors in `scraper/manager.py`**

Add import at top:
```python
import logging
log = logging.getLogger("video-manager.scraper")
```

In `search()`, change the loop:
```python
        for scraper in sorted(self._scrapers, key=lambda s: -s.priority):
            try:
                result = scraper.search(code)
                if result:
                    self._cache[code] = (time.time(), result)
                    self._save_to_disk(code, result)
                    return result
            except Exception:
                log.warning("Scraper %s failed for %s", scraper.name, code, exc_info=True)
```

In `_load_cache()`, change the except:
```python
        except Exception:
            log.warning("Failed to load scraper cache", exc_info=True)
```

- [ ] **Step 4: Clean up expired cache files in `_load_cache()`**

In `_load_cache()`, add cleanup before the existing cutoff logic:

```python
    def _load_cache(self):
        try:
            cutoff = time.time() - CACHE_TTL
            for fname in os.listdir(self._cache_dir):
                if not fname.endswith(".json"):
                    continue
                fpath = os.path.join(self._cache_dir, fname)
                mtime = os.path.getmtime(fpath)
                if mtime <= cutoff:
                    try:
                        os.remove(fpath)
                    except OSError:
                        pass
                    continue
                result = self._load_from_disk(fname[:-5])
                if result:
                    self._cache[fname[:-5]] = (mtime, result)
        except Exception:
            log.warning("Failed to load scraper cache", exc_info=True)
```

- [ ] **Step 5: Verify syntax + run existing tests**

```bash
python -c "import py_compile; py_compile.compile('scraper/base.py', doraise=True); py_compile.compile('scraper/manager.py', doraise=True); py_compile.compile('scraper/javbus.py', doraise=True); py_compile.compile('scraper/njav.py', doraise=True); print('OK')"
python tests/test_metadata.py
python tests/test_list_features.py
```

- [ ] **Step 6: Commit**

```bash
git add scraper/base.py scraper/manager.py scraper/javbus.py scraper/njav.py
git commit -m "feat: scraper priority, error logging, cache cleanup"
```

---

### Task 2: Tests

**Files:**
- Create: `tests/test_scraper_manager.py`

- [ ] **Step 1: Write test file**

```python
"""Tests for ScraperManager — priority, error logging, cache cleanup."""
from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scraper.base import BaseScraper, ScrapeResult
from scraper.manager import ScraperManager, CACHE_TTL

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


class FakeScraper(BaseScraper):
    """Scraper with configurable name, priority, and result."""
    def __init__(self, name="fake", priority=0, result=None, should_raise=False):
        self._name = name
        self._priority = priority
        self._result = result
        self._should_raise = should_raise

    @property
    def name(self) -> str:
        return self._name

    @property
    def priority(self) -> int:
        return self._priority

    def search(self, code_number: str) -> ScrapeResult | None:
        if self._should_raise:
            raise RuntimeError("Simulated network error")
        return self._result


# ── T1: priority ordering ────────────────────

def test_t1_priority_ordering():
    print("\n[T1] scrapers tried in priority order (highest first)")
    call_order = []

    class TrackingScraper(FakeScraper):
        def search(self, code):
            call_order.append(self.name)
            return None

    mgr = ScraperManager()
    mgr.register(TrackingScraper("low", priority=1))
    mgr.register(TrackingScraper("high", priority=10))
    mgr.register(TrackingScraper("mid", priority=5))

    mgr.search("ABC-001")
    check("high first", call_order[0] == "high")
    check("mid second", call_order[1] == "mid")
    check("low third", call_order[2] == "low")


# ── T2: error logged, not swallowed ─────────

def test_t2_error_logged():
    print("\n[T2] scraper errors are logged, not silently swallowed")
    mgr = ScraperManager()
    mgr.register(FakeScraper("bad", priority=10, should_raise=True))
    mgr.register(FakeScraper("good", priority=5,
        result=ScrapeResult(code_number="ABC-001", title="Test")))

    # Capture log
    import io
    log_stream = io.StringIO()
    handler = logging.StreamHandler(log_stream)
    handler.setLevel(logging.WARNING)
    logger = logging.getLogger("video-manager.scraper")
    logger.addHandler(handler)

    result = mgr.search("ABC-001")
    log_output = log_stream.getvalue()
    logger.removeHandler(handler)

    check("still gets result from good scraper", result is not None)
    check("result from good", result.title == "Test")
    check("error logged", "bad" in log_output)


# ── T3: expired cache cleanup ────────────────

def test_t3_cache_cleanup():
    print("\n[T3] expired cache files are deleted on init")
    with tempfile.TemporaryDirectory() as tmp:
        cache_dir = os.path.join(tmp, "scraper_cache")
        os.makedirs(cache_dir)

        # Create an expired cache file (old mtime)
        expired = os.path.join(cache_dir, "OLD-001.json")
        with open(expired, "w") as f:
            json.dump({"code_number": "OLD-001", "title": "Old"}, f)
        old_time = time.time() - CACHE_TTL - 3600  # expired by 1 hour
        os.utime(expired, (old_time, old_time))

        # Create a fresh cache file
        fresh = os.path.join(cache_dir, "NEW-001.json")
        with open(fresh, "w") as f:
            json.dump({"code_number": "NEW-001", "title": "New"}, f)

        # Monkey-patch cache_dir
        mgr = ScraperManager.__new__(ScraperManager)
        mgr._scrapers = []
        mgr._cache = {}
        mgr._cache_dir = cache_dir
        mgr._load_cache()

        check("fresh still on disk", os.path.exists(fresh))
        check("expired deleted", not os.path.exists(expired))
        check("fresh loaded to memory", "NEW-001" in mgr._cache)


# ── Run ──────────────────────────────────────

if __name__ == "__main__":
    print("=" * 60)
    print("Scraper Manager Test Suite")
    print("=" * 60)

    test_t1_priority_ordering()
    test_t2_error_logged()
    test_t3_cache_cleanup()

    print("\n" + "=" * 60)
    print(f"Results: {PASS} passed, {FAIL} failed")
    print("=" * 60)

    if FAIL > 0:
        sys.exit(1)
    print("All tests passed!")
```

- [ ] **Step 2: Run tests**

```bash
python tests/test_scraper_manager.py
```

Expected: ~8 PASS, 0 FAIL

- [ ] **Step 3: Commit**

```bash
git add tests/test_scraper_manager.py
git commit -m "test: scraper priority, error logging, cache cleanup"
```
