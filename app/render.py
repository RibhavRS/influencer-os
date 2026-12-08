"""Render helpers for vertical social video; captions are burned into the video frames."""
import hashlib
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path


SRT_CUE_RE = re.compile(
    r"\d{2}:\d{2}:\d{2},\d{3}\s+-->\s+\d{2}:\d{2}:\d{2},\d{3}"
)


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def render_vertical_with_burned_captions(
    video_in: str,
    voiceover: str,
    music: str,
    subtitles_srt: str,
    output_mp4: str,
    music_volume: float = 0.12,
) -> str:
    for path in (video_in, voiceover, music, subtitles_srt):
        if not Path(path).is_file():
            raise FileNotFoundError(path)
    if not 0 <= music_volume <= 1:
        raise ValueError("music_volume must be between 0 and 1")

    subtitle_text = Path(subtitles_srt).read_text(encoding="utf-8-sig").strip()
    cue_count = len(SRT_CUE_RE.findall(subtitle_text))
    if cue_count < 1:
        raise ValueError("Subtitle file must contain at least one valid SRT cue")

    output_path = Path(output_mp4)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    subtitle_path = str(Path(subtitles_srt).resolve()).replace(":", r"\:")
    filter_complex = (
        "[1:a]volume=1.0[voice];"
        f"[2:a]volume={music_volume}[music];"
        "[voice][music]amix=inputs=2:duration=first:dropout_transition=2[aout]"
    )
    command = [
        "ffmpeg", "-y", "-i", video_in, "-i", voiceover, "-i", music,
        "-filter_complex", filter_complex,
        "-vf", f"subtitles='{subtitle_path}':force_style='FontName=DejaVu Sans,FontSize=18,Outline=2,Shadow=1,Alignment=2,MarginV=130'",
        "-map", "0:v:0", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", str(output_path),
    ]
    subprocess.run(command, check=True, capture_output=True, text=True)

    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError("FFmpeg completed without producing a non-empty output file")

    manifest_path = output_path.with_suffix(".render.json")
    manifest = {
        "rendered_at": datetime.now(timezone.utc).isoformat(),
        "output_file": output_path.name,
        "output_sha256": sha256_file(output_path),
        "subtitle_filter_applied": True,
        "subtitle_cue_count": cue_count,
        "subtitle_file_sha256": sha256_file(subtitles_srt),
        "audio_mix": {"voiceover": True, "music": True, "music_volume": music_volume},
        "render_command": "ffmpeg subtitles filter + voice/music amix",
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return str(manifest_path)
