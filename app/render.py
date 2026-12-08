"""Cloud rendering helper: hard-burns captions and records a verifiable output manifest."""
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_srt(path: Path) -> int:
    content = path.read_text(encoding="utf-8-sig").strip()
    if not content:
        raise ValueError("Subtitle file is empty")

    cue_count = sum(1 for line in content.splitlines() if "-->" in line)
    visible_text = [
        line.strip()
        for line in content.splitlines()
        if line.strip() and "-->" not in line and not line.strip().isdigit()
    ]
    if cue_count < 1 or not visible_text:
        raise ValueError("Subtitle file contains no timed, visible caption entries")
    return cue_count


def render_vertical_with_burned_captions(
    video_in: str,
    voiceover: str,
    music: str,
    subtitles_srt: str,
    output_mp4: str,
    music_volume: float = 0.12,
) -> dict:
    inputs = [Path(video_in), Path(voiceover), Path(music), Path(subtitles_srt)]
    for path in inputs:
        if not path.is_file():
            raise FileNotFoundError(str(path))
    if not 0 <= music_volume <= 1:
        raise ValueError("music_volume must be between 0 and 1")
    cue_count = _validate_srt(inputs[3])

    output = Path(output_mp4)
    output.parent.mkdir(parents=True, exist_ok=True)
    subtitle_path = (
        str(inputs[3].resolve())
        .replace("\\\\", "\\\\\\\\")
        .replace(":", "\\\\:")
        .replace("'", "\\\\'")
    )
    filter_complex = (
        "[1:a]volume=1.0[voice];"
        f"[2:a]volume={music_volume}[music];"
        "[voice][music]amix=inputs=2:duration=first:dropout_transition=2[aout]"
    )
    video_filter = (
        "scale=1080:1920:force_original_aspect_ratio=increase,"
        f"crop=1080:1920,subtitles='{subtitle_path}':"
        "force_style='FontName=DejaVu Sans,FontSize=18,Outline=2,Shadow=1,Alignment=2,MarginV=130'"
    )
    command = [
        "ffmpeg", "-y", "-i", str(inputs[0]), "-i", str(inputs[1]), "-i", str(inputs[2]),
        "-filter_complex", filter_complex,
        "-vf", video_filter,
        "-map", "0:v:0", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
        "-shortest", "-movflags", "+faststart", str(output),
    ]
    completed = subprocess.run(command, check=True, capture_output=True, text=True)
    if not output.is_file() or output.stat().st_size == 0:
        raise RuntimeError("FFmpeg exited without producing an MP4")

    manifest = {
        "rendered_at": datetime.now(timezone.utc).isoformat(),
        "subtitle_filter_applied": True,
        "subtitle_cue_count": cue_count,
        "caption_burn_in": True,
        "captions_present": True,
        "subtitle_sha256": sha256_file(inputs[3]),
        "output_sha256": sha256_file(output),
        "ffmpeg_return_code": completed.returncode,
        "render_filter": "scale+crop + libass subtitles filter + voice/music mix",
    }
    manifest_path = output.with_suffix(".render.json")
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
