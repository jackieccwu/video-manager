"""Test device_panel.refresh() after add directory."""
import sys
from pathlib import Path

sys.path.insert(0, ".")

from database import init_db
from services.device_manager import sync_devices
from config import get_config, save_config

# Clean start
for f in [Path.home() / ".video-manager" / "videos.db",
          Path.home() / ".video-manager" / "config.json"]:
    if f.exists():
        f.unlink()

init_db()
sync_devices()

# Simulate _register_directory EXACTLY as in app code
path = "D:/fetish/AV"
norm = path.replace("/", "\\")
cfg = get_config()
cfg.scan_directories.append(norm)
save_config()

print(f"Config dirs: {cfg.scan_directories}")

# Now test device_panel.refresh()
from ui.widgets.device_panel import DevicePanelWidget
from PySide6.QtWidgets import QApplication

app = QApplication(sys.argv)

panel = DevicePanelWidget()
panel.refresh()

tree = panel.tree
print(f"\nTop-level items: {tree.topLevelItemCount()}")
for i in range(tree.topLevelItemCount()):
    item = tree.topLevelItem(i)
    kind = item.data(0, 2)
    path = item.data(0, 1)
    print(f"  [{kind}] {item.text(0)}")
    print(f"       data_path={path!r}")
    for j in range(item.childCount()):
        child = item.child(j)
        ckind = child.data(0, 2)
        cpath = child.data(0, 1)
        print(f"    [{ckind}] {child.text(0)}")
        print(f"         data_path={cpath!r}")

# Test signal emission
print("\n--- Testing signals ---")

def on_all():
    print("  -> all_videos_selected emitted")
def on_device(letter):
    print(f"  -> device_selected: {letter!r}")
def on_dir(path):
    print(f"  -> directory_selected: {path!r}")
def on_add(letter):
    print(f"  -> add_directory_requested: {letter!r}")

panel.all_videos_selected.connect(on_all)
panel.device_selected.connect(on_device)
panel.directory_selected.connect(on_dir)
panel.add_directory_requested.connect(on_add)

# Simulate clicking each item
for i in range(tree.topLevelItemCount()):
    item = tree.topLevelItem(i)
    print(f"Clicking: {item.text(0)}")
    tree.itemClicked.emit(item, 0)
    for j in range(item.childCount()):
        child = item.child(j)
        ckind = child.data(0, 2)
        if ckind:  # only clickable items
            print(f"  Clicking: {child.text(0)}")
            tree.itemClicked.emit(child, 0)
