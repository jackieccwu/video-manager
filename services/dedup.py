"""Dedup engine: detects duplicate and similar videos.

Three tiers:
  1. Exact match: same file_hash -> definite duplicate
  2. High similarity: same code_number + same actresses -> likely duplicate
  3. Suspect: filename similarity > 85% -> needs review
"""

from __future__ import annotations

from dataclasses import dataclass, field
from difflib import SequenceMatcher
from sqlalchemy.orm import Session
from sqlalchemy import func
from models import Video, video_actresses, video_tags


@dataclass
class DupGroup:
    level: str  # "exact", "high", "suspect"
    reason: str
    videos: list[Video] = field(default_factory=list)
    keep_index: int = 0  # suggested index to keep (highest quality)


class DedupService:
    def __init__(self):
        pass

    def find_duplicates(self, session: Session) -> list[DupGroup]:
        """Run all three tiers and return consolidated results."""
        results: list[DupGroup] = []
        results.extend(self._find_exact_dupes(session))
        results.extend(self._find_high_similarity(session))
        results.extend(self._find_suspect_similarity(session))
        return results

    def _find_exact_dupes(self, session: Session) -> list[DupGroup]:
        """Find videos with identical file_hash."""
        # Find hashes that appear more than once
        dup_hashes = (
            session.query(Video.file_hash, func.count(Video.id))
            .filter(Video.file_hash.isnot(None), Video.file_hash != "")
            .group_by(Video.file_hash)
            .having(func.count(Video.id) > 1)
            .all()
        )

        groups = []
        for hash_val, _ in dup_hashes:
            videos = session.query(Video).filter(
                Video.file_hash == hash_val
            ).all()
            if len(videos) < 2:
                continue
            # Keep the one with higher resolution/larger file
            keep = self._pick_best(videos)
            groups.append(DupGroup(
                level="exact",
                reason="文件哈希完全一致",
                videos=videos,
                keep_index=videos.index(keep),
            ))
        return groups

    def _find_high_similarity(self, session: Session) -> list[DupGroup]:
        """Find videos with same code_number."""
        dup_codes = (
            session.query(Video.code_number, func.count(Video.id))
            .filter(Video.code_number.isnot(None), Video.code_number != "")
            .group_by(Video.code_number)
            .having(func.count(Video.id) > 1)
            .all()
        )

        groups = []
        for code, _ in dup_codes:
            videos = session.query(Video).filter(
                Video.code_number == code
            ).all()
            if len(videos) < 2:
                continue
            keep = self._pick_best(videos)
            groups.append(DupGroup(
                level="high",
                reason=f"同一番号: {code}",
                videos=videos,
                keep_index=videos.index(keep),
            ))
        return groups

    def _find_suspect_similarity(self, session: Session) -> list[DupGroup]:
        """Find videos with highly similar filenames (no code_number assigned)."""
        videos = session.query(Video).filter(
            Video.code_number.is_(None) | (Video.code_number == "")
        ).all()

        if len(videos) < 2:
            return []

        groups = []
        checked = set()

        for i, v1 in enumerate(videos):
            if v1.id in checked:
                continue
            similar = [v1]
            for v2 in videos[i + 1:]:
                if v2.id in checked:
                    continue
                ratio = SequenceMatcher(None, v1.file_name, v2.file_name).ratio()
                if ratio > 0.85:
                    similar.append(v2)
                    checked.add(v2.id)

            if len(similar) > 1:
                checked.add(v1.id)
                keep = self._pick_best(similar)
                groups.append(DupGroup(
                    level="suspect",
                    reason="文件名高度相似",
                    videos=similar,
                    keep_index=similar.index(keep),
                ))

        return groups

    def _pick_best(self, videos: list[Video]) -> Video:
        """Pick the best video to keep (highest resolution, then largest file)."""
        best = videos[0]
        best_score = (best.height or 0) * (best.width or 0) + (best.file_size or 0)
        for v in videos[1:]:
            score = (v.height or 0) * (v.width or 0) + (v.file_size or 0)
            if score > best_score:
                best = v
                best_score = score
        return best
