"""Full integration test: simulate user flow of add directory + scan + click.

WARNING: This test operates on your REAL database and config.
Run with --clean flag to reset state before testing.
"""
import sys
from pathlib import Path

sys.path.insert(0, ".")


def _clean_state():
    for f in [Path.home() / ".video-manager" / "videos.db",
              Path.home() / ".video-manager" / "config.json"]:
        if f.exists():
            f.unlink()
            print(f"  Deleted {f}")


def main():
    clean = "--clean" in sys.argv
    if clean:
        print("=== Cleaning state (--clean flag detected) ===")
        _clean_state()
    else:
        print("=== Using existing DB/config (use --clean to reset) ===")

    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QTimer

    from database import init_db, get_session
    from services.device_manager import sync_devices
    from config import get_config, save_config
    from ui.widgets.device_panel import ROLE_PATH, ROLE_KIND

    app = QApplication(sys.argv)

    init_db()
    sync_devices()

    from ui.main_window import MainWindow
    window = MainWindow()

    print("=== Initial state ===")
    cfg = get_config()
    print(f"scan_directories: {cfg.scan_directories}")
    print(f"DB videos: {get_session().query(__import__('models').Video).count()}")

    panel = window.device_panel
    tree = panel.tree
    print(f"Tree top-level count: {tree.topLevelItemCount()}")
    for i in range(tree.topLevelItemCount()):
        item = tree.topLevelItem(i)
        print(f"  T{tree.indexOfTopLevelItem(item)}: [{item.data(0, ROLE_KIND)}] {item.text(0)}")

    print("\n=== After adding D:/fetish/AV ===")
    norm = "D:/fetish/AV".replace("/", "\\")
    cfg.scan_directories.append(norm)
    save_config()
    panel.refresh()

    tree = panel.tree
    print(f"Tree top-level count: {tree.topLevelItemCount()}")
    for i in range(tree.topLevelItemCount()):
        item = tree.topLevelItem(i)
        kind = item.data(0, ROLE_KIND)
        path = item.data(0, ROLE_PATH)
        print(f"  [{kind}] {item.text(0)}")
        for j in range(item.childCount()):
            child = item.child(j)
            ckind = child.data(0, ROLE_KIND)
            cpath = child.data(0, ROLE_PATH)
            ctext = child.text(0)
            print(f"    [{ckind}] text={ctext!r} path={cpath!r}")

    print("\n=== Simulating clicks ===")
    results = []
    def on_dir(path):
        results.append(("directory", path))
    def on_device(letter):
        results.append(("device", letter))
    def on_all():
        results.append(("all", None))

    panel.all_videos_selected.connect(on_all)
    panel.device_selected.connect(on_device)
    panel.directory_selected.connect(on_dir)

    for i in range(tree.topLevelItemCount()):
        item = tree.topLevelItem(i)
        kind = item.data(0, ROLE_KIND)
        if kind == "all":
            print(f"Clicking: 全部视频")
            tree.itemClicked.emit(item, 0)
        elif kind == "device":
            print(f"Clicking: {item.text(0)}")
            tree.itemClicked.emit(item, 0)
            for j in range(item.childCount()):
                child = item.child(j)
                ckind = child.data(0, ROLE_KIND)
                if ckind == "directory":
                    print(f"  Clicking: {child.text(0)}")
                    tree.itemClicked.emit(child, 0)
                    break

    print(f"Signals emitted: {results}")
    assert len(results) >= 2, f"Expected at least 2 signals (device + directory), got {len(results)}"
    assert results[0][0] == "all", f"Expected all first, got {results[0]}"

    device_sigs = [r for r in results if r[0] == "device"]
    dir_sigs = [r for r in results if r[0] == "directory"]
    assert len(device_sigs) >= 1, f"No device signal: {results}"
    assert len(dir_sigs) >= 1, f"No directory signal: {results}"
    assert dir_sigs[0][1] == "D:\\fetish\\AV", f"Wrong dir path: {dir_sigs[0][1]}"

    print("\n=== After scanning ===")
    from services.scanner import ScanService
    session = get_session()
    svc = ScanService()
    count = svc.scan_single_directory("D:/fetish/AV", session)
    print(f"Scanned {count} files")
    session.close()

    panel.refresh()
    tree = panel.tree
    print(f"Tree top-level count: {tree.topLevelItemCount()}")
    for i in range(tree.topLevelItemCount()):
        item = tree.topLevelItem(i)
        kind = item.data(0, ROLE_KIND)
        print(f"  [{kind}] {item.text(0)}")
        for j in range(item.childCount()):
            child = item.child(j)
            ckind = child.data(0, ROLE_KIND)
            print(f"    [{ckind}] {child.text(0)}")

    results2 = []
    panel.directory_selected.connect(lambda p: results2.append(p))
    for i in range(tree.topLevelItemCount()):
        item = tree.topLevelItem(i)
        if item.data(0, ROLE_KIND) == "device":
            for j in range(item.childCount()):
                child = item.child(j)
                if child.data(0, ROLE_KIND) == "directory":
                    tree.itemClicked.emit(child, 0)
                    break

    print(f"Directory click result: {results2}")
    assert len(results2) >= 1, "No signal from directory click"

    from models import Video
    session = get_session()
    total = session.query(Video).count()
    with_code = session.query(Video).filter(Video.code_number != None).count()
    session.close()
    print(f"\n=== Final DB state ===")
    print(f"Total videos: {total}, With code: {with_code}")

    print("\n" + "=" * 60)
    print("ALL INTEGRATION TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":
    main()
