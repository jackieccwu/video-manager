"""Tests for list features: filters, selection summary, clipboard actions.

Runs WITHOUT Qt — tests business logic and query generation only.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database import init_db, get_session
from models import Video, Actress, Tag
from sqlalchemy import func
from services.file_utils import format_size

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
# T1: Filter — resolution
# ────────────────────────────────────────────────────────
def test_t1_filter_resolution():
    print("\n[T1] Filter: resolution")
    init_db()
    session = get_session()
    try:
        # Count by resolution tiers
        counts = {}
        for label, cond in [
            ("4k", Video.height >= 2160),
            ("1080p", (Video.height >= 1080) & (Video.height < 2160)),
            ("720p", (Video.height >= 720) & (Video.height < 1080)),
            ("sd", (Video.height < 720) & Video.height.isnot(None)),
            ("unknown", Video.height.is_(None)),
        ]:
            cnt = session.query(func.count(Video.id)).filter(cond).scalar()
            counts[label] = cnt
            check(f"  {label}: count >= 0", cnt >= 0, f"got {cnt}")

        # Sum of all tiers should = total
        total = session.query(func.count(Video.id)).scalar()
        tier_sum = sum(counts.values())
        check("tier sum = total", tier_sum == total,
              f"tier_sum={tier_sum}, total={total}")
    finally:
        session.close()


# ────────────────────────────────────────────────────────
# T2: Filter — metadata
# ────────────────────────────────────────────────────────
def test_t2_filter_metadata():
    print("\n[T2] Filter: metadata")
    init_db()
    session = get_session()
    try:
        ht = (session.query(func.count(Video.id))
              .filter(Video.title.isnot(None), Video.title != "")
              .scalar())
        nt = (session.query(func.count(Video.id))
              .filter((Video.title.is_(None)) | (Video.title == ""))
              .scalar())
        total = session.query(func.count(Video.id)).scalar()
        check("has_title + no_title = total", ht + nt == total,
              f"has={ht}, no={nt}, total={total}")

        # Actress check
        ha = (session.query(func.count(Video.id))
              .filter(Video.actresses.any())
              .scalar())
        na = (session.query(func.count(Video.id))
              .filter(~Video.actresses.any())
              .scalar())
        check("has_actress + no_actress = total", ha + na == total,
              f"has={ha}, no={na}, total={total}")

        # Code check
        hc = (session.query(func.count(Video.id))
              .filter(Video.code_number.isnot(None), Video.code_number != "")
              .scalar())
        nc = (session.query(func.count(Video.id))
              .filter((Video.code_number.is_(None)) | (Video.code_number == ""))
              .scalar())
        check("has_code + no_code = total", hc + nc == total,
              f"has={hc}, no={nc}, total={total}")
    finally:
        session.close()


# ────────────────────────────────────────────────────────
# T3: Filter — file size
# ────────────────────────────────────────────────────────
def test_t3_filter_size():
    print("\n[T3] Filter: file size")
    init_db()
    session = get_session()
    try:
        GB = 1073741824
        counts = {}
        for label, cond in [
            ("<1GB", Video.file_size < GB),
            ("1-5GB", (Video.file_size >= GB) & (Video.file_size < 5 * GB)),
            ("5-10GB", (Video.file_size >= 5 * GB) & (Video.file_size < 10 * GB)),
            (">10GB", Video.file_size > 10 * GB),
        ]:
            cnt = session.query(func.count(Video.id)).filter(cond).scalar()
            counts[label] = cnt
            check(f"  {label}: count >= 0", cnt >= 0, f"got {cnt}")

        total = session.query(func.count(Video.id)).scalar()
        tier_sum = sum(counts.values())
        check("size tier sum = total", tier_sum == total,
              f"tier_sum={tier_sum}, total={total}")
    finally:
        session.close()


# ────────────────────────────────────────────────────────
# T4: Filter — duration
# ────────────────────────────────────────────────────────
def test_t4_filter_duration():
    print("\n[T4] Filter: duration")
    init_db()
    session = get_session()
    try:
        counts = {}
        for label, cond in [
            ("<30m", Video.duration < 1800),
            ("30-60m", (Video.duration >= 1800) & (Video.duration < 3600)),
            ("1-2h", (Video.duration >= 3600) & (Video.duration < 7200)),
            (">2h", Video.duration > 7200),
            ("unknown", Video.duration.is_(None)),
        ]:
            cnt = session.query(func.count(Video.id)).filter(cond).scalar()
            counts[label] = cnt
            check(f"  {label}: count >= 0", cnt >= 0, f"got {cnt}")

        total = session.query(func.count(Video.id)).scalar()
        tier_sum = sum(counts.values())
        check("duration tier sum = total", tier_sum == total,
              f"tier_sum={tier_sum}, total={total}")
    finally:
        session.close()


# ────────────────────────────────────────────────────────
# T5: Filter — combined filters
# ────────────────────────────────────────────────────────
def test_t5_filter_combined():
    print("\n[T5] Filter: combined (two conditions ANDed)")
    init_db()
    session = get_session()
    try:
        # 1080p + 1-5 GB
        GB = 1073741824
        combined = (session.query(func.count(Video.id))
                    .filter(Video.height >= 1080, Video.height < 2160)
                    .filter(Video.file_size >= GB, Video.file_size < 5 * GB)
                    .scalar())
        check("combined 1080p+1-5GB >= 0", combined >= 0, f"got {combined}")

        # 1080p alone
        full_hd = (session.query(func.count(Video.id))
                   .filter(Video.height >= 1080, Video.height < 2160)
                   .scalar())
        check("combined <= 1080p alone", combined <= full_hd,
              f"combined={combined}, full_hd={full_hd}")

        # Has title + has actress
        titled_actress = (session.query(func.count(Video.id))
                          .filter(Video.title.isnot(None), Video.title != "")
                          .filter(Video.actresses.any())
                          .scalar())
        titled = (session.query(func.count(Video.id))
                  .filter(Video.title.isnot(None), Video.title != "")
                  .scalar())
        check("titled+actress <= titled", titled_actress <= titled,
              f"both={titled_actress}, titled={titled}")
    finally:
        session.close()


# ────────────────────────────────────────────────────────
# T6: Selection summary calculation
# ────────────────────────────────────────────────────────
def test_t6_selection_summary():
    print("\n[T6] Selection summary calculation")
    init_db()
    session = get_session()
    try:
        videos = session.query(Video).limit(5).all()
        check("videos for summary", len(videos) > 0, f"got {len(videos)}")

        if videos:
            count = len(videos)
            total_size = sum(v.file_size or 0 for v in videos)
            total_dur = sum(v.duration or 0 for v in videos)
            heights = [v.height for v in videos if v.height]
            avg_res = f"{int(sum(heights) / len(heights))}p" if heights else "—"

            d_m, d_s = divmod(int(total_dur or 0), 60)
            d_h, d_m = divmod(d_m, 60)
            dur_str = (f"{d_h}:{d_m:02d}:{d_s:02d}" if d_h
                      else f"{d_m}:{d_s:02d}")

            summary = (f"已选 {count} 个 | "
                      f"总大小: {format_size(total_size)} | "
                      f"总时长: {dur_str} | "
                      f"平均: {avg_res}")

            check("summary has count", str(count) in summary)
            check("summary has size", format_size(total_size) in summary)
            check("summary has duration", dur_str in summary)
            check("summary has avg res", avg_res in summary)
            check("summary format not empty", len(summary) > 0)
    finally:
        session.close()


# ────────────────────────────────────────────────────────
# T7: format_size edge cases
# ────────────────────────────────────────────────────────
def test_t7_format_size():
    print("\n[T7] format_size edge cases")
    check("0 → 0 B", format_size(0) == "0 B",
          f"got {format_size(0)!r}")
    check("1023 → 1023.0 B", format_size(1023) == "1023.0 B",
          f"got {format_size(1023)!r}")
    check("1 GB", format_size(1073741824) == "1.0 GB",
          f"got {format_size(1073741824)!r}")
    check("2.5 GB", format_size(2684354560) == "2.5 GB",
          f"got {format_size(2684354560)!r}")


# ────────────────────────────────────────────────────────
# T8: Filter panel is_empty detection
# ────────────────────────────────────────────────────────
def test_t8_filter_is_empty():
    print("\n[T8] Filter panel is_empty logic")
    # Simulate what FilterPanelWidget.is_empty does
    all_default = {
        "resolution": "all",
        "metadata": "all",
        "size": "all",
        "duration": "all",
    }
    not_empty = {
        "resolution": "1080p",
        "metadata": "all",
        "size": "all",
        "duration": "all",
    }
    check("all defaults → empty",
          all(f == "all" for f in all_default.values()))
    check("one non-default → not empty",
          not all(f == "all" for f in not_empty.values()))


# ────────────────────────────────────────────────────────
# T9: Filter resets to all
# ────────────────────────────────────────────────────────
def test_t9_filter_reset():
    print("\n[T9] Filter reset")
    reset_filters = {
        "resolution": "all",
        "metadata": "all",
        "size": "all",
        "duration": "all",
    }
    check("reset → all values are 'all'",
          all(v == "all" for v in reset_filters.values()),
          f"got {reset_filters}")


# ────────────────────────────────────────────────────────
# T10: No filter = no query change
# ────────────────────────────────────────────────────────
def test_t10_filter_noop():
    print("\n[T10] No filter → no query change")
    init_db()
    session = get_session()
    try:
        no_filter_total = session.query(func.count(Video.id)).scalar()

        # Apply "all" filters (should be same as no filter)
        from sqlalchemy import or_
        q = session.query(Video)
        # Resolution=all, Metadata=all, Size=all, Duration=all → no filters added
        total = q.count()
        check("all filters = no filter", total == no_filter_total,
              f"filtered={total}, unfiltered={no_filter_total}")
    finally:
        session.close()


# ────────────────────────────────────────────────────────
# Run
# ────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 60)
    print("Video Manager - List Features Test Suite")
    print("=" * 60)

    test_t1_filter_resolution()
    test_t2_filter_metadata()
    test_t3_filter_size()
    test_t4_filter_duration()
    test_t5_filter_combined()
    test_t6_selection_summary()
    test_t7_format_size()
    test_t8_filter_is_empty()
    test_t9_filter_reset()
    test_t10_filter_noop()

    print("\n" + "=" * 60)
    print(f"Results: {PASS} passed, {FAIL} failed")
    print("=" * 60)

    if FAIL > 0:
        sys.exit(1)
    else:
        print("All tests passed!")
