"""
FFmpeg Helper
=============
Wraps all FFmpeg operations needed for video voice changing.

Uses imageio-ffmpeg which ships a pre-built ffmpeg binary —
NO manual ffmpeg installation needed on Windows, macOS, or Linux.

Operations:
  • get_ffmpeg()           → path to ffmpeg binary
  • get_video_info()       → duration, resolution, fps, has_audio
  • extract_audio()        → video → WAV (lossless)
  • mux_audio_video()      → original video + new WAV → output MP4
  • extract_thumbnail()    → first frame as JPEG (for UI preview)
  • open_in_file_manager() → reveal a file/folder in Explorer / Finder / file manager
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Optional


# ---------------------------------------------------------------------------
# FFmpeg binary
# ---------------------------------------------------------------------------

def get_ffmpeg() -> str:
    """
    Return path to the ffmpeg binary.
    Priority:
      1. System PATH (if user already has ffmpeg)
      2. imageio-ffmpeg bundled binary (auto-downloaded on first use)
    """
    # Try system ffmpeg first
    try:
        result = subprocess.run(
            ["ffmpeg", "-version"],
            capture_output=True, timeout=5,
        )
        if result.returncode == 0:
            return "ffmpeg"
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    # Fall back to imageio-ffmpeg
    try:
        import imageio_ffmpeg
        path = imageio_ffmpeg.get_ffmpeg_exe()
        return path
    except ImportError:
        raise RuntimeError(
            "ffmpeg not found.\n"
            "Run install.bat (Windows) or install.sh (macOS/Linux) to "
            "install the imageio-ffmpeg package, or install ffmpeg "
            "manually from https://ffmpeg.org/download.html"
        )


def check_ffmpeg() -> tuple[bool, str]:
    """Return (ok, message). Safe to call without raising."""
    try:
        ffmpeg = get_ffmpeg()
        return True, ffmpeg
    except RuntimeError as e:
        return False, str(e)


# ---------------------------------------------------------------------------
# Video information
# ---------------------------------------------------------------------------

class VideoInfo:
    def __init__(self, path: str):
        self.path    = path
        self.width   = 0
        self.height  = 0
        self.fps     = 0.0
        self.duration_s = 0.0
        self.has_audio  = False
        self.audio_channels = 0
        self.audio_sample_rate = 44100
        self.size_mb = 0.0
        self.error: Optional[str] = None

    @property
    def duration_str(self) -> str:
        s = int(self.duration_s)
        m, sec = divmod(s, 60)
        h, m   = divmod(m, 60)
        if h:
            return f"{h}h {m:02d}m {sec:02d}s"
        return f"{m}m {sec:02d}s"

    @property
    def resolution_str(self) -> str:
        return f"{self.width}×{self.height}"

    @property
    def fps_str(self) -> str:
        return f"{self.fps:.2f} fps"


def _find_ffprobe(ffmpeg_exe: str) -> Optional[str]:
    """
    Try to locate an ffprobe binary near the ffmpeg one, or on PATH.
    Returns None if no working ffprobe can be found (this is normal when
    only the imageio-ffmpeg bundled `ffmpeg` binary is available, since
    that package does NOT ship ffprobe).
    """
    candidates = []

    # Same filename pattern as the ffmpeg binary, but "ffprobe"
    base = os.path.basename(ffmpeg_exe)
    if "ffmpeg" in base:
        sibling = os.path.join(
            os.path.dirname(ffmpeg_exe), base.replace("ffmpeg", "ffprobe")
        )
        candidates.append(sibling)

    # Plain "ffprobe" on PATH
    candidates.append("ffprobe")

    for c in candidates:
        try:
            result = subprocess.run(
                [c, "-version"], capture_output=True, timeout=5
            )
            if result.returncode == 0:
                return c
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            continue

    return None


def get_video_info(path: str) -> VideoInfo:
    """
    Extract video metadata.

    Tries ffprobe first (most accurate, structured JSON). If ffprobe isn't
    available — which is the normal case when relying on the bundled
    imageio-ffmpeg binary — falls back to parsing `ffmpeg -i <file>`'s
    stderr output, which always lists every stream.
    """
    info = VideoInfo(path)
    info.size_mb = os.path.getsize(path) / 1_048_576

    ffmpeg_exe  = get_ffmpeg()
    ffprobe_exe = _find_ffprobe(ffmpeg_exe)

    if ffprobe_exe:
        try:
            result = subprocess.run(
                [ffprobe_exe, "-v", "quiet", "-print_format", "json",
                 "-show_streams", "-show_format", path],
                capture_output=True, text=True, timeout=15,
            )
            data = json.loads(result.stdout)
            if data.get("streams"):
                _parse_ffprobe_json(info, data)
                return info
        except Exception:
            pass  # fall through to ffmpeg-based parsing

    # ---- Fallback: parse `ffmpeg -i <path>` stderr -----------------------
    try:
        result = subprocess.run(
            [ffmpeg_exe, "-i", path, "-hide_banner"],
            capture_output=True, text=True, timeout=15,
        )
        _parse_ffmpeg_stderr(info, result.stderr)
    except Exception as e:
        info.error = str(e)

    return info


def _parse_ffprobe_json(info: "VideoInfo", data: dict) -> None:
    streams = data.get("streams", [])
    fmt     = data.get("format", {})

    try:
        info.duration_s = float(fmt.get("duration", 0))
    except (ValueError, TypeError):
        pass

    for stream in streams:
        codec_type = stream.get("codec_type", "")

        if codec_type == "video" and not info.width:
            info.width  = stream.get("width",  0)
            info.height = stream.get("height", 0)
            r = stream.get("r_frame_rate", "0/1")
            try:
                num, den = r.split("/")
                info.fps = float(num) / float(den) if float(den) else 0.0
            except Exception:
                pass
            if not info.duration_s:
                try:
                    info.duration_s = float(stream.get("duration", 0))
                except (ValueError, TypeError):
                    pass

        elif codec_type == "audio":
            info.has_audio = True
            info.audio_channels    = int(stream.get("channels", 1))
            info.audio_sample_rate = int(stream.get("sample_rate", 44100))


# Regex patterns for parsing `ffmpeg -i <file>` stderr output, e.g.:
#   Duration: 00:01:23.45, start: 0.000000, bitrate: 1234 kb/s
#     Stream #0:0(und): Video: h264 ..., 1280x720 [SAR 1:1 DAR 16:9], 30 fps, ...
#     Stream #0:1(und): Audio: aac (LC), 44100 Hz, stereo, fltp, 128 kb/s
_RE_DURATION = re.compile(
    r"Duration:\s*(\d+):(\d{2}):(\d+(?:\.\d+)?)"
)
_RE_VIDEO_STREAM = re.compile(
    r"Stream #\d+:\d+.*?Video:.*?(\d{2,5})x(\d{2,5})(?:[^,]*?,\s*([\d.]+)\s*fps)?",
    re.IGNORECASE,
)
_RE_AUDIO_STREAM = re.compile(
    r"Stream #\d+:\d+.*?Audio:.*?(\d+)\s*Hz,\s*([a-zA-Z0-9.\-]+)",
    re.IGNORECASE,
)

_CHANNEL_LAYOUT_MAP = {
    "mono": 1, "stereo": 2, "2.1": 3, "5.1": 6,
    "5.1(side)": 6, "7.1": 8, "quad": 4,
}


def _parse_ffmpeg_stderr(info: "VideoInfo", stderr: str) -> None:
    m = _RE_DURATION.search(stderr)
    if m:
        h, mi, s = m.groups()
        info.duration_s = int(h) * 3600 + int(mi) * 60 + float(s)

    vm = _RE_VIDEO_STREAM.search(stderr)
    if vm:
        info.width  = int(vm.group(1))
        info.height = int(vm.group(2))
        if vm.group(3):
            try:
                info.fps = float(vm.group(3))
            except ValueError:
                pass

    am = _RE_AUDIO_STREAM.search(stderr)
    if am:
        info.has_audio = True
        try:
            info.audio_sample_rate = int(am.group(1))
        except ValueError:
            pass
        layout = am.group(2).lower()
        info.audio_channels = _CHANNEL_LAYOUT_MAP.get(layout, 2)


# ---------------------------------------------------------------------------
# Audio extraction
# ---------------------------------------------------------------------------

def extract_audio(video_path: str, audio_wav_path: str,
                  sample_rate: int = 44100) -> None:
    """
    Extract audio from video to a 32-bit float PCM WAV file.
    Stereo layout, for pedalboard compatibility.
    """
    ffmpeg = get_ffmpeg()
    cmd = [
        ffmpeg, "-y",
        "-i", video_path,
        "-vn",                       # no video
        "-acodec", "pcm_f32le",      # 32-bit float PCM (best for processing)
        "-ar", str(sample_rate),     # target sample rate
        "-ac", "2",                  # stereo
        audio_wav_path,
    ]
    _run(cmd, "audio extraction")


# ---------------------------------------------------------------------------
# Video + audio muxing
# ---------------------------------------------------------------------------

def mux_audio_video(video_path: str, audio_wav_path: str,
                    output_path: str) -> None:
    """
    Combine original video stream (copied, no re-encode) with
    the new processed audio (encoded to AAC for MP4 compatibility).

    Instagram/YouTube both accept H.264 + AAC in MP4 — this is standard.
    """
    ffmpeg = get_ffmpeg()
    cmd = [
        ffmpeg, "-y",
        "-i", video_path,        # original video (all streams)
        "-i", audio_wav_path,    # processed audio
        "-c:v", "copy",          # video: bit-exact copy, no quality loss
        "-c:a", "aac",           # audio: AAC (required for .mp4)
        "-b:a", "192k",          # audio bitrate — good for voice
        "-map", "0:v:0",         # use first video stream from original
        "-map", "1:a:0",         # use audio from processed WAV
        "-movflags", "+faststart",  # web-optimised: moov atom at front
        "-shortest",             # trim to shorter of video/audio
        output_path,
    ]
    _run(cmd, "muxing")


# ---------------------------------------------------------------------------
# Thumbnail extraction
# ---------------------------------------------------------------------------

def extract_thumbnail(video_path: str, output_jpg: str,
                      time_s: float = 0.0, max_size: int = 320) -> bool:
    """Extract a single frame as JPEG for the UI preview. Returns True on success."""
    try:
        ffmpeg = get_ffmpeg()
        cmd = [
            ffmpeg, "-y",
            "-ss", str(time_s),
            "-i", video_path,
            "-frames:v", "1",
            "-vf", f"scale={max_size}:-1",
            "-q:v", "5",
            output_jpg,
        ]
        _run(cmd, "thumbnail", check=False)
        return os.path.exists(output_jpg)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Reveal file/folder in the OS file manager (cross-platform)
# ---------------------------------------------------------------------------

def open_in_file_manager(path: str) -> bool:
    """
    Open `path` (a file or folder) in the system's file manager —
    Explorer on Windows, Finder on macOS, the default file manager on Linux.

    If `path` is a file, its containing folder is opened (and, on Windows,
    the file is highlighted). Returns True if a launch attempt was made
    without raising, False otherwise.
    """
    try:
        p = Path(path)
        target = p if p.is_dir() else p.parent

        if os.name == "nt":
            if p.is_file():
                # Highlight the file inside Explorer
                subprocess.run(["explorer", "/select,", str(p)], check=False)
            else:
                os.startfile(str(target))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            if p.is_file():
                subprocess.run(["open", "-R", str(p)], check=False)
            else:
                subprocess.run(["open", str(target)], check=False)
        else:
            # Linux / other Unix — most desktops support xdg-open on folders
            subprocess.run(["xdg-open", str(target)], check=False)

        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Internal
# ---------------------------------------------------------------------------

def _run(cmd: list, label: str, check: bool = True) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=600,           # 10-minute max for long videos
        )
        if check and result.returncode != 0:
            raise RuntimeError(
                f"FFmpeg {label} failed (code {result.returncode}):\n"
                f"{result.stderr[-800:]}"
            )
        return result
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"FFmpeg {label} timed out after 10 minutes.")
