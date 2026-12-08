"""Create phrase-level SRT captions from separately synthesized voiceover segments.

Each segment is rendered independently. Its actual WAV duration determines the
caption cue timing, avoiding guessed word-level timestamps from a TTS model.
"""
from __future__ import annotations

from pathlib import Path


def _timestamp(seconds: float) -> str:
    milliseconds = max(0, round(seconds * 1000))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    whole_seconds, ms = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{whole_seconds:02d},{ms:03d}"


def _wrap_caption(text: str, max_chars: int = 34) -> str:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    # Keep cues readable: up to two lines. A long phrase is split by the script
    # writer before this point; the hard guard prevents a tiny unreadable font.
    if len(lines) > 2:
        raise ValueError("Caption segment is too long; split the spoken phrase into shorter segments.")
    return "\n".join(lines)


def build_srt(segments: list[str], durations: list[float], gap_seconds: float = 0.08) -> str:
    if not segments or len(segments) != len(durations):
        raise ValueError("Caption segments and audio durations must have matching non-empty lengths.")
    if gap_seconds < 0:
        raise ValueError("gap_seconds cannot be negative.")

    cues = []
    cursor = 0.0
    for index, (text, duration) in enumerate(zip(segments, durations), start=1):
        if not text.strip() or duration <= 0:
            raise ValueError("Each caption must contain text and a positive audio duration.")
        start = cursor
        end = start + duration
        cues.append(
            f"{index}\n{_timestamp(start)} --> {_timestamp(end)}\n{_wrap_caption(text.strip())}"
        )
        cursor = end + gap_seconds
    return "\n\n".join(cues) + "\n"


def write_srt(path: str | Path, segments: list[str], durations: list[float], gap_seconds: float = 0.08) -> str:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(build_srt(segments, durations, gap_seconds), encoding="utf-8")
    return str(target)
