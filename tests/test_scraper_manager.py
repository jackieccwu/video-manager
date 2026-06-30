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


def test_t1_priority_ordering():
    print("\n[T1] scrapers tried in priority order (highest first)")
    call_order = []

    class TrackingScraper(FakeScraper):
        def search(self, code):
            call_order.append(self.name)
            return None

    with tempfile.TemporaryDirectory() as tmp:
        cache_dir = os.path.join(tmp, "scraper_cache")
        os.makedirs(cache_dir)
        mgr = ScraperManager.__new__(ScraperManager)
        mgr._scrapers = []
        mgr._cache = {}
        mgr._cache_dir = cache_dir
        mgr.register(TrackingScraper("low", priority=1))
        mgr.register(TrackingScraper("high", priority=10))
        mgr.register(TrackingScraper("mid", priority=5))
        mgr.search("ABC-001")

    check("high first", call_order[0] == "high")
    check("mid second", call_order[1] == "mid")
    check("low third", call_order[2] == "low")


def test_t2_error_logged():
    print("\n[T2] scraper errors are logged, not silently swallowed")
    with tempfile.TemporaryDirectory() as tmp:
        cache_dir = os.path.join(tmp, "scraper_cache")
        os.makedirs(cache_dir)
        mgr = ScraperManager.__new__(ScraperManager)
        mgr._scrapers = []
        mgr._cache = {}
        mgr._cache_dir = cache_dir
        mgr.register(FakeScraper("bad", priority=10, should_raise=True))
        mgr.register(FakeScraper("good", priority=5,
            result=ScrapeResult(code_number="ABC-001", title="Test")))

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


def test_t3_cache_cleanup():
    print("\n[T3] expired cache files are deleted on init")
    with tempfile.TemporaryDirectory() as tmp:
        cache_dir = os.path.join(tmp, "scraper_cache")
        os.makedirs(cache_dir)

        expired = os.path.join(cache_dir, "OLD-001.json")
        with open(expired, "w") as f:
            json.dump({"code_number": "OLD-001", "title": "Old"}, f)
        old_time = time.time() - CACHE_TTL - 3600
        os.utime(expired, (old_time, old_time))

        fresh = os.path.join(cache_dir, "NEW-001.json")
        with open(fresh, "w") as f:
            json.dump({"code_number": "NEW-001", "title": "New"}, f)

        mgr = ScraperManager.__new__(ScraperManager)
        mgr._scrapers = []
        mgr._cache = {}
        mgr._cache_dir = cache_dir
        mgr._load_cache()

        check("fresh still on disk", os.path.exists(fresh))
        check("expired deleted", not os.path.exists(expired))
        check("fresh loaded to memory", "NEW-001" in mgr._cache)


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
