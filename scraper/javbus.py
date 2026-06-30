"""JavBus metadata scraper."""
from __future__ import annotations

import logging
import re
import httpx
from bs4 import BeautifulSoup
from scraper.base import BaseScraper, ScrapeResult

log = logging.getLogger("video-manager.scraper.javbus")


class JavBusScraper(BaseScraper):
    """Scrape metadata from JavBus by code number."""

    BASE = "https://www.javbus.com"

    @property
    def name(self) -> str:
        return "javbus"

    @property
    def priority(self) -> int:
        return 10

    def search(self, code_number: str) -> ScrapeResult | None:
        code = code_number.upper().strip()
        url = f"{self.BASE}/{code}"
        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept-Language": "zh-CN,zh;q=0.9",
            }
            cookies = {"existmag": "all"}
            client = httpx.Client(headers=headers, cookies=cookies,
                                  follow_redirects=True, timeout=15)
            resp = client.get(url)

            if resp.status_code != 200 or "driver-verify" in str(resp.url):
                # Try lowercase URL
                resp = client.get(f"{self.BASE}/{code.lower()}")
            if resp.status_code != 200 or "driver-verify" in str(resp.url):
                return None

            soup = BeautifulSoup(resp.text, "html.parser")

            title = self._extract_title(soup)
            actresses = self._extract_actresses(soup)
            tags = self._extract_tags(soup)
            release_year = self._extract_year(soup)

            if not title and not actresses:
                return None

            return ScrapeResult(
                code_number=code,
                title=title,
                release_year=release_year,
                actresses=actresses,
                tags=tags,
                studio="",
                series="",
                source="javbus",
            )
        except Exception:
            log.debug("JavBus search failed for %s", code_number, exc_info=True)
            return None

    def _extract_title(self, soup: BeautifulSoup) -> str:
        # Title is usually in an h3 tag
        h3 = soup.find("h3")
        if h3:
            return h3.get_text(strip=True)
        # Try meta title
        og = soup.find("meta", property="og:title")
        if og and og.get("content"):
            t = og["content"]
            # Remove site suffix
            if " - " in t:
                t = t.rsplit(" - ", 1)[0]
            return t.strip()
        return ""

    def _extract_actresses(self, soup: BeautifulSoup) -> list[str]:
        names = []
        # Actress avatars/links are typically in a div with id or class related to stars
        star_div = soup.find("div", class_="star-div") or soup.find("div", id="star-div")
        if star_div:
            for a in star_div.find_all("a"):
                name = a.get_text(strip=True)
                if name:
                    names.append(name)
        # Alternative: look for actress info in the info panel
        if not names:
            for span in soup.find_all("span", class_="genre"):
                # Sometimes actresses are listed near genre tags
                pass
        # Try finding actress links by common patterns
        if not names:
            for a in soup.find_all("a", href=True):
                href = a.get("href", "")
                if "/star/" in href:
                    name = a.get_text(strip=True)
                    if name:
                        names.append(name)
        return names

    def _extract_tags(self, soup: BeautifulSoup) -> list[str]:
        tags = []
        # Genre/category tags are usually span elements with class "genre"
        for span in soup.find_all("span", class_="genre"):
            a = span.find("a")
            if a:
                tag = a.get_text(strip=True)
                if tag:
                    tags.append(tag)
            else:
                tag = span.get_text(strip=True)
                if tag:
                    tags.append(tag)
        # Alternative: look for genre links
        if not tags:
            for a in soup.find_all("a", href=True):
                href = a.get("href", "")
                if "/genre/" in href:
                    tag = a.get_text(strip=True)
                    if tag:
                        tags.append(tag)
        return tags

    def _extract_year(self, soup: BeautifulSoup) -> int | None:
        # Look for release date in info section
        for p in soup.find_all("p"):
            text = p.get_text()
            if "發行日期" in text or "Release Date" in text:
                match = re.search(r"(\d{4})", text)
                if match:
                    return int(match.group(1))
        # Try finding any year in the page
        date_span = soup.find(string=re.compile(r"\d{4}-\d{2}-\d{2}"))
        if date_span:
            match = re.search(r"(\d{4})", date_span)
            if match:
                return int(match.group(1))
        return None
