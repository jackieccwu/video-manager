"""Parse AV code numbers from filenames.

Handles common naming conventions:
  ABC-123, ABC123, abc-123, ABC_123
  [Studio] ABC-123 Title.mp4
  Actress - ABC-123 - Title.mp4
  ABC-123-uncensored.mp4
  123ABC-456 (prefix-number)
"""
from __future__ import annotations

import re
from pathlib import Path
from scraper.base import CODE_PATTERN


# Additional pattern for number-prefix formats like "123ABC-456"
NUM_PREFIX_PATTERN = re.compile(
    r'(?<![a-zA-Z0-9])'
    r'(\d{2,5})'                # Leading digits
    r'[\s\-_.]*'                # Optional separator
    r'([A-Za-z]{2,6})'          # Letters
    r'[\s\-_.]*'                # Optional separator
    r'(\d{2,5})?'               # Optional trailing digits
    r'(?![a-zA-Z0-9])',
    re.IGNORECASE
)


def parse_code_from_filename(filename: str) -> str | None:
    """Extract an AV code number from a filename.

    Returns None if no recognizable code pattern is found.
    """
    name = Path(filename).stem

    # Remove common website prefixes (e.g. "489155.com_", "btnets.net_")
    name = re.sub(r'^[\w.]+[._]', '', name)

    # Remove common bracketed prefixes
    name = re.sub(r'^\[.*?\]\s*', '', name)
    # Remove common ()
    name = re.sub(r'\(.*?\)', '', name)

    # Strip trailing suffixes attached to code numbers: ch/CH (channel),
    # C/c (censored), U/u (uncensored), UC/uc (uncensored combo).
    # Anchor to digits so mid-prefix letters (e.g. C in "ABC-123") are safe.
    name = re.sub(r'(\d+)[.\-_\s]?(?i:ch|c|u|uc)(?=[\s_\-.]|$)', r'\1', name)

    # Try standard pattern first
    matches = CODE_PATTERN.findall(name)
    if matches:
        prefix, number = matches[0]
        return f"{prefix.upper()}-{number}"

    # Try number-prefix pattern
    matches = NUM_PREFIX_PATTERN.findall(name)
    if matches:
        m = matches[0]
        if m[2]:
            return f"{m[1].upper()}-{m[0]}-{m[2]}"
        return f"{m[1].upper()}-{m[0]}"

    return None


def normalize_code(code: str) -> str:
    """Normalize a code to standard format: PREFIX-000"""
    code = code.upper().strip()
    # Remove all non-alphanumeric
    parts = re.findall(r'[A-Z0-9]+', code)
    if len(parts) >= 2:
        return f"{parts[0]}-{parts[1]}"
    return code
