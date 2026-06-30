"""Abstract base class for metadata scrapers.

Users can create their own scrapers by subclassing BaseScraper and registering them.
"""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ScrapeResult:
    """Result from a metadata scraper."""
    code_number: str = ""
    title: str = ""
    release_year: int | None = None
    actresses: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    studio: str = ""
    series: str = ""
    source: str = ""  # which scraper produced this


class BaseScraper(ABC):
    """Abstract base for metadata scrapers.

    Subclass and implement search(code_number) -> ScrapeResult | None.
    Register with ScraperManager.register(scraper_instance).
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Unique name for this scraper."""
        ...

    @property
    def priority(self) -> int:
        """Higher values are tried first. Default 0."""
        return 0

    @abstractmethod
    def search(self, code_number: str) -> ScrapeResult | None:
        """Search for metadata by code number. Returns None if not found."""
        ...


# Common AV code pattern: letter prefix + digits (with optional dash)
# Examples: ABC-123, AB123, ABCD-1234, ABC00123, 123ABC-456
CODE_PATTERN = re.compile(
    r'(?<![a-zA-Z0-9])'
    r'([A-Za-z]{2,6})'          # Prefix: 2-6 uppercase letters
    r'[\s\-_.]*'                # Optional separator
    r'(\d{2,5})'                # Number: 2-5 digits
    r'(?![a-zA-Z0-9])',
    re.IGNORECASE
)
