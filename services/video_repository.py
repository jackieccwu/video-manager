# services/video_repository.py
"""Video data access layer — all CRUD for the videos table."""
from __future__ import annotations

from database import get_session
from models import Video
from services.query_utils import apply_scope_filter, apply_sort


class VideoRepository:
    """Encapsulates all database queries for Video records.

    Usage:
        repo = VideoRepository()            # production — uses global session
        videos = repo.list_videos(keyword="abc", sort_by="文件大小")

        # Testing:
        repo = VideoRepository(session_factory=my_test_session)
    """

    def __init__(self, session_factory=None):
        self._get_session = session_factory or get_session

    # ── Query methods ──────────────────────────────

    def list_videos(self, keyword: str = "", scope: str = "全部",
                    selected: set | None = None, sort_by: str = "日期最新") -> list[Video]:
        """List videos with optional keyword search, scope filter, and sort."""
        session = self._get_session()
        try:
            query = session.query(Video)
            if keyword:
                like = f"%{keyword}%"
                query = query.filter(
                    (Video.file_name.like(like)) |
                    (Video.title.like(like)) |
                    (Video.code_number.like(like)) |
                    (Video.file_path.like(like))
                )
            if scope != "全部" and selected:
                query = apply_scope_filter(query, scope, selected)
            query = apply_sort(query, sort_by)
            return query.all()
        finally:
            session.close()

    def list_by_device(self, serial: str, scope: str = "全部",
                       selected: set | None = None, sort_by: str = "日期最新") -> list[Video]:
        """List videos for a specific device by volume serial."""
        session = self._get_session()
        try:
            query = session.query(Video).filter(
                Video.source_device_serial == serial
            )
            if scope != "全部" and selected:
                query = apply_scope_filter(query, scope, selected)
            query = apply_sort(query, sort_by)
            return query.all()
        finally:
            session.close()

    def list_by_directory(self, path: str, serial: str = "",
                          scope: str = "全部", selected: set | None = None,
                          sort_by: str = "日期最新") -> list[Video]:
        """List videos for a directory path, optionally scoped to a device."""
        session = self._get_session()
        try:
            query = session.query(Video)
            if serial:
                query = query.filter(Video.source_device_serial == serial)
            prefix = path if path.endswith("\\") else path + "\\"
            query = query.filter(Video.file_path.like(prefix + "%"))
            if scope != "全部" and selected:
                query = apply_scope_filter(query, scope, selected)
            query = apply_sort(query, sort_by)
            return query.all()
        finally:
            session.close()

    def get_by_ids(self, video_ids: list[int]) -> list[Video]:
        """Fetch videos by ID list. Skips relationship loading for move ops."""
        from sqlalchemy.orm import load_only, noload
        session = self._get_session()
        try:
            return (session.query(Video)
                    .options(load_only(Video.id, Video.file_path, Video.file_name),
                             noload(Video.actresses), noload(Video.tags))
                    .filter(Video.id.in_(video_ids))
                    .all())
        finally:
            session.close()

    def count_by_device(self, serial: str) -> int:
        """Count videos belonging to a device."""
        session = self._get_session()
        try:
            return session.query(Video).filter(
                Video.source_device_serial == serial
            ).count()
        finally:
            session.close()

    # ── Mutation methods ───────────────────────────

    def delete_records(self, video_ids: list[int]) -> int:
        """Delete video records by ID. Returns count of deleted rows."""
        session = self._get_session()
        try:
            deleted = session.query(Video).filter(
                Video.id.in_(video_ids)
            ).delete(synchronize_session=False)
            session.commit()
            return deleted
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def clear_metadata(self, video_ids: list[int]) -> int:
        """Clear title/year/actresses/tags for the given videos. Returns count."""
        session = self._get_session()
        try:
            videos = session.query(Video).filter(Video.id.in_(video_ids)).all()
            for v in videos:
                v.title = None
                v.release_year = None
                v.metadata_source = ""
                v.actresses.clear()
                v.tags.clear()
            session.commit()
            return len(videos)
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
