"""ScraperManager: coordinates multiple scrapers with caching."""

from __future__ import annotations

import json
import os
import time
import logging
from pathlib import Path
from scraper.base import BaseScraper, ScrapeResult

log = logging.getLogger("video-manager.scraper")

CACHE_TTL = 7 * 24 * 3600  # 7 days


class ScraperManager:
    def __init__(self):
        self._scrapers: list[BaseScraper] = []
        self._cache: dict[str, tuple[float, ScrapeResult]] = {}
        self._cache_dir = str(Path.home() / ".video-manager" / "scraper_cache")
        os.makedirs(self._cache_dir, exist_ok=True)
        self._load_cache()

    def register(self, scraper: BaseScraper):
        self._scrapers.append(scraper)

    def get_all(self) -> list[BaseScraper]:
        return list(self._scrapers)

    def search(self, code_number: str) -> ScrapeResult | None:
        """Search all registered scrapers. Returns first successful result.
        Results are cached for 7 days."""
        code = code_number.upper().strip()

        # Check memory cache
        if code in self._cache:
            ts, result = self._cache[code]
            if time.time() - ts < CACHE_TTL:
                return result

        # Check disk cache
        disk_result = self._load_from_disk(code)
        if disk_result:
            self._cache[code] = (time.time(), disk_result)
            return disk_result

        # Query scrapers
        for scraper in sorted(self._scrapers, key=lambda s: -s.priority):
            try:
                result = scraper.search(code)
                if result:
                    self._cache[code] = (time.time(), result)
                    self._save_to_disk(code, result)
                    return result
            except Exception:
                log.warning("Scraper %s failed for %s", scraper.name, code, exc_info=True)

        return None

    # ── Cache Persistence ────────────────────────────

    def _cache_path(self, code: str) -> str:
        return os.path.join(self._cache_dir, f"{code}.json")

    def _load_cache(self):
        """Preload recent cache entries into memory. Delete expired files."""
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

    def _load_from_disk(self, code: str) -> ScrapeResult | None:
        path = self._cache_path(code)
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return ScrapeResult(
                code_number=data.get("code_number", code),
                title=data.get("title", ""),
                release_year=data.get("release_year"),
                actresses=data.get("actresses", []),
                tags=data.get("tags", []),
                studio=data.get("studio", ""),
                series=data.get("series", ""),
                source=data.get("source", "cache"),
            )
        except Exception:
            return None

    def _save_to_disk(self, code: str, result: ScrapeResult):
        try:
            with open(self._cache_path(code), "w", encoding="utf-8") as f:
                json.dump({
                    "code_number": result.code_number,
                    "title": result.title,
                    "release_year": result.release_year,
                    "actresses": result.actresses,
                    "tags": result.tags,
                    "studio": result.studio,
                    "series": result.series,
                    "source": result.source,
                }, f, ensure_ascii=False, indent=2)
        except Exception:
            pass


# Global singleton
_scraper_manager: ScraperManager | None = None


def get_scraper_manager() -> ScraperManager:
    global _scraper_manager
    if _scraper_manager is None:
        _scraper_manager = ScraperManager()
    return _scraper_manager
