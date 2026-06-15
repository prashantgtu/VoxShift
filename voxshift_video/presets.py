"""
Voice Presets
=============
Same high-quality DSP chains as the real-time version,
but tuned for offline batch processing where quality > latency.

Works perfectly with Hindi speech — effects are language-agnostic.
"""

from __future__ import annotations

from typing import Callable, List

try:
    from pedalboard import (
        Pedalboard, Gain, PitchShift, Reverb,
        Chorus, Distortion, Compressor, Delay, LadderFilter,
        HighpassFilter, LowpassFilter,
    )
    PB_OK = True
except ImportError:
    PB_OK = False


class VoicePreset:
    def __init__(
        self,
        id_: str,
        name: str,
        icon: str,
        description: str,
        color: str,
        factory: Callable[[], list],
        default_pitch_offset: int = 0,
        name_hi: str = "",
    ):
        self.id          = id_
        self.name        = name
        self.icon        = icon
        self.description = description
        self.color       = color
        self._factory    = factory
        self.default_pitch_offset = default_pitch_offset   # for the UI pitch slider default
        self.name_hi     = name_hi   # Hindi display name (optional)

    def build_board(self, extra_pitch: int = 0, reverb_mix: float = -1.0) -> "Pedalboard":
        """
        Build a fresh Pedalboard for this preset.

        Parameters
        ----------
        extra_pitch  : additional semitones on top of the preset's own shift
        reverb_mix   : 0.0–1.0 override for reverb wet level (-1 = use preset default)
        """
        if not PB_OK:
            raise RuntimeError("pedalboard not installed.")
        plugins = self._factory()

        # Apply extra pitch shift on top of preset
        if extra_pitch != 0:
            # Find existing PitchShift and adjust, or prepend one
            found = False
            for p in plugins:
                if isinstance(p, PitchShift):
                    p.semitones += extra_pitch
                    found = True
                    break
            if not found:
                plugins.insert(0, PitchShift(semitones=extra_pitch))

        # Override reverb wet level if requested
        if reverb_mix >= 0.0:
            for p in plugins:
                if isinstance(p, Reverb):
                    p.wet_level = float(reverb_mix)
                    p.dry_level = 1.0 - float(reverb_mix)

        return Pedalboard(plugins)


# ---------------------------------------------------------------------------
# Preset definitions
# ---------------------------------------------------------------------------

def _make_presets() -> List[VoicePreset]:
    if not PB_OK:
        return []

    return [
        # ── Original (passthrough) ────────────────────────────────────────
        VoicePreset(
            id_="original",
            name="Original",
            name_hi="मूल आवाज़",
            icon="🎙️",
            description="No changes — original voice preserved",
            color="#4CAF50",
            factory=lambda: [Gain(gain_db=0)],
        ),

        # ── Deep Male ────────────────────────────────────────────────────
        VoicePreset(
            id_="deep_male",
            name="Deep Male",
            name_hi="भारी आवाज़",
            icon="🎭",
            description="4 semitones lower · warm compression · added presence\n"
                        "Great for: educational videos, commentary",
            color="#1565C0",
            default_pitch_offset=-4,
            factory=lambda: [
                PitchShift(semitones=-4),
                Compressor(threshold_db=-18, ratio=4.0, attack_ms=8, release_ms=120),
                Gain(gain_db=2),
            ],
        ),

        # ── Soft Male ────────────────────────────────────────────────────
        VoicePreset(
            id_="soft_male",
            name="Soft Male",
            name_hi="नरम आवाज़",
            icon="🎤",
            description="2 semitones lower · gentle compression · warm reverb\n"
                        "Great for: vlogs, storytelling, narration",
            color="#0288D1",
            default_pitch_offset=-2,
            factory=lambda: [
                PitchShift(semitones=-2),
                Compressor(threshold_db=-24, ratio=2.5, attack_ms=6, release_ms=150),
                Reverb(room_size=0.15, damping=0.7, wet_level=0.12, dry_level=0.88),
                Gain(gain_db=1),
            ],
        ),

        # ── Female ────────────────────────────────────────────────────────
        VoicePreset(
            id_="female",
            name="Female",
            name_hi="महिला आवाज़",
            icon="👩",
            description="4 semitones higher · bright compression · subtle shimmer\n"
                        "Great for: character voices, skits",
            color="#E91E63",
            default_pitch_offset=4,
            factory=lambda: [
                PitchShift(semitones=4),
                Compressor(threshold_db=-20, ratio=3.0, attack_ms=5, release_ms=110),
                Chorus(rate_hz=0.7, depth=0.09, centre_delay_ms=7, feedback=0.0, mix=0.18),
                Gain(gain_db=2),
            ],
        ),

        # ── Robot ─────────────────────────────────────────────────────────
        VoicePreset(
            id_="robot",
            name="Robot",
            name_hi="रोबोट आवाज़",
            icon="🤖",
            description="Heavy distortion + metallic chorus + brick-wall limiter\n"
                        "Great for: sci-fi content, funny videos",
            color="#FF5722",
            factory=lambda: [
                Compressor(threshold_db=-3, ratio=20.0, attack_ms=1, release_ms=5),
                Distortion(drive_db=28),
                Chorus(rate_hz=14, depth=1.0, centre_delay_ms=1.5, feedback=0.75, mix=0.9),
                Gain(gain_db=-12),
            ],
        ),

        # ── Anime / Kawaii ────────────────────────────────────────────────
        VoicePreset(
            id_="anime",
            name="Anime / Kawaii",
            name_hi="एनिमे / क्यूट आवाज़",
            icon="🌸",
            description="7 semitones higher · dreamy chorus · sparkling reverb\n"
                        "Great for: anime-style, cute content",
            color="#9C27B0",
            default_pitch_offset=7,
            factory=lambda: [
                PitchShift(semitones=7),
                Chorus(rate_hz=1.8, depth=0.18, centre_delay_ms=8, feedback=0.12, mix=0.28),
                Reverb(room_size=0.08, wet_level=0.14, dry_level=0.86),
                Gain(gain_db=3),
            ],
        ),

        # ── Radio / Telephone ─────────────────────────────────────────────
        VoicePreset(
            id_="radio",
            name="Radio / Phone",
            name_hi="रेडियो / फ़ोन आवाज़",
            icon="📻",
            description="Bandpass filter + mild distortion = retro telephone / radio\n"
                        "Great for: throwback content, dramatic scenes",
            color="#795548",
            factory=lambda: [
                LadderFilter(
                    mode=LadderFilter.Mode.BPF12,
                    cutoff_hz=1800,
                    resonance=0.3,
                    drive=1.5,
                ),
                Distortion(drive_db=12),
                Compressor(threshold_db=-10, ratio=6.0, attack_ms=3, release_ms=60),
                Gain(gain_db=4),
            ],
        ),

        # ── Villain / Dark ────────────────────────────────────────────────
        VoicePreset(
            id_="villain",
            name="Villain / Dark",
            name_hi="खलनायक आवाज़",
            icon="😈",
            description="6 semitones lower · wide reverb · menacing depth\n"
                        "Great for: dramatic intros, horror content",
            color="#B71C1C",
            default_pitch_offset=-6,
            factory=lambda: [
                PitchShift(semitones=-6),
                Compressor(threshold_db=-15, ratio=5.0, attack_ms=12, release_ms=200),
                Reverb(room_size=0.7, damping=0.3, wet_level=0.35, dry_level=0.65, width=1.0),
                Gain(gain_db=2),
            ],
        ),

        # ── News Anchor ───────────────────────────────────────────────────
        VoicePreset(
            id_="news_anchor",
            name="News Anchor",
            name_hi="न्यूज़ एंकर आवाज़",
            icon="📰",
            description="De-rumbled · crisp & confident · broadcast-style presence\n"
                        "Great for: news-style videos, vlogs, podcasts",
            color="#37474F",
            default_pitch_offset=-1,
            factory=lambda: [
                HighpassFilter(cutoff_frequency_hz=90),
                PitchShift(semitones=-1),
                Compressor(threshold_db=-20, ratio=3.5, attack_ms=5, release_ms=90),
                Gain(gain_db=3),
            ],
        ),

        # ── Whisper / ASMR ────────────────────────────────────────────────
        VoicePreset(
            id_="whisper",
            name="Whisper / ASMR",
            name_hi="कोमल / ASMR आवाज़",
            icon="🤫",
            description="Soft, intimate, close-up tone · gentle warmth\n"
                        "Great for: ASMR, calm narration, bedtime stories",
            color="#607D8B",
            factory=lambda: [
                LowpassFilter(cutoff_frequency_hz=9000),
                Compressor(threshold_db=-30, ratio=2.0, attack_ms=10, release_ms=200),
                Reverb(room_size=0.05, damping=0.8, wet_level=0.08, dry_level=0.92),
                Gain(gain_db=-2),
            ],
        ),
    ]


ALL_PRESETS: List[VoicePreset] = _make_presets()
PRESET_MAP: dict = {p.id: p for p in ALL_PRESETS}


def get_preset(preset_id: str) -> VoicePreset:
    return PRESET_MAP.get(preset_id, ALL_PRESETS[0])
