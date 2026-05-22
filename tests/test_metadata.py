"""Tests for metadata editing, status computation, and source tracking."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database import init_db, get_session
from models import Video, Actress, Tag as TagModel
from sqlalchemy import func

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


# ────────────────────────────────────────────────────────
# T1: Status computation
# ────────────────────────────────────────────────────────
def test_t1_status_computation():
    print("\n[T1] Status computation")
    from ui.widgets.video_table import _compute_status

    # RED: no code
    v = Video(file_name="test.mp4")
    icon, tip = _compute_status(v)
    check("no code -> RED", icon == "\U0001f534", f"got {icon!r}")
    check("tip = no_code", tip == "无番号")

    # YELLOW: code, no title
    v.code_number = "ABC-123"
    icon, tip = _compute_status(v)
    check("code only -> YELLOW", icon == "\U0001f7e1", f"got {icon!r}")
    check("tip = missing_meta", tip == "缺元数据")

    # GREEN: scraper source
    v.title = "Test Title"
    v.metadata_source = "scraper"
    icon, tip = _compute_status(v)
    check("scraper -> GREEN", icon == "\U0001f7e2", f"got {icon!r}")
    check("tip = auto_complete", tip == "自动完整")

    # BLUE: manual source
    v.metadata_source = "manual"
    icon, tip = _compute_status(v)
    check("manual -> BLUE", icon == "\U0001f535", f"got {icon!r}")
    check("tip = manual_fill", tip == "手动补充")

    # Title with only whitespace -> YELLOW
    v.title = "   "
    icon, tip = _compute_status(v)
    check("whitespace title -> YELLOW", icon == "\U0001f7e1", f"got {icon!r}")

    # Empty title with source -> still YELLOW
    v.title = ""
    v.metadata_source = "scraper"
    icon, tip = _compute_status(v)
    check("empty title -> YELLOW", icon == "\U0001f7e1", f"got {icon!r}")


# ────────────────────────────────────────────────────────
# T2: Metadata clear → re-scrape cycle
# ────────────────────────────────────────────────────────
def test_t2_clear_and_rescrape():
    print("\n[T2] Clear metadata and re-scrape cycle")
    init_db()
    session = get_session()
    try:
        # Create a test video with scraper metadata
        v = Video(file_name="test.mkv", file_path="Z:\\test.mkv",
                  code_number="TEST-001", title="Original",
                  metadata_source="scraper")
        session.add(v)
        session.flush()

        check("metadata_source = scraper", v.metadata_source == "scraper")

        # Simulate clear_metadata
        v.title = None
        v.release_year = None
        v.metadata_source = ""
        v.actresses.clear()
        v.tags.clear()
        session.commit()

        # Re-fetch (simulate scraper setting source)
        v = session.merge(v)
        check("after clear: source empty", v.metadata_source == "")

        v.title = "New Title"
        v.metadata_source = "scraper"
        session.commit()

        check("after re-scrape: source = scraper",
              v.metadata_source == "scraper")

        # Cleanup
        session.delete(v)
        session.commit()
    finally:
        session.close()


# ────────────────────────────────────────────────────────
# T3: Manual edit preserves source
# ────────────────────────────────────────────────────────
def test_t3_manual_edit_preserves_source():
    print("\n[T3] Manual edit sets source=manual, scraper won't overwrite")
    init_db()
    session = get_session()
    try:
        v = Video(file_name="edit.mkv", file_path="Z:\\edit.mkv",
                  code_number="EDIT-001", title="Manual Title",
                  metadata_source="manual", file_size=1)
        session.add(v)
        session.commit()

        # Simulate scraper: it checks "not title" before setting
        v2 = session.query(Video).filter(Video.id == v.id).first()
        if not v2.title:
            v2.title = "Scraper Title"
            v2.metadata_source = "scraper"

        # Title was already "Manual Title" → scraper should NOT overwrite
        check("manual title preserved", v2.title == "Manual Title")
        check("source still manual", v2.metadata_source == "manual")

        # Cleanup
        session.delete(v)
        session.commit()
    finally:
        session.close()


# ────────────────────────────────────────────────────────
# T4: Actress/tag inline edit simulation
# ────────────────────────────────────────────────────────
def test_t4_actress_tag_edit():
    print("\n[T4] Actress/tag inline edit simulation")
    init_db()
    session = get_session()
    try:
        v = Video(file_name="tags.mkv", file_path="Z:\\tags.mkv",
                  code_number="TAG-001", file_size=1)
        session.add(v)
        session.flush()

        # Simulate editing actresses cell
        names = ["Actress A", "Actress B"]
        v.actresses.clear()
        for name in names:
            a = session.query(Actress).filter(Actress.name == name).first()
            if not a:
                a = Actress(name=name)
                session.add(a)
                session.flush()
            v.actresses.append(a)
        v.metadata_source = "manual"
        session.commit()

        check("actress count = 2", len(v.actresses) == 2,
              f"got {len(v.actresses)}")
        check("source = manual", v.metadata_source == "manual")

        # Simulate editing tags cell
        tag_names = ["Tag X", "Tag Y"]
        v.tags.clear()
        for name in tag_names:
            t = session.query(TagModel).filter(
                TagModel.tag_name == name).first()
            if not t:
                t = TagModel(tag_name=name)
                session.add(t)
                session.flush()
            v.tags.append(t)
        session.commit()

        check("tag count = 2", len(v.tags) == 2,
              f"got {len(v.tags)}")

        # Cleanup
        v.actresses.clear()
        v.tags.clear()
        session.delete(v)
        session.commit()
    finally:
        session.close()


# ────────────────────────────────────────────────────────
# T5: Scraper sets source on fetch
# ────────────────────────────────────────────────────────
def test_t5_scraper_sets_source():
    print("\n[T5] Scraper sets metadata_source='scraper'")
    init_db()
    session = get_session()
    try:
        v = Video(file_name="scrape.mkv", file_path="Z:\\scrape.mkv",
                  code_number="SCRAPE-1", file_size=1)
        session.add(v)
        session.commit()

        check("default source empty", v.metadata_source == "")

        # Simulate what FetchMetadataWorker does
        v.title = "Fetched Title"
        v.metadata_source = "scraper"
        session.commit()

        v2 = session.query(Video).filter(Video.id == v.id).first()
        check("source = scraper after fetch", v2.metadata_source == "scraper")

        # Cleanup
        session.delete(v)
        session.commit()
    finally:
        session.close()


# ────────────────────────────────────────────────────────
# T6: metadata_source values on existing data
# ────────────────────────────────────────────────────────
def test_t6_existing_data_source():
    print("\n[T6] metadata_source on existing DB data")
    init_db()
    session = get_session()
    try:
        videos = session.query(Video).limit(20).all()
        if not videos:
            print("  (no videos in DB — skip)")
            return

        for v in videos:
            ok = v.metadata_source in ("", "scraper", "manual")
            if not ok:
                check(f"  {v.file_name}: source={v.metadata_source!r}",
                      False, "invalid value")
                break
        else:
            check("all sources valid", True)

        red = sum(1 for v in videos if not v.code_number)
        yellow = sum(1 for v in videos
                    if v.code_number and not (v.title and v.title.strip()))
        scraper_green = sum(1 for v in videos
                          if v.code_number and v.title and v.title.strip()
                          and v.metadata_source == "scraper")
        manual_blue = sum(1 for v in videos
                        if v.code_number and v.title and v.title.strip()
                        and v.metadata_source == "manual")

        print(f"  RED={red} YELLOW={yellow} GREEN={scraper_green} BLUE={manual_blue}")
        check("sum = total", red + yellow + scraper_green + manual_blue == len(videos),
              f"sum={red+yellow+scraper_green+manual_blue}, total={len(videos)}")
    finally:
        session.close()


# ────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 60)
    print("Video Manager - Metadata Test Suite")
    print("=" * 60)

    test_t1_status_computation()
    test_t2_clear_and_rescrape()
    test_t3_manual_edit_preserves_source()
    test_t4_actress_tag_edit()
    test_t5_scraper_sets_source()
    test_t6_existing_data_source()

    print("\n" + "=" * 60)
    print(f"Results: {PASS} passed, {FAIL} failed")
    print("=" * 60)

    if FAIL > 0:
        sys.exit(1)
    else:
        print("All tests passed!")
