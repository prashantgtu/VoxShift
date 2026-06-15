"""
Diagnostic script — run this on one of your video files to see exactly
what ffmpeg/ffprobe is detecting.

Usage:
    python diagnose.py "path/to/your/video.mp4"
"""

import sys
import os
import subprocess
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from voxshift_video.ffmpeg_helper import get_ffmpeg, get_video_info


def main():
    if len(sys.argv) < 2:
        print("Usage: python diagnose.py \"path/to/video.mp4\"")
        return

    video_path = sys.argv[1]
    print(f"Checking: {video_path}")
    print(f"Exists: {os.path.exists(video_path)}")
    print()

    # 1. Find ffmpeg
    try:
        ffmpeg_exe = get_ffmpeg()
        print(f"ffmpeg binary: {ffmpeg_exe}")
        print(f"  exists on disk: {os.path.exists(ffmpeg_exe)}")
    except Exception as e:
        print(f"ERROR getting ffmpeg: {e}")
        return

    ffprobe_exe = ffmpeg_exe.replace("ffmpeg", "ffprobe")
    print(f"ffprobe guess:  {ffprobe_exe}")
    print(f"  exists on disk: {os.path.exists(ffprobe_exe)}")
    print()

    # 2. Run ffprobe directly
    print("--- Running ffprobe -show_streams ---")
    try:
        result = subprocess.run(
            [ffprobe_exe if os.path.exists(ffprobe_exe) else "ffprobe",
             "-v", "quiet", "-print_format", "json",
             "-show_streams", "-show_format", video_path],
            capture_output=True, text=True, timeout=15,
        )
        print("Return code:", result.returncode)
        print("STDERR:", result.stderr[:500])
        data = json.loads(result.stdout or "{}")
        print(json.dumps(data.get("streams", []), indent=2)[:2000])
    except Exception as e:
        print(f"ffprobe failed: {e}")

    print()
    print("--- Running ffmpeg -show_streams (fallback) ---")
    try:
        result = subprocess.run(
            [ffmpeg_exe, "-v", "quiet", "-print_format", "json",
             "-show_streams", "-show_format", "-i", video_path],
            capture_output=True, text=True, timeout=15,
        )
        print("Return code:", result.returncode)
        print("STDERR:", result.stderr[:500])
        data = json.loads(result.stdout or "{}")
        print(json.dumps(data.get("streams", []), indent=2)[:2000])
    except Exception as e:
        print(f"ffmpeg fallback failed: {e}")

    print()
    print("--- get_video_info() result (what the app actually uses) ---")
    info = get_video_info(video_path)
    print(f"has_audio:         {info.has_audio}")
    print(f"audio_channels:    {info.audio_channels}")
    print(f"audio_sample_rate: {info.audio_sample_rate}")
    print(f"width x height:    {info.width}x{info.height}")
    print(f"duration:          {info.duration_str}")
    print(f"error:             {info.error}")


if __name__ == "__main__":
    main()
