"""End-to-end test: batch move logic (no Qt)."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database import init_db, get_session
from models import Video

PASS = 0
FAIL = 0

def check(name, condition, detail=""):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name}  -- {detail}")

def test_batch_move_logic():
    """Simulate moving 3 files: verify all are moved, metadata preserved."""
    print("\n=== Batch Move Logic Test ===")
    tmpdir = tempfile.mkdtemp()
    subdir = os.path.join(tmpdir, "sub")
    os.makedirs(subdir, exist_ok=True)

    init_db()
    session = get_session()

    # Create 3 test files with metadata
    files = []
    for i in range(3):
        name = f"test_move_{i}.mkv"
        path = os.path.join(subdir, name)
        with open(path, "wb") as f:
            f.write(os.urandom(1024))
        v = Video(file_name=name, file_path=path, file_size=1024,
                  code_number=f"CODE-{i}", title=f"Title {i}",
                  metadata_source="scraper")
        session.add(v)
        files.append(v)
    session.commit()
    ids = [v.id for v in files]
    print(f"  Created {len(files)} videos with metadata in {subdir}")

    # Simulate batch move to a new folder
    dest = os.path.join(tmpdir, "dest")
    os.makedirs(dest, exist_ok=True)
    moved = 0
    skipped = 0
    errors = []

    for vid in ids:
        video = session.query(Video).get(vid)
        src = os.path.normpath(video.file_path)
        new_path = os.path.normpath(os.path.join(dest, os.path.basename(src)))

        if not os.path.exists(src):
            errors.append(f"Not found: {src}")
            continue
        if os.path.normcase(new_path) == os.path.normcase(src):
            continue
        if os.path.exists(new_path):
            skipped += 1
            continue

        # DB first (as fixed in move handler)
        video.file_path = new_path
        video.file_name = os.path.basename(new_path)
        session.commit()

        try:
            shutil.move(src, new_path)
            moved += 1
        except OSError as e:
            video.file_path = src
            video.file_name = os.path.basename(src)
            session.commit()
            errors.append(str(e))

    check("all 3 moved", moved == 3, f"moved={moved}")
    check("no skips", skipped == 0, f"skipped={skipped}")
    check("no errors", len(errors) == 0, f"errors={errors}")

    # Verify metadata preserved
    for i, vid in enumerate(ids):
        v2 = session.query(Video).get(vid)
        check(f"  file {i}: code preserved", v2.code_number == f"CODE-{i}",
              f"got {v2.code_number!r}")
        check(f"  file {i}: title preserved", v2.title == f"Title {i}",
              f"got {v2.title!r}")
        check(f"  file {i}: source preserved",
              v2.metadata_source == "scraper",
              f"got {v2.metadata_source!r}")
        check(f"  file {i}: path updated",
              os.path.normcase(v2.file_path).startswith(os.path.normcase(dest)),
              f"path={v2.file_path}")
        check(f"  file {i}: file exists at new path",
              os.path.exists(v2.file_path),
              f"path={v2.file_path}")

    # Cleanup
    for v in files:
        session.delete(v)
    session.commit()
    session.close()
    shutil.rmtree(tmpdir, ignore_errors=True)

if __name__ == "__main__":
    test_batch_move_logic()
    print(f"\nResults: {PASS} passed, {FAIL} failed")
    if FAIL:
        sys.exit(1)
    else:
        print("All tests passed!")
