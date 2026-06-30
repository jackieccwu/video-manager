"""Njav.tv metadata scraper — fallback when JavBus doesn't have the code."""

from __future__ import annotations

import logging
import re

import httpx
from bs4 import BeautifulSoup

from scraper.base import BaseScraper, ScrapeResult

log = logging.getLogger("video-manager.scraper.njav")

YEAR_PATTERN = re.compile(r"\b(19|20)\d{2}\b")


class NjavScraper(BaseScraper):
    """Scrape metadata from njav.tv by code number."""

    BASE = "https://njav.tv/en/v"

    @property
    def name(self) -> str:
        return "njav"

    @property
    def priority(self) -> int:
        return 5

    def search(self, code_number: str) -> ScrapeResult | None:
        code = code_number.upper().strip()
        url = f"{self.BASE}/{code}"

        try:
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
                "Accept-Language": "zh-CN,zh;q=0.9",
                "Accept": "text/html,application/xhtml+xml",
            }
            client = httpx.Client(
                headers=headers, follow_redirects=True, timeout=15,
            )
            resp = client.get(url)

            if resp.status_code != 200:
                return None

            soup = BeautifulSoup(resp.text, "html.parser")

            # njav puts metadata in the <title> tag:
            #   "CODE Watch Online, Actress, Title - site suffix"
            title_tag = soup.find("title")
            if not title_tag:
                return None

            raw = title_tag.get_text(strip=True)
            # Valid pages contain "Watch Online"; empty/not-found pages don't
            if not raw or "Watch Online" not in raw:
                return None

            # Remove known suffixes
            for suffix in (" - 123AV", " - njav", " - Njav",
                           "MissAv, 123AV - 123AV"):
                raw = raw.replace(suffix, "")
            raw = raw.strip().rstrip("-").strip()

            # Split on "Watch Online" to separate code from metadata
            parts = raw.split("Watch Online", 1)
            if len(parts) != 2:
                return None

            rest = parts[1].strip().lstrip(",").strip()

            # Try to extract year
            release_year = None
            year_match = YEAR_PATTERN.search(rest)
            if year_match:
                release_year = int(year_match.group(0))

            # Split by commas — actresses come before title, are short + few words
            fields = [f.strip() for f in rest.split(",") if f.strip()]

            _SITE_NAMES = frozenset({"123AV", "MissAv", "njav", "Njav"})
            actresses: list[str] = []
            title_parts: list[str] = []
            for field in fields:
                if field in _SITE_NAMES:
                    continue
                words = field.split()
                # Actress: 2 words, ≤25 chars, before any title text.
                # Single-word fields go to title (actress names on njav
                # are romaji First+Last; titles are sometimes single words).
                if not title_parts and len(words) == 2 and len(field) <= 25:
                    actresses.append(field)
                else:
                    title_parts.append(field)

            title = " ".join(title_parts) if title_parts else rest

            if not title and not actresses:
                return None

            return ScrapeResult(
                code_number=code,
                title=title[:500],
                release_year=release_year,
                actresses=actresses,
                tags=[],
                source="njav",
            )

        except Exception:
            log.debug("Njav search failed for %s", code_number, exc_info=True)
            return None
