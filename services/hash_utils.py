from __future__ import annotations

import hashlib
from pathlib import Path


CHUNK_SIZE = 1024 * 1024  # 1MB


def compute_file_hash(file_path: str | Path, head_mb: int = 1, tail_mb: int = 1) -> str:
    """Compute SHA256 hash from head + tail of file (fast dedup hash)."""
    file_path = Path(file_path)
    file_size = file_path.stat().st_size
    head_bytes = head_mb * CHUNK_SIZE
    tail_bytes = tail_mb * CHUNK_SIZE

    hasher = hashlib.sha256()

    with open(file_path, "rb") as f:
        # Head
        remaining = min(head_bytes, file_size)
        while remaining > 0:
            chunk = f.read(min(CHUNK_SIZE, remaining))
            if not chunk:
                break
            hasher.update(chunk)
            remaining -= len(chunk)

        # Tail
        if file_size > head_bytes + tail_bytes:
            f.seek(-tail_bytes, 2)
            remaining = tail_bytes
        elif file_size > head_bytes:
            remaining = file_size - head_bytes
        else:
            remaining = 0

        while remaining > 0:
            chunk = f.read(min(CHUNK_SIZE, remaining))
            if not chunk:
                break
            hasher.update(chunk)
            remaining -= len(chunk)

    return hasher.hexdigest()
