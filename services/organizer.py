"""File Organizer: moves/copies video files into organized directory structure.

Default pattern: {target_root}/{actress_name}/{code} - {title}.{ext}
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from sqlalchemy.orm import Session
from models import Video, OperationLog


@dataclass
class MovePlan:
    video: Video
    source_path: str
    target_path: str
    conflict: bool = False  # target already exists


@dataclass
class OrganizeResult:
    success: list[MovePlan] = field(default_factory=list)
    conflicts: list[MovePlan] = field(default_factory=list)
    errors: list[tuple[MovePlan, str]] = field(default_factory=list)


class OrganizeService:
    def __init__(self, target_root: str,
                 pattern: str = "{actress}/{code} - {title}{ext}"):
        self.target_root = target_root
        self.pattern = pattern

    def preview(self, videos: list[Video]) -> list[MovePlan]:
        """Preview what would happen without executing."""
        plans = []
        for video in videos:
            target = self._build_target_path(video)
            plans.append(MovePlan(
                video=video,
                source_path=video.file_path,
                target_path=target,
                conflict=os.path.exists(target),
            ))
        return plans

    def execute(self, videos: list[Video], session: Session) -> OrganizeResult:
        """Move files and update database. Returns result."""
        result = OrganizeResult()
        for video in videos:
            target = self._build_target_path(video)
            plan = MovePlan(
                video=video,
                source_path=video.file_path,
                target_path=target,
                conflict=os.path.exists(target),
            )

            if plan.conflict:
                result.conflicts.append(plan)
                continue

            try:
                # Create target directory
                os.makedirs(os.path.dirname(target), exist_ok=True)

                # Move file
                shutil.move(plan.source_path, plan.target_path)

                # Update database
                old_path = video.file_path
                video.file_path = plan.target_path
                video.file_name = os.path.basename(plan.target_path)

                # Log operation
                log = OperationLog(
                    video_id=video.id,
                    operation="move",
                    old_path=old_path,
                    new_path=plan.target_path,
                )
                session.add(log)

                result.success.append(plan)
            except Exception as e:
                result.errors.append((plan, str(e)))

        session.commit()
        return result

    def undo_last(self, session: Session) -> int:
        """Undo the last batch of move operations. Returns count of undone moves."""
        logs = (
            session.query(OperationLog)
            .filter(OperationLog.operation == "move")
            .order_by(OperationLog.created_at.desc())
            .limit(1000)
            .all()
        )

        # Group by batch (operations within 5 seconds of each other)
        if not logs:
            return 0

        undone = 0
        latest_time = logs[0].created_at
        batch_cutoff = latest_time.timestamp() - 10  # 10 seconds window

        for log in logs:
            if log.created_at.timestamp() < batch_cutoff:
                break
            try:
                src = log.old_path
                dst = log.new_path
                if src and dst and os.path.exists(dst):
                    os.makedirs(os.path.dirname(src), exist_ok=True)
                    shutil.move(dst, src)
                    # Update video record back
                    video = session.query(Video).filter(Video.id == log.video_id).first()
                    if video:
                        video.file_path = src
                        video.file_name = os.path.basename(src)
                    session.delete(log)
                    undone += 1
            except Exception:
                continue

        session.commit()
        return undone

    def _build_target_path(self, video: Video) -> str:
        """Build target path from video metadata."""
        # Determine actress name
        actress_name = "未分类"
        if video.actresses:
            actress_name = video.actresses[0].name

        # Determine code and title
        code = video.code_number or video.file_name.rsplit(".", 1)[0]
        title = video.title or video.file_name.rsplit(".", 1)[0]
        ext = os.path.splitext(video.file_name)[1]

        # Sanitize path components
        def sanitize(s: str, max_len: int = 64) -> str:
            chars = '<>:"/\\|?*'
            for c in chars:
                s = s.replace(c, "_")
            s = s.strip(" .")
            if len(s) > max_len:
                s = s[:max_len]
            return s

        result = self.pattern.format(
            actress=sanitize(actress_name),
            code=sanitize(code, 32),
            title=sanitize(title, 100),
            ext=ext,
        )
        return os.path.join(self.target_root, result)
