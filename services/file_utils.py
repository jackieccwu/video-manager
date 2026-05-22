"""Shared UI/service utilities."""

from __future__ import annotations


def format_size(size: int) -> str:
    """Format a byte count as a human-readable string, e.g. '1.5 GB'."""
    if size == 0:
        return "0 B"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} PB"
