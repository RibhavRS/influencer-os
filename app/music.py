"""Original procedural instrumental bed for cross-platform creator videos.

This module synthesizes every sample directly from oscillators. It does not
load recordings, loops, MIDI packs, melodies or samples from third parties.
The generated WAV and its provenance metadata are stored with the final job.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import wave
from datetime import datetime, timezone


SAMPLE_RATE = 24000
CHORDS = (
    (130.81, 164.81, 196.00, 246.94),  # Cmaj7
    (110.00, 130.81, 164.81, 196.00),  # Am7
    (87.31, 110.00, 130.81, 164.81),   # Fmaj7
    (98.00, 146.83, 174.61, 220.00),   # G6
)


def generate_original_ambient_bed(duration_seconds: int = 15) -> tuple[bytes, dict]:
    """Return a soft, original ambient instrumental WAV plus its provenance.

    This is original oscillator synthesis. It deliberately avoids samples,
    third-party recordings, soundfonts and referenced songs.
    """
    if not 5 <= duration_seconds <= 30:
        raise ValueError("Music duration must be between 5 and 30 seconds.")

    frame_count = SAMPLE_RATE * duration_seconds
    output = io.BytesIO()
    digest = hashlib.sha256()

    with wave.open(output, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)

        chunk_frames = 2400
        for chunk_start in range(0, frame_count, chunk_frames):
            chunk_end = min(frame_count, chunk_start + chunk_frames)
            pcm = bytearray()
            for frame in range(chunk_start, chunk_end):
                t = frame / SAMPLE_RATE
                chord_index = min(3, int(t / max(1, duration_seconds / 4)))
                chord = CHORDS[chord_index]
                beat_phase = (t % 2.0) / 2.0
                fade_in = min(1.0, t / 1.2)
                fade_out = min(1.0, (duration_seconds - t) / 1.6)
                envelope = max(0.0, min(fade_in, fade_out))

                # Low-amplitude warm chord pad with a slow, rounded pulse.
                pad = 0.0
                for index, frequency in enumerate(chord):
                    phase = 0.035 * index
                    fundamental = math.sin(2.0 * math.pi * frequency * t + phase)
                    soft_harmonic = 0.22 * math.sin(
                        2.0 * math.pi * frequency * 2.0 * t + phase
                    )
                    pad += (fundamental + soft_harmonic) * (0.045 / (index + 1))
                pulse = 0.88 + 0.12 * math.sin(2.0 * math.pi * 0.25 * t)

                # Sparse bell-like pluck, synthesized from sine partials.
                note_index = int(t * 0.8) % 4
                pluck_frequency = chord[note_index] * 4.0
                pluck_age = (t * 0.8) % 1.0
                pluck_envelope = math.exp(-5.5 * pluck_age)
                pluck = (
                    math.sin(2.0 * math.pi * pluck_frequency * t)
                    + 0.2 * math.sin(2.0 * math.pi * pluck_frequency * 2.0 * t)
                ) * 0.025 * pluck_envelope

                sample = max(-0.72, min(0.72, (pad * pulse + pluck) * envelope))
                value = int(sample * 32767)
                # Very small stereo decorrelation, no added sample source.
                left = value
                right = int(value * (0.985 + 0.015 * math.sin(2.0 * math.pi * 0.07 * t)))
                pcm.extend(left.to_bytes(2, "little", signed=True))
                pcm.extend(right.to_bytes(2, "little", signed=True))
            wav.writeframesraw(pcm)
            digest.update(pcm)

    wav_bytes = output.getvalue()
    fingerprint = hashlib.sha256(wav_bytes).hexdigest()
    provenance = {
        "track_id": f"original-ambient-v1-{fingerprint[:12]}",
        "title": "Aanya — Soft Ambient Original",
        "origin": "InfluencerOS procedural oscillator synthesis",
        "generator_version": "procedural-ambient-v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": duration_seconds,
        "sample_rate": SAMPLE_RATE,
        "channels": 2,
        "mime_type": "audio/wav",
        "sha256": fingerprint,
        "third_party_recordings": False,
        "third_party_samples": False,
        "third_party_melody_or_soundfont": False,
        "permitted_platforms": ["instagram", "youtube"],
        "commercial_use_allowed": True,
        "attribution_required": False,
        "provenance_note": (
            "All audio samples are synthesized by the InfluencerOS source code; "
            "no third-party audio recordings, loops or soundfonts are included."
        ),
    }
    return wav_bytes, provenance
