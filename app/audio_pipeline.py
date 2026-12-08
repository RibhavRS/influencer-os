"""Voiceover audio assembly and duration-accurate subtitle generation."""
from __future__ import annotations

import io
import wave
from typing import Sequence

from app.captions import build_srt


def wav_duration_seconds(data: bytes) -> float:
    if not data:
        raise ValueError("WAV segment is empty.")
    with wave.open(io.BytesIO(data), "rb") as stream:
        if stream.getcomptype() != "NONE":
            raise ValueError("Compressed WAV segments are not supported.")
        frames = stream.getnframes()
        rate = stream.getframerate()
        if rate <= 0 or frames <= 0:
            raise ValueError("WAV segment has no audio frames.")
        return frames / rate


def assemble_phrase_voiceover(
    phrases: Sequence[str],
    wav_segments: Sequence[bytes],
    gap_ms: int = 80,
) -> tuple[bytes, str, list[float]]:
    """Join individually narrated phrases and create SRT cues from real WAV durations.

    TTS is requested phrase-by-phrase, so every subtitle can use the exact duration
    of its corresponding synthesized phrase instead of an estimated reading speed.
    """
    if not phrases or len(phrases) != len(wav_segments):
        raise ValueError("Provide matching, non-empty phrase and WAV segment arrays.")
    if gap_ms < 0 or gap_ms > 500:
        raise ValueError("gap_ms must be between 0 and 500.")

    decoded = []
    reference_params = None
    durations: list[float] = []
    for phrase, payload in zip(phrases, wav_segments):
        if not isinstance(phrase, str) or not phrase.strip():
            raise ValueError("Voiceover phrases must be non-empty strings.")
        if not payload:
            raise ValueError("TTS returned an empty WAV segment.")
        with wave.open(io.BytesIO(payload), "rb") as stream:
            params = (
                stream.getnchannels(),
                stream.getsampwidth(),
                stream.getframerate(),
                stream.getcomptype(),
            )
            if stream.getcomptype() != "NONE":
                raise ValueError("Compressed WAV segments are not supported.")
            if reference_params is None:
                reference_params = params
            elif params != reference_params:
                raise ValueError("TTS WAV segments must have matching audio format parameters.")
            frames = stream.readframes(stream.getnframes())
            rate = stream.getframerate()
            if rate <= 0 or not frames:
                raise ValueError("TTS WAV segment has no valid PCM frames.")
            decoded.append(frames)
            durations.append(len(frames) / (rate * stream.getnchannels() * stream.getsampwidth()))

    assert reference_params is not None
    channels, sample_width, sample_rate, _ = reference_params
    silence_frames = round(sample_rate * gap_ms / 1000)
    silence = b"\x00" * silence_frames * channels * sample_width

    output = io.BytesIO()
    with wave.open(output, "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(sample_width)
        writer.setframerate(sample_rate)
        for index, frames in enumerate(decoded):
            writer.writeframesraw(frames)
            if index < len(decoded) - 1 and silence:
                writer.writeframesraw(silence)

    srt = build_srt(list(phrases), durations, gap_seconds=gap_ms / 1000)
    return output.getvalue(), srt, durations
