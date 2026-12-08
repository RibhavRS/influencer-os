"""Cloud rendering helper. Captions are burned into pixels, not uploaded as sidecar-only subtitles."""
import subprocess
from pathlib import Path


def render_vertical_with_burned_captions(
    video_in: str,
    voiceover: str,
    music: str,
    subtitles_srt: str,
    output_mp4: str,
    music_volume: float = 0.12,
) -> None:
    for path in (video_in, voiceover, music, subtitles_srt):
        if not Path(path).exists():
            raise FileNotFoundError(path)
    if not 0 <= music_volume <= 1:
        raise ValueError("music_volume must be between 0 and 1")

    subtitle_path = str(Path(subtitles_srt).resolve()).replace(":", "\\:")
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
        "-movflags", "+faststart", output_mp4,
    ]
    subprocess.run(command, check=True, capture_output=True, text=True)
