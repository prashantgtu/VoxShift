"""
Audio Processor
===============
Processes a WAV file through a pedalboard effects chain in chunks,
reporting progress via a callback.

Designed for offline (non-real-time) use — prioritises quality over speed.
Works on any language including Hindi.
"""

from __future__ import annotations

import os
import tempfile
import threading
import time
from typing import Callable, Optional

import numpy as np

try:
    from pedalboard.io import AudioFile
    PB_IO_OK = True
except ImportError:
    PB_IO_OK = False

from .ffmpeg_helper import (
    extract_audio, mux_audio_video,
    get_video_info, extract_thumbnail,
)
from .presets import VoicePreset, get_preset


# Processing chunk size — 5 seconds per chunk.
# Larger chunks = better effect coherence, more memory.
CHUNK_SECONDS = 5.0


class ProcessingResult:
    """Outcome of a process_video() call."""

    def __init__(self):
        self.success    = False
        self.output_path: Optional[str] = None
        self.error: Optional[str]       = None
        self.duration_s  = 0.0
        self.elapsed_s   = 0.0

    def __repr__(self):
        if self.success:
            return f"<ProcessingResult OK → {self.output_path}>"
        return f"<ProcessingResult FAILED: {self.error}>"


class VideoProcessor:
    """
    Orchestrates the full pipeline:
        video → extract WAV → apply effects → mux back → output MP4

    Thread-safe: process() can be called from a background thread.
    Cancel by calling cancel().
    """

    def __init__(self):
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def process(
        self,
        video_path: str,
        preset: VoicePreset,
        output_path: str,
        extra_pitch: int         = 0,
        reverb_mix: float        = -1.0,
        output_volume_db: float  = 0.0,
        on_progress: Optional[Callable[[float, str], None]] = None,
        on_done: Optional[Callable[["ProcessingResult"], None]] = None,
    ) -> ProcessingResult:
        """
        Process a video file.

        Parameters
        ----------
        video_path        : input video (MP4, MOV, AVI, MKV, …)
        preset            : VoicePreset to apply
        output_path       : where to write the processed MP4
        extra_pitch       : additional semitone shift on top of preset
        reverb_mix        : 0.0–1.0 override for reverb wet (-1 = preset default)
        output_volume_db  : final gain adjustment in dB (0 = no change)
        on_progress       : callback(fraction 0–1, status_text)
        on_done           : callback(ProcessingResult) — called even on error
        """
        self._cancelled = False
        result = ProcessingResult()
        t_start = time.time()

        def _progress(frac: float, msg: str):
            if on_progress:
                on_progress(frac, msg)

        try:
            _progress(0.0, "Checking video…")

            # ── 1. Validate input ────────────────────────────────────────
            if not os.path.exists(video_path):
                raise FileNotFoundError(f"Video not found: {video_path}")

            info = get_video_info(video_path)
            if not info.has_audio:
                raise ValueError(
                    "This video has no audio track.\n"
                    "Nothing to change — please add audio to your video first."
                )

            _progress(0.03, "Extracting audio…")
            if self._cancelled:
                raise InterruptedError("Cancelled by user.")

            with tempfile.TemporaryDirectory() as tmpdir:
                raw_wav       = os.path.join(tmpdir, "raw.wav")
                processed_wav = os.path.join(tmpdir, "processed.wav")

                # ── 2. Extract audio ────────────────────────────────────
                extract_audio(video_path, raw_wav,
                              sample_rate=info.audio_sample_rate or 44100)

                _progress(0.12, "Applying voice effect…")
                if self._cancelled:
                    raise InterruptedError("Cancelled.")

                # ── 3. Apply effects (chunked) ──────────────────────────
                self._apply_effects(
                    raw_wav, processed_wav, preset,
                    extra_pitch, reverb_mix, output_volume_db,
                    progress_start=0.12, progress_end=0.88,
                    on_progress=_progress,
                )

                if self._cancelled:
                    raise InterruptedError("Cancelled.")

                _progress(0.90, "Merging audio with video…")

                # ── 4. Mux back ─────────────────────────────────────────
                mux_audio_video(video_path, processed_wav, output_path)

            result.success    = True
            result.output_path = output_path
            result.duration_s  = info.duration_s
            _progress(1.0, "Done!")

        except InterruptedError:
            result.error = "Cancelled."
            _progress(0.0, "Cancelled.")
        except Exception as exc:
            result.error = str(exc)
            _progress(0.0, f"Error: {exc}")

        result.elapsed_s = time.time() - t_start

        if on_done:
            on_done(result)

        return result

    def _apply_effects(
        self,
        input_wav: str,
        output_wav: str,
        preset: VoicePreset,
        extra_pitch: int,
        reverb_mix: float,
        output_volume_db: float,
        progress_start: float,
        progress_end: float,
        on_progress: Callable[[float, str], None],
    ) -> None:
        """
        Read input_wav in chunks, process through pedalboard,
        write to output_wav. Reports progress in [progress_start, progress_end].
        """
        if not PB_IO_OK:
            raise RuntimeError("pedalboard not installed or AudioFile unavailable.")

        board = preset.build_board(extra_pitch=extra_pitch, reverb_mix=reverb_mix)

        from pedalboard import Gain
        # Apply final output gain
        if output_volume_db != 0.0:
            board.append(Gain(gain_db=output_volume_db))

        with AudioFile(input_wav) as reader:
            sr           = reader.samplerate
            total_frames = reader.frames
            channels     = reader.num_channels
            chunk_frames = int(CHUNK_SECONDS * sr)

            with AudioFile(
                output_wav, "w",
                samplerate=sr,
                num_channels=channels,
            ) as writer:
                processed_frames = 0

                while processed_frames < total_frames:
                    if self._cancelled:
                        break

                    to_read = min(chunk_frames, total_frames - processed_frames)
                    chunk   = reader.read(to_read)           # shape: (channels, samples)

                    # Process through effects chain
                    out_chunk = board(chunk, sr, reset=False)

                    # Safety: clip to prevent digital distortion
                    out_chunk = np.clip(out_chunk, -1.0, 1.0)

                    writer.write(out_chunk)

                    processed_frames += to_read
                    frac = processed_frames / total_frames
                    overall = progress_start + frac * (progress_end - progress_start)

                    elapsed_s  = processed_frames / sr
                    total_s    = total_frames / sr
                    remaining_s = max(0, total_s - elapsed_s)
                    eta_str = _format_time(remaining_s)

                    on_progress(overall, f"Processing… {frac*100:.0f}%  ETA {eta_str}")


def _format_time(seconds: float) -> str:
    s = int(seconds)
    if s < 60:
        return f"{s}s"
    m, s = divmod(s, 60)
    return f"{m}m {s:02d}s"


# ---------------------------------------------------------------------------
# Preview: process just the first N seconds
# ---------------------------------------------------------------------------

def make_preview(
    video_path: str,
    preset: VoicePreset,
    preview_seconds: float       = 5.0,
    extra_pitch: int             = 0,
    reverb_mix: float            = -1.0,
    output_volume_db: float      = 0.0,
) -> Optional[np.ndarray]:
    """
    Process the first `preview_seconds` of the video and return
    the audio as a numpy array (shape: channels × samples) for playback.

    Returns None on failure.
    """
    if not PB_IO_OK:
        return None

    try:
        info = get_video_info(video_path)
        if not info.has_audio:
            return None

        with tempfile.TemporaryDirectory() as tmpdir:
            raw_wav = os.path.join(tmpdir, "preview_raw.wav")
            extract_audio(video_path, raw_wav,
                          sample_rate=info.audio_sample_rate or 44100)

            board = preset.build_board(extra_pitch=extra_pitch, reverb_mix=reverb_mix)
            if output_volume_db != 0.0:
                from pedalboard import Gain
                board.append(Gain(gain_db=output_volume_db))

            with AudioFile(raw_wav) as reader:
                sr = reader.samplerate
                frames_to_read = min(
                    int(preview_seconds * sr), reader.frames
                )
                chunk = reader.read(frames_to_read)
                out = board(chunk, sr, reset=True)
                out = np.clip(out, -1.0, 1.0)
                return out

    except Exception as exc:
        print(f"[Preview] error: {exc}")
        return None
