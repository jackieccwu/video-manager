from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from sqlalchemy.orm import Session

from models import Video
from config import get_config
from database import get_session
from services.device_manager import device_for_path
from services.hash_utils import compute_file_hash
from services.ffmpeg_utils import get_video_metadata, generate_thumbnail
from scraper.code_parser import parse_code_from_filename

log = logging.getLogger("video-manager.scanner")


class ScanService:
    """Scans directories for video files, extracts metadata, and populates the DB."""

    def __init__(self, generate_thumbnails: bool = True,
                 workers: int = 4, batch_size: int = 20) -> None:
        self._cancel_flag = threading.Event()
        self._progress_callback: Callable[[int, int, str], None] | None = None
        self._generate_thumbnails = generate_thumbnails
        self._workers = workers
        self._batch_size = batch_size

    def set_progress_callback(self, callback: Callable[[int, int, str], None]) -> None:
        self._progress_callback = callback

    def cancel(self) -> None:
        self._cancel_flag.set()

    # ── Public API ──────────────────────────────────────

    def scan_all(self, session: Session | None = None) -> int:
        """Scan all configured directories. Returns count of new/changed files."""
        cfg = get_config()
        return self._scan_paths(
            [Path(d) for d in cfg.all_directories()],
            session=session,
        )

    def scan_single_directory(self, directory: str, session: Session | None = None) -> int:
        """Scan one directory. Returns count of new/changed files."""
        return self._scan_paths([Path(directory)], session=session)

    def scan_file(self, file_path: Path, session: Session) -> None:
        """Scan a single file (used by file watcher)."""
        self._process_file(file_path)

    # ── Internal ────────────────────────────────────────

    def _scan_paths(self, roots: list[Path], *, session=None) -> int:
        """Shared scan loop with thread pool for parallel analysis."""
        self._cancel_flag.clear()
        close_session = session is None
        if session is None:
            session = get_session()

        cfg = get_config()
        video_exts = frozenset(cfg.video_extensions)
        all_files = self._collect_all(roots, video_exts)
        total = len(all_files)
        completed = 0

        if self._progress_callback:
            self._progress_callback(0, total, "开始并行分析...")

        with ThreadPoolExecutor(max_workers=self._workers) as executor:
            futures = {}
            for file_path in all_files:
                if self._cancel_flag.is_set():
                    break
                future = executor.submit(self._process_file, file_path)
                futures[future] = file_path

            for future in as_completed(futures):
                if self._cancel_flag.is_set():
                    for f in futures:
                        f.cancel()
                    break
                try:
                    if future.result():
                        completed += 1
                except Exception:
                    log.warning("Worker failed", exc_info=True)

                if completed > 0 and completed % self._batch_size == 0:
                    session.commit()
                    if self._progress_callback:
                        self._progress_callback(completed, total,
                            f"已分析: {completed}/{total}")

        session.commit()
        if self._progress_callback:
            self._progress_callback(completed, total, f"完成: {completed}/{total}")

        if close_session:
            session.close()
        return completed

    def _collect_all(self, roots: list[Path], extensions: frozenset[str]) -> list[Path]:
        files: list[Path] = []
        for root in roots:
            if self._cancel_flag.is_set():
                break
            if not root.exists():
                continue
            files.extend(self._collect_video_files(root, extensions))
        return files

    def _collect_video_files(self, root: Path, extensions: frozenset[str]) -> list[Path]:
        """Collect video files by per-extension glob (skips non-video files)."""
        collected: list[Path] = []
        try:
            for ext in extensions:
                if self._cancel_flag.is_set():
                    break
                pattern = f"*{ext}"
                for entry in root.rglob(pattern):
                    if self._cancel_flag.is_set():
                        break
                    if entry.is_file():
                        collected.append(entry)
                        if self._progress_callback:
                            self._progress_callback(0, 0, f"发现: {entry.name}")
        except PermissionError:
            log.info("Permission denied scanning %s", root)
        return collected

    def _process_file(self, file_path: Path) -> bool:
        """Process one file with its own session. Called from worker threads."""
        session = get_session()
        try:
            try:
                file_stat = file_path.stat()
            except OSError:
                return False

            file_name = file_path.name
            file_size = file_stat.st_size
            file_path_str = str(file_path)

            existing = session.query(Video).filter(
                Video.file_path == file_path_str
            ).first()

            if existing is not None:
                if existing.file_size == file_size and existing.thumbnail_path:
                    return False
                video = existing
            else:
                video = self._find_renamed(session, file_path)
                if video is None:
                    video = Video(file_path=file_path_str)
                    session.add(video)

            old_name = video.file_name
            video.file_name = file_name
            video.file_size = file_size
            video.file_path = file_path_str

            serial = device_for_path(file_path_str)
            if serial:
                video.source_device_serial = serial

            if not video.code_number or old_name != file_name:
                code = parse_code_from_filename(file_name)
                if code:
                    video.code_number = code

            if not video.file_hash:
                try:
                    video.file_hash = compute_file_hash(file_path)
                except OSError:
                    log.warning("Hash failed for %s", file_path_str)

            try:
                meta = get_video_metadata(file_path)
                video.duration = meta.get("duration")
                video.width = meta.get("width")
                video.height = meta.get("height")
                video.codec = meta.get("codec")
                video.bitrate = meta.get("bitrate")
            except Exception:
                log.warning("ffprobe failed for %s", file_path_str)

            if self._generate_thumbnails:
                try:
                    cfg = get_config()
                    thumb_name = f"{video.file_hash or file_path.stem}.jpg"
                    thumb_path = str(Path(cfg.thumbnail_dir) / thumb_name)
                    result = generate_thumbnail(file_path, thumb_path)
                    if result:
                        video.thumbnail_path = result
                except Exception:
                    log.warning("Thumbnail failed for %s", file_path_str)

            return True
        finally:
            session.close()

    @staticmethod
    def _find_renamed(session: Session, file_path: Path) -> Video | None:
        """Check if this is a renamed/moved file by hash. Returns the old record if found."""
        try:
            fhash = compute_file_hash(file_path)
        except OSError:
            return None
        if not fhash:
            return None
        match = session.query(Video).filter(
            Video.file_hash == fhash,
            Video.file_path != str(file_path),
        ).first()
        if match is not None and not Path(match.file_path).exists():
            return match
        return None
