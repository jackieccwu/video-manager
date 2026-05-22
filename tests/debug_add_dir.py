"""Diagnose directory add + device matching."""
import sys, os
from pathlib import Path

sys.path.insert(0, ".")

from database import init_db, get_session
from services.device_manager import sync_devices
from config import get_config, save_config
from models import StorageDevice

init_db()
sync_devices()

# Simulate EXACTLY what _register_directory does:
# QFileDialog returns path with forward slashes
test_path = "D:/fetish/AV"
norm = test_path.replace("/", "\\")
print(f"test_path = {test_path!r}")
print(f"norm      = {norm!r}")
print(f"norm printed = {norm}")
print(f"norm hex = {norm.encode('utf-8').hex()}")

# Check if \f is literal
for i, ch in enumerate(norm):
    print(f"  char[{i}] = {ch!r} (ord={ord(ch)})")

cfg = get_config()
cfg.scan_directories.append(norm)
save_config()
print(f"\nConfig dirs = {cfg.scan_directories!r}")

# Check device matching
session = get_session()
devices = session.query(StorageDevice).all()
print(f"\nDevices in DB: {len(devices)}")
for d in devices:
    if d.drive_letter:
        match = norm.upper().startswith(d.drive_letter.upper())
        print(f"  {d.drive_letter!r:12s} name={d.volume_name!r:20s} serial={d.volume_serial!r:15s} match={match}")
session.close()
