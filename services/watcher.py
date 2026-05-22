"""File system watcher using watchdog. Monitors enrolled directories for changes."""

from __future__ import annotations

import logging
import os
import time
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileSystemEvent
from config import get_config
from database import get_session
from models import Video

log = logging.getLogger("video-manager.watcher")


class VideoDirHandler(FileSystemEventHandler):
    def __init__(self):
        self._pending: dict[str, float] = {}  # path -> timestamp (debounce)

    def on_created(self, event):
        if not event.is_directory:
            self._debounce(event.src_path)

    def on_moved(self, event):
        if not event.is_directory:
            # Check if moved within monitored area (update) or moved out (remove)
            self._handle_moved(event)

    def on_deleted(self, event):
        if not event.is_directory:
            self._handle_deleted(event.src_path)

    def _debounce(self, path: str):
        self._pending[path] = time.time()

    def process_pending(self):
        """Process accumulated events (call from a timer)."""
        now = time.time()
        ready = []
        for path, ts in list(self._pending.items()):
            if now - ts > 2.0:  # Wait 2 seconds for file to be fully written
                ready.append(path)
                del self._pending[path]

        for path in ready:
            if os.path.exists(path):
                self._handle_new(path)

    def _handle_new(self, path: str):
        """A new file has settled — add to database."""
        cfg = get_config()
        ext = os.path.splitext(path)[1].lower()
        if ext not in cfg.video_extensions:
            return

        from services.scanner import ScanService
        from pathlib import Path

        session = get_session()
        try:
            ScanService(generate_thumbnails=True).scan_file(Path(path), session)
        except Exception:
            log.warning("Watcher failed to process %s", path, exc_info=True)
        finally:
            session.close()

    def _handle_moved(self, event: FileSystemEvent):
        """Handle file move/rename."""
        src = event.src_path
        dest = event.dest_path
        cfg = get_config()
        ext = os.path.splitext(dest)[1].lower()

        session = get_session()
        try:
            existing = session.query(Video).filter(Video.file_path == src).first()
            if existing:
                if ext in cfg.video_extensions:
                    # Rename/move within monitored area
                    existing.file_path = dest
                    existing.file_name = os.path.basename(dest)
                else:
                    # Moved to non-video extension — remove from DB
                    session.delete(existing)
                session.commit()
        except Exception:
            log.warning("Watcher failed to handle move %s → %s", src, dest, exc_info=True)
        finally:
            session.close()

    def _handle_deleted(self, path: str):
        """File deleted — remove from database."""
        session = get_session()
        try:
            video = session.query(Video).filter(Video.file_path == path).first()
            if video:
                session.delete(video)
                session.commit()
        except Exception:
            log.warning("Watcher failed to handle delete %s", path, exc_info=True)
        finally:
            session.close()


class WatcherService:
    def __init__(self):
        self._observer: Observer | None = None
        self._handler: VideoDirHandler | None = None

    def start(self):
        """Start watching all configured directories."""
        if self._observer is not None:
            return

        cfg = get_config()
        self._handler = VideoDirHandler()
        self._observer = Observer()

        for dir_path in cfg.all_directories():
            if os.path.exists(dir_path):
                self._observer.schedule(self._handler, dir_path, recursive=True)

        self._observer.start()

    def stop(self):
        """Stop watching."""
        if self._observer:
            self._observer.stop()
            self._observer.join(timeout=5)
            self._observer = None

    def poll(self):
        """Process pending events — call periodically from a QTimer in the UI thread."""
        if self._handler:
            self._handler.process_pending()

    def is_running(self) -> bool:
        return self._observer is not None and self._observer.is_alive()
