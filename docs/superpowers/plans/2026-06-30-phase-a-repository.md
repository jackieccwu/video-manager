# Phase A: Extract Repository Layer — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extract all Video-table data access from `main_window.py` into a `VideoRepository` class and pure `query_utils` functions.

**Architecture:** Two new service files: `query_utils.py` (stateless pure functions) and `video_repository.py` (session-aware data access class with injectable session factory). `main_window.py` delegates queries to Repository instead of constructing SQLAlchemy queries directly.

**Tech Stack:** SQLAlchemy ORM, PySide6 (unchanged), pytest-compatible test patterns

## Global Constraints

- VideoRepository default constructor uses global `get_session()` — production code unchanged
- VideoRepository accepts optional `session_factory` parameter for test injection
- New code uses Python 3.10+ type hints (`X | None`, not `Optional[X]`)
- Tests must not import PySide6 (no Qt dependency)
- Tests use temp SQLite database, not production `videos.db`

---

## File Structure

```
services/query_utils.py          ← CREATE: apply_scope_filter, apply_sort
services/video_repository.py     ← CREATE: VideoRepository class
tests/test_video_repository.py   ← CREATE: 12 tests
ui/main_window.py                ← MODIFY: replace DB code with repo calls
```

### Task 1: Create `services/query_utils.py`

**Files:**
- Create: `services/query_utils.py`

**Interfaces:**
- Produces: `apply_scope_filter(query, scope: str, values: set) -> Query` — adds WHERE conditions for actress/tag/resolution/size scopes
- Produces: `apply_sort(query, sort_by: str) -> Query` — adds ORDER BY for the 5 sort options

- [ ] **Step 1: Write the file**

```python
# services/query_utils.py
"""Pure functions for building video query filters and sorts."""
from __future__ import annotations

from models import Video


GB = 1073741824


def apply_scope_filter(query, scope: str, values: set):
    """Add WHERE clauses for the given scope and selected values."""
    if not values:
        return query

    if scope == "女优":
        from models import Actress
        return query.filter(Video.actresses.any(Actress.name.in_(values)))

    if scope == "标签":
        from models import Tag as TagModel
        return query.filter(Video.tags.any(TagModel.tag_name.in_(values)))

    if scope == "解析度":
        conditions = []
        for v in values:
            if v == "4K":
                conditions.append(Video.height >= 2160)
            elif v == "1080p":
                conditions.append((Video.height >= 1080) & (Video.height < 2160))
            elif v == "720p":
                conditions.append((Video.height >= 720) & (Video.height < 1080))
            elif v == "SD":
                conditions.append(Video.height < 720)
        if conditions:
            from sqlalchemy import or_
            return query.filter(or_(*conditions))
        return query

    if scope == "档案大小":
        conditions = []
        for v in values:
            if v == "< 1 GB":
                conditions.append(Video.file_size < GB)
            elif v == "1-5 GB":
                conditions.append((Video.file_size >= GB) & (Video.file_size < 5 * GB))
            elif v == "5-10 GB":
                conditions.append((Video.file_size >= 5 * GB) & (Video.file_size < 10 * GB))
            elif v == "> 10 GB":
                conditions.append(Video.file_size > 10 * GB)
        if conditions:
            from sqlalchemy import or_
            return query.filter(or_(*conditions))
        return query

    return query


def apply_sort(query, sort_by: str):
    """Add ORDER BY clause for the given sort option."""
    if sort_by == "文件大小":
        return query.order_by(Video.file_size.desc())
    if sort_by == "时长":
        return query.order_by(Video.duration.desc())
    if sort_by == "日期最旧":
        return query.order_by(Video.created_at.asc())
    if sort_by == "名称 A-Z":
        return query.order_by(Video.file_name.asc())
    # "日期最新" or default
    return query.order_by(Video.created_at.desc())
```

- [ ] **Step 2: Verify syntax**

```bash
python -c "import py_compile; py_compile.compile('services/query_utils.py', doraise=True); print('OK')"
```

- [ ] **Step 3: Commit**

```bash
git add services/query_utils.py
git commit -m "feat: extract apply_scope_filter and apply_sort to query_utils"
```

---

### Task 2: Create `services/video_repository.py`

**Files:**
- Create: `services/video_repository.py`

**Interfaces:**
- Consumes: `apply_scope_filter`, `apply_sort` from `services.query_utils`
- Produces: `VideoRepository(session_factory=None)` class

- [ ] **Step 1: Write the file**

```python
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
```

- [ ] **Step 2: Verify syntax**

```bash
python -c "import py_compile; py_compile.compile('services/video_repository.py', doraise=True); print('OK')"
```

- [ ] **Step 3: Commit**

```bash
git add services/video_repository.py
git commit -m "feat: add VideoRepository class"
```

---

### Task 3: Create `tests/test_video_repository.py`

**Files:**
- Create: `tests/test_video_repository.py`

**Interfaces:**
- Consumes: `VideoRepository` from `services.video_repository`

- [ ] **Step 1: Write the test file**

```python
"""Tests for VideoRepository — no Qt dependency, uses temp SQLite."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import Base
from models import Video, Actress, Tag as TagModel
from services.video_repository import VideoRepository

PASS = 0
FAIL = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name}  -- {detail}")


def setup_module():
    """Create temp DB with test schema."""
    global _Session, _engine
    _engine = create_engine("sqlite://", echo=False)
    Base.metadata.create_all(_engine)
    _Session = sessionmaker(bind=_engine)


def _seed(session):
    """Insert test data: 8 videos across 2 devices with varied metadata."""
    # Device A videos
    v1 = Video(file_name="abc-001.mp4", file_path="D:\\AV\\abc-001.mp4",
               file_size=1073741824, duration=3600.0, width=1920, height=1080,
               code_number="ABC-001", title="Test Title 1", metadata_source="scraper",
               source_device_serial="SERIAL-A")
    v2 = Video(file_name="abc-002.mp4", file_path="D:\\AV\\abc-002.mp4",
               file_size=5368709120, duration=7200.0, width=3840, height=2160,
               code_number="ABC-002", title="", metadata_source="",
               source_device_serial="SERIAL-A")
    v3 = Video(file_name="xyz-001.mp4", file_path="D:\\AV\\xyz-001.mp4",
               file_size=107374182, duration=None, width=640, height=480,
               code_number="XYZ-001", title="Another One", metadata_source="manual",
               source_device_serial="SERIAL-A")
    v4 = Video(file_name="no-code.mp4", file_path="D:\\AV\\no-code.mp4",
               file_size=0, duration=0.0, width=None, height=None,
               code_number=None, title=None, metadata_source="",
               source_device_serial="SERIAL-A")

    # Device B videos
    v5 = Video(file_name="big-one.mp4", file_path="E:\\Movies\\big-one.mp4",
               file_size=10737418240, duration=5400.0, width=1920, height=1080,
               code_number="BIG-001", title="Big Movie", metadata_source="scraper",
               source_device_serial="SERIAL-B")
    v6 = Video(file_name="small-one.mp4", file_path="E:\\Movies\\small-one.mp4",
               file_size=524288000, duration=900.0, width=1280, height=720,
               code_number="SML-001", title="Small Film", metadata_source="",
               source_device_serial="SERIAL-B")

    # Actress and tag for scope filter tests
    a1 = Actress(name="Actress Alpha")
    a2 = Actress(name="Actress Beta")
    t1 = TagModel(tag_name="Tag One", category="genre")
    t2 = TagModel(tag_name="Tag Two", category="studio")
    session.add_all([a1, a2, t1, t2])
    session.flush()

    v1.actresses.append(a1)
    v1.tags.append(t1)
    v5.actresses.append(a2)
    v6.tags.append(t2)

    session.add_all([v1, v2, v3, v4, v5, v6])
    session.commit()


# ── T1: list_videos — no filters ─────────────────

def test_t1_list_all():
    print("\n[T1] list_videos — all videos")
    session = _Session()
    try:
        session.query(Video).delete()
        session.query(Actress).delete()
        session.query(TagModel).delete()
        session.commit()
        _seed(session)
    finally:
        session.close()

    repo = VideoRepository(session_factory=_Session)
    videos = repo.list_videos()
    check("returns all videos", len(videos) == 6, f"got {len(videos)}")
    check("result is list of Video", all(isinstance(v, Video) for v in videos))


# ── T2: list_videos — keyword search ──────────────

def test_t2_keyword_search():
    print("\n[T2] list_videos — keyword search")
    repo = VideoRepository(session_factory=_Session)
    r = repo.list_videos(keyword="abc")
    check("finds by filename", len(r) == 2, f"got {len(r)}")
    names = {v.file_name for v in r}
    check("abc-001 in results", "abc-001.mp4" in names)
    check("abc-002 in results", "abc-002.mp4" in names)

    r = repo.list_videos(keyword="Big Movie")
    check("finds by title", len(r) == 1, f"got {len(r)}")
    check("title match", r[0].file_name == "big-one.mp4")

    r = repo.list_videos(keyword="NOMATCH")
    check("no match returns empty", len(r) == 0)


# ── T3: list_videos — sort ────────────────────────

def test_t3_sort():
    print("\n[T3] list_videos — sort")
    repo = VideoRepository(session_factory=_Session)

    r = repo.list_videos(sort_by="文件大小")
    sizes = [v.file_size or 0 for v in r]
    check("file size descending", sizes == sorted(sizes, reverse=True),
          f"got {sizes}")

    r = repo.list_videos(sort_by="时长")
    durs = [v.duration or 0 for v in r]
    check("duration descending", durs == sorted(durs, reverse=True),
          f"got {durs}")

    r = repo.list_videos(sort_by="名称 A-Z")
    names = [(v.file_name or "").lower() for v in r]
    check("name ascending", names == sorted(names),
          f"got {names}")

    r = repo.list_videos(sort_by="日期最新")
    dates = [v.created_at for v in r]
    check("date descending", dates == sorted(dates, reverse=True))

    r = repo.list_videos(sort_by="日期最旧")
    dates = [v.created_at for v in r]
    check("date ascending", dates == sorted(dates))


# ── T4: list_videos — scope filter ────────────────

def test_t4_scope_filter():
    print("\n[T4] list_videos — scope filter")
    repo = VideoRepository(session_factory=_Session)

    r = repo.list_videos(scope="档案大小", selected={"1-5 GB"})
    sizes = [v.file_size for v in r]
    GB = 1073741824
    check("all in 1-5 GB range", all(s >= GB and s < 5 * GB for s in sizes),
          f"sizes={sizes}")
    check("returns 1 video", len(r) == 1, f"got {len(r)}")

    r = repo.list_videos(scope="解析度", selected={"1080p"})
    check("1080p filter", len(r) == 2, f"got {len(r)}")

    r = repo.list_videos(scope="女优", selected={"Actress Alpha"})
    check("actress filter", len(r) == 1, f"got {len(r)}")
    check("correct video", r[0].file_name == "abc-001.mp4")

    r = repo.list_videos(scope="标签", selected={"Tag Two"})
    check("tag filter", len(r) == 1, f"got {len(r)}")
    check("correct video", r[0].file_name == "small-one.mp4")


# ── T5: list_by_device ────────────────────────────

def test_t5_list_by_device():
    print("\n[T5] list_by_device")
    repo = VideoRepository(session_factory=_Session)

    r = repo.list_by_device("SERIAL-A")
    check("device A has 4 videos", len(r) == 4, f"got {len(r)}")
    for v in r:
        check(f"  {v.file_name} has correct serial",
              v.source_device_serial == "SERIAL-A")

    r = repo.list_by_device("NONEXISTENT")
    check("nonexistent returns empty", len(r) == 0)

    r = repo.list_by_device("SERIAL-A", scope="解析度", selected={"4K"})
    check("device A + 4K filter", len(r) == 1, f"got {len(r)}")
    check("is abc-002", r[0].file_name == "abc-002.mp4")


# ── T6: list_by_directory ─────────────────────────

def test_t6_list_by_directory():
    print("\n[T6] list_by_directory")
    repo = VideoRepository(session_factory=_Session)

    r = repo.list_by_directory("D:\\AV", serial="SERIAL-A")
    check("D:\\AV on SERIAL-A", len(r) == 4, f"got {len(r)}")

    r = repo.list_by_directory("D:\\AV\\xyz")
    check("no prefix match", len(r) == 0)

    r = repo.list_by_directory("E:\\Movies")
    check("E:\\Movies", len(r) == 2, f"got {len(r)}")


# ── T7: get_by_ids ────────────────────────────────

def test_t7_get_by_ids():
    print("\n[T7] get_by_ids")
    repo = VideoRepository(session_factory=_Session)
    all_v = repo.list_videos()
    ids = [v.id for v in all_v[:3]]

    r = repo.get_by_ids(ids)
    check("returns 3 videos", len(r) == 3)
    check("correct ids", {v.id for v in r} == set(ids))

    r = repo.get_by_ids([99999])
    check("bad id returns empty", len(r) == 0)


# ── T8: count_by_device ───────────────────────────

def test_t8_count_by_device():
    print("\n[T8] count_by_device")
    repo = VideoRepository(session_factory=_Session)
    check("SERIAL-A count", repo.count_by_device("SERIAL-A") == 4)
    check("SERIAL-B count", repo.count_by_device("SERIAL-B") == 2)
    check("nonexistent count", repo.count_by_device("X") == 0)


# ── T9: delete_records ────────────────────────────

def test_t9_delete_records():
    print("\n[T9] delete_records")
    session = _Session()
    try:
        session.query(Video).delete()
        session.query(Actress).delete()
        session.query(TagModel).delete()
        session.commit()
        _seed(session)
    finally:
        session.close()

    repo = VideoRepository(session_factory=_Session)
    all_v = repo.list_videos()
    target_ids = [v.id for v in all_v[:2]]
    deleted = repo.delete_records(target_ids)
    check("deleted 2", deleted == 2)
    remaining = repo.list_videos()
    check("4 remaining", len(remaining) == 4)


# ── T10: clear_metadata ───────────────────────────

def test_t10_clear_metadata():
    print("\n[T10] clear_metadata")
    repo = VideoRepository(session_factory=_Session)
    all_v = repo.list_videos()
    target = [v.id for v in all_v if v.title]
    count = repo.clear_metadata(target)
    check("cleared some", count >= 1)
    cleared = [v for v in repo.list_videos() if v.id in target]
    for v in cleared:
        check(f"  {v.file_name}: title is None", v.title is None)
        check(f"  {v.file_name}: source empty", v.metadata_source == "")


# ── T11: scope + sort combined ────────────────────

def test_t11_scope_and_sort_combined():
    print("\n[T11] scope filter + sort combined")
    repo = VideoRepository(session_factory=_Session)
    r = repo.list_videos(scope="档案大小", selected={"< 1 GB", "1-5 GB", "> 10 GB"},
                         sort_by="文件大小")
    sizes = [v.file_size for v in r]
    check("sorted descending", sizes == sorted(sizes, reverse=True),
          f"got {sizes}")
    check("returns correct count", len(r) >= 2)


# ── T12: empty/edge cases ─────────────────────────

def test_t12_edge_cases():
    print("\n[T12] edge cases")
    repo = VideoRepository(session_factory=_Session)

    r = repo.list_videos(keyword="", scope="全部", selected=set(), sort_by="日期最新")
    check("empty selected returns all", len(r) == repo.list_videos().__len__())

    r = repo.list_videos(scope="女优", selected={"No Such Actress"})
    check("no-match filter returns empty", len(r) == 0)

    r = repo.list_by_directory("D:\\AV", serial="WRONG-SERIAL")
    check("wrong serial + valid dir = empty", len(r) == 0)


# ── Run ───────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 60)
    print("Video Repository Test Suite (no Qt)")
    print("=" * 60)

    setup_module()
    test_t1_list_all()
    test_t2_keyword_search()
    test_t3_sort()
    test_t4_scope_filter()
    test_t5_list_by_device()
    test_t6_list_by_directory()
    test_t7_get_by_ids()
    test_t8_count_by_device()
    test_t9_delete_records()
    test_t10_clear_metadata()
    test_t11_scope_and_sort_combined()
    test_t12_edge_cases()

    print("\n" + "=" * 60)
    print(f"Results: {PASS} passed, {FAIL} failed")
    print("=" * 60)

    if FAIL > 0:
        sys.exit(1)
    print("All tests passed!")
```

- [ ] **Step 2: Run tests to verify they pass**

```bash
python tests/test_video_repository.py
```
Expected: 36+ PASS, 0 FAIL

- [ ] **Step 3: Run existing test suites to verify no regression**

```bash
python tests/test_list_features.py
python tests/test_metadata.py
python tests/test_full_flow.py
```

- [ ] **Step 4: Commit**

```bash
git add tests/test_video_repository.py
git commit -m "test: add VideoRepository unit tests (no Qt)"
```

---

### Task 4: Modify `ui/main_window.py`

**Files:**
- Modify: `ui/main_window.py`

**Changes:** Replace inline DB queries with `VideoRepository` calls; remove `_apply_scope_filter` and `_apply_sort` methods.

- [ ] **Step 1: Add import**

At line ~13 (after `from services.device_manager import ...`), add:
```python
from services.video_repository import VideoRepository
```

- [ ] **Step 2: Replace `_load_videos` body (lines 294-323)**

Old:
```python
    def _load_videos(self, keyword: str = "", sort_by: str = ""):
        session = get_session()
        try:
            query = session.query(Video)

            # Keyword search (always across all fields)
            if keyword:
                like = f"%{keyword}%"
                query = query.filter(
                    (Video.file_name.like(like)) |
                    (Video.title.like(like)) |
                    (Video.code_number.like(like)) |
                    (Video.file_path.like(like))
                )

            # Scope-based tag filters
            scope = self.search_bar.scope_combo.currentText()
            selected = self.filter_tags._selected
            if scope != "全部" and selected:
                query = self._apply_scope_filter(query, scope, selected, session)

            query = self._apply_sort(query, sort_by)

            videos = query.all()
            self.video_table.set_videos(videos, sort_by)
            self.video_grid.set_videos(videos)

            self.status_bar.showMessage(f"共 {len(videos)} 个视频")
        finally:
            session.close()
```

New:
```python
    def _load_videos(self, keyword: str = "", sort_by: str = ""):
        repo = VideoRepository()
        scope = self.search_bar.scope_combo.currentText()
        selected = self.filter_tags._selected if scope != "全部" and self.filter_tags._selected else None
        videos = repo.list_videos(keyword=keyword, scope=scope,
                                  selected=selected, sort_by=sort_by)
        self.video_table.set_videos(videos, sort_by)
        self.video_grid.set_videos(videos)
        self.status_bar.showMessage(f"共 {len(videos)} 个视频")
```

- [ ] **Step 3: Replace `_on_device_selected` body (lines 573-595)**

Old:
```python
    def _on_device_selected(self, serial: str):
        """Filter videos by device serial (not path prefix)."""
        session = get_session()
        try:
            query = session.query(Video).filter(
                Video.source_device_serial == serial
            )
            # Apply scope filter
            scope = self.search_bar.scope_combo.currentText()
            selected = self.filter_tags._selected
            if scope != "全部" and selected:
                query = self._apply_scope_filter(
                    query, scope, selected, session)

            sort_by = self.search_bar.sort_combo.currentText()
            query = self._apply_sort(query, sort_by)

            videos = query.all()
            self.video_table.set_videos(videos, sort_by)
            self.video_grid.set_videos(videos)
            self.status_bar.showMessage(f"共 {len(videos)} 个视频")
        finally:
            session.close()
```

New:
```python
    def _on_device_selected(self, serial: str):
        """Filter videos by device serial (not path prefix)."""
        repo = VideoRepository()
        scope = self.search_bar.scope_combo.currentText()
        selected = self.filter_tags._selected if scope != "全部" and self.filter_tags._selected else None
        sort_by = self.search_bar.sort_combo.currentText()
        videos = repo.list_by_device(serial, scope=scope,
                                     selected=selected, sort_by=sort_by)
        self.video_table.set_videos(videos, sort_by)
        self.video_grid.set_videos(videos)
        self.status_bar.showMessage(f"共 {len(videos)} 个视频")
```

- [ ] **Step 4: Replace `_on_directory_selected` body (lines 597-621)**

Old:
```python
    def _on_directory_selected(self, path: str, serial: str = ""):
        """Filter videos by directory path AND device serial."""
        session = get_session()
        try:
            query = session.query(Video)
            if serial:
                query = query.filter(Video.source_device_serial == serial)
            prefix = path if path.endswith("\\") else path + "\\"
            query = query.filter(Video.file_path.like(prefix + "%"))
            # Apply scope filter
            scope = self.search_bar.scope_combo.currentText()
            selected = self.filter_tags._selected
            if scope != "全部" and selected:
                query = self._apply_scope_filter(
                    query, scope, selected, session)

            sort_by = self.search_bar.sort_combo.currentText()
            query = self._apply_sort(query, sort_by)

            videos = query.all()
            self.video_table.set_videos(videos, sort_by)
            self.video_grid.set_videos(videos)
            self.status_bar.showMessage(f"共 {len(videos)} 个视频")
        finally:
            session.close()
```

New:
```python
    def _on_directory_selected(self, path: str, serial: str = ""):
        """Filter videos by directory path AND device serial."""
        repo = VideoRepository()
        scope = self.search_bar.scope_combo.currentText()
        selected = self.filter_tags._selected if scope != "全部" and self.filter_tags._selected else None
        sort_by = self.search_bar.sort_combo.currentText()
        videos = repo.list_by_directory(path, serial=serial, scope=scope,
                                        selected=selected, sort_by=sort_by)
        self.video_table.set_videos(videos, sort_by)
        self.video_grid.set_videos(videos)
        self.status_bar.showMessage(f"共 {len(videos)} 个视频")
```


- [ ] **Step 5: Replace `_on_delete_records` DB block (lines 740-752)**

Old:
```python
        session = get_session()
        try:
            deleted = session.query(Video).filter(
                Video.id.in_(video_ids)
            ).delete(synchronize_session=False)
            session.commit()
            self._load_videos()
            self.device_panel.refresh()
            self.status_bar.showMessage(f"已删除 {deleted} 条记录")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"删除失败:\n{e}")
        finally:
            session.close()
```

New:
```python
        repo = VideoRepository()
        try:
            deleted = repo.delete_records(video_ids)
            self._load_videos()
            self.device_panel.refresh()
            self.status_bar.showMessage(f"已删除 {deleted} 条记录")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"删除失败:\n{e}")
```

- [ ] **Step 6: Replace `_on_clear_metadata` DB block (lines 798-810)**

Old:
```python
        session = get_session()
        try:
            videos = session.query(Video).filter(Video.id.in_(video_ids)).all()
            for v in videos:
                v.title = None
                v.release_year = None
                v.metadata_source = ""
                v.actresses.clear()
                v.tags.clear()
            session.commit()
            self._load_videos()
            self.device_panel.refresh()
            self.status_bar.showMessage(f"已清除 {len(videos)} 个视频的元数据")
```

New:
```python
        repo = VideoRepository()
        count = repo.clear_metadata(video_ids)
        self._load_videos()
        self.device_panel.refresh()
        self.status_bar.showMessage(f"已清除 {count} 个视频的元数据")
```

- [ ] **Step 7: Remove `_apply_scope_filter` and `_apply_sort` methods**

Delete lines 510-564 (both methods). Also remove the now-unused `from models import Actress, Tag as TagModel` import if only used there.

The `_apply_scope_filter` static method at line 510 is defined with `@staticmethod` but takes `session` parameter — in the original code, the session parameter is unused (never referenced in the method body). The new `query_utils.apply_scope_filter` also doesn't use session. The callers pass `session` but it's unused.

Remove:
- `_apply_scope_filter` static method (~55 lines)
- `_apply_sort` static method (~14 lines)

Also check if the `from database import get_session` import is now unused in main_window.py. `_on_delete_files` still uses `get_session()`, and `_on_remove_device` uses `get_session()` too. So keep the import.

- [ ] **Step 8: Syntax check**

```bash
python -c "import py_compile; py_compile.compile('ui/main_window.py', doraise=True); print('OK')"
```

- [ ] **Step 9: Run all tests**

```bash
python tests/test_list_features.py
python tests/test_metadata.py
python tests/test_full_flow.py
python tests/test_video_repository.py
```

- [ ] **Step 10: Commit**

```bash
git add ui/main_window.py
git commit -m "refactor: delegate video queries to VideoRepository"
```
