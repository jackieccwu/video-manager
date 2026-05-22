"""Test SQL LIKE with backslash paths."""
import sys
sys.path.insert(0, ".")

from database import init_db, get_session
from models import Video

init_db()
session = get_session()
total = session.query(Video).count()
print(f"Total videos: {total}")

if total == 0:
    print("No videos in DB — run scan first")
    session.close()
    exit()

# Show a sample file path
v = session.query(Video).first()
print(f"Sample path: {v.file_path!r}")

# Test 1: LIKE with raw backslash
kw = "D:\\fetish\\AV"
pattern = f"%{kw}%"
print(f"\nTest 1: LIKE {pattern!r}")
r1 = session.query(Video).filter(Video.file_path.like(pattern)).count()
print(f"  Result: {r1}")

# Test 2: LIKE with escaped backslash (\\ -> \\\\)
escaped = kw.replace("\\", "\\\\")
pattern2 = f"%{escaped}%"
print(f"\nTest 2: LIKE {pattern2!r}")
r2 = session.query(Video).filter(Video.file_path.like(pattern2)).count()
print(f"  Result: {r2}")

# Test 3: LIKE prefix match
prefix = kw + "%"
print(f"\nTest 3: LIKE {prefix!r}")
r3 = session.query(Video).filter(Video.file_path.like(prefix)).count()
print(f"  Result: {r3}")

# Test 4: startswith using SQL
print(f"\nTest 4: LIKE with escaped prefix")
prefix_escaped = escaped + "%"
r4 = session.query(Video).filter(Video.file_path.like(prefix_escaped)).count()
print(f"  Result: {r4}")

# Test 5: Use contains (sqlalchemy)
print(f"\nTest 5: contains()")
r5 = session.query(Video).filter(Video.file_path.contains(kw)).count()
print(f"  Result: {r5}")

# Test 6: Use startswith (sqlalchemy)
print(f"\nTest 6: startswith()")
r6 = session.query(Video).filter(Video.file_path.startswith(kw)).count()
print(f"  Result: {r6}")

session.close()
