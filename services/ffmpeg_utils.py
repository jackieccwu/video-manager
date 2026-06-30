from __future__ import annotations

import functools
import json
import subprocess
import os
from pathlib import Path


def _common_install_dirs() -> list[str]:
    """Return common FFmpeg install locations to search for fallback."""
    dirs = []
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA", "")
        if local:
            # winget install path
            winget_base = os.path.join(local, "Microsoft", "WinGet", "Packages")
            if os.path.isdir(winget_base):
                for entry in os.listdir(winget_base):
                    if "FFmpeg" in entry or "ffmpeg" in entry:
                        inner = os.path.join(winget_base, entry)
                        for sub in os.listdir(inner):
                            bin_dir = os.path.join(inner, sub, "bin")
                            if os.path.isdir(bin_dir):
                                dirs.append(bin_dir)
        dirs.extend([
            os.path.join(os.environ.get("ProgramFiles", "C:\\Program Files"), "FFmpeg", "bin"),
            os.path.join(os.environ.get("ProgramFiles(x86)", "C:\\Program Files (x86)"), "FFmpeg", "bin"),
        ])
    return dirs


@functools.lru_cache(maxsize=1)
def _find_ffprobe() -> str:
    """Find ffprobe in PATH or common locations."""
    exe_name = "ffprobe.exe" if os.name == "nt" else "ffprobe"
    if subprocess.run(["where" if os.name == "nt" else "which", exe_name],
                      capture_output=True, shell=(os.name == "nt")).returncode == 0:
        return exe_name
    for d in _common_install_dirs():
        candidate = os.path.join(d, exe_name)
        if os.path.isfile(candidate):
            return candidate
    return "ffprobe"


@functools.lru_cache(maxsize=1)
def _find_ffmpeg() -> str:
    """Find ffmpeg in PATH or common locations."""
    exe_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    if subprocess.run(["where" if os.name == "nt" else "which", exe_name],
                      capture_output=True, shell=(os.name == "nt")).returncode == 0:
        return exe_name
    for d in _common_install_dirs():
        candidate = os.path.join(d, exe_name)
        if os.path.isfile(candidate):
            return candidate
    return "ffmpeg"


def _run_ff(args, timeout=30):
    """Run ffprobe/ffmpeg, handling encoding issues on Windows."""
    result = subprocess.run(args, capture_output=True, timeout=timeout)
    stdout = result.stdout.decode("utf-8", errors="replace") if result.stdout else ""
    stderr = result.stderr.decode("utf-8", errors="replace") if result.stderr else ""
    return result.returncode, stdout, stderr


def get_video_metadata(file_path: str | Path) -> dict:
    """Extract video metadata using ffprobe. Returns dict with keys:
    duration, width, height, codec, bitrate, file_size"""
    file_path = str(file_path)
    ffprobe_cmd = _find_ffprobe()

    args = [
        ffprobe_cmd, "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", file_path
    ]

    rc, stdout, stderr = _run_ff(args, timeout=30)
    if rc != 0:
        raise RuntimeError(f"ffprobe failed: {stderr}")

    data = json.loads(stdout)

    metadata = {
        "duration": None,
        "width": None,
        "height": None,
        "codec": None,
        "bitrate": None,
    }

    # Find video stream
    for stream in data.get("streams", []):
        if stream.get("codec_type") == "video":
            metadata["width"] = stream.get("width")
            metadata["height"] = stream.get("height")
            metadata["codec"] = stream.get("codec_name")
            dur = stream.get("duration")
            if dur:
                metadata["duration"] = float(dur)
            meta_bitrate = stream.get("bit_rate")
            if meta_bitrate:
                metadata["bitrate"] = int(meta_bitrate)
            break

    # Fallback to format-level info
    fmt = data.get("format", {})
    if metadata["duration"] is None:
        dur = fmt.get("duration")
        if dur:
            metadata["duration"] = float(dur)
    if metadata["bitrate"] is None:
        br = fmt.get("bit_rate")
        if br:
            metadata["bitrate"] = int(br)

    return metadata


def generate_thumbnail(file_path: str | Path, output_path: str | Path,
                       seek_seconds: float = 10, width: int = 320) -> str | None:
    """Generate thumbnail image using ffmpeg. Returns output path on success."""
    file_path = str(file_path)
    output_path = str(output_path)
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    ffmpeg_cmd = _find_ffmpeg()

    args = [
        ffmpeg_cmd, "-y", "-ss", str(seek_seconds), "-i", file_path,
        "-vframes", "1", "-vf", f"scale={width}:-1",
        "-q:v", "3", output_path
    ]

    rc, _, _ = _run_ff(args, timeout=60)
    if rc == 0 and os.path.exists(output_path):
        return output_path

    # Fallback: seek to 1 second
    args[3] = "1"
    rc, _, _ = _run_ff(args, timeout=60)
    if rc == 0 and os.path.exists(output_path):
        return output_path

    return None
