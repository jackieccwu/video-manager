"""Tests for VideoRepository — no Qt dependency, uses temp SQLite."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import create_engine, text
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
    """Insert test data: 6 videos across 2 devices with varied metadata."""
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
    v5 = Video(file_name="big-one.mp4", file_path="E:\\Movies\\big-one.mp4",
               file_size=10737418240, duration=5400.0, width=1920, height=1080,
               code_number="BIG-001", title="Big Movie", metadata_source="scraper",
               source_device_serial="SERIAL-B")
    v6 = Video(file_name="small-one.mp4", file_path="E:\\Movies\\small-one.mp4",
               file_size=524288000, duration=900.0, width=1280, height=720,
               code_number="SML-001", title="Small Film", metadata_source="",
               source_device_serial="SERIAL-B")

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
        session.execute(text("DELETE FROM video_actresses"))
        session.execute(text("DELETE FROM video_tags"))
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
        session.execute(text("DELETE FROM video_actresses"))
        session.execute(text("DELETE FROM video_tags"))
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
