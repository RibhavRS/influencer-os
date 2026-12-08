"""Build an inexpensive three-scene vertical base video from one generated clip.

Scene 1 is the original five-second AI-generated clip. Scenes 2 and 3 are
still-motion clips made from distinct frames of that same source, so the
system never submits extra paid video generations for those scenes.
"""
from __future__ import annotations

import subprocess
from pathlib import Path


def _run(command: list[str]) -> None:
    subprocess.run(command, check=True, capture_output=True, text=True)


def build_three_scene_vertical_base(
    source_video: str,
    output_video: str,
    clip_duration_seconds: int = 5,
    width: int = 1080,
    height: int = 1920,
    fps: int = 24,
) -> str:
    source = Path(source_video)
    output = Path(output_video)
    if not source.is_file() or source.stat().st_size == 0:
        raise FileNotFoundError(str(source))
    if clip_duration_seconds != 5:
        raise ValueError("Phase 1 budget policy uses exactly one 5-second generated video scene.")
    if width != 1080 or height != 1920 or fps != 24:
        raise ValueError("Phase 1 output base must be 1080x1920 at 24 fps.")

    work = output.parent / f"{output.stem}_scenes"
    work.mkdir(parents=True, exist_ok=True)
    generated_scene = work / "scene01.mp4"
    frame_a = work / "scene02.jpg"
    frame_b = work / "scene03.jpg"
    still_a = work / "scene02.mp4"
    still_b = work / "scene03.mp4"
    concat_list = work / "concat.txt"

    _run([
        "ffmpeg", "-y", "-i", str(source),
        "-vf", f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},fps={fps},setsar=1,format=yuv420p",
        "-t", str(clip_duration_seconds), "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
        "-movflags", "+faststart", str(generated_scene),
    ])
    _run([
        "ffmpeg", "-y", "-ss", "1.2", "-i", str(generated_scene),
        "-frames:v", "1", "-q:v", "2", str(frame_a),
    ])
    _run([
        "ffmpeg", "-y", "-ss", "3.6", "-i", str(generated_scene),
        "-frames:v", "1", "-q:v", "2", str(frame_b),
    ])

    base_filter = (
        f"zoompan=z='min(zoom+0.0012,1.08)':"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={clip_duration_seconds * fps}:s={width}x{height}:fps={fps},"
        "setsar=1,format=yuv420p"
    )
    reverse_filter = (
        f"zoompan=z='max(1.08-on*0.00065,1.0)':"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={clip_duration_seconds * fps}:s={width}x{height}:fps={fps},"
        "setsar=1,format=yuv420p"
    )
    for still, target, filter_value in (
        (frame_a, still_a, base_filter),
        (frame_b, still_b, reverse_filter),
    ):
        _run([
            "ffmpeg", "-y", "-loop", "1", "-framerate", str(fps), "-i", str(still),
            "-vf", filter_value, "-frames:v", str(clip_duration_seconds * fps),
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-pix_fmt", "yuv420p", str(target),
        ])

    concat_list.write_text(
        "\n".join(
            f"file '{path.as_posix()}'"
            for path in (generated_scene, still_a, still_b)
        ) + "\n",
        encoding="utf-8",
    )
    _run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list),
        "-c", "copy", "-movflags", "+faststart", str(output),
    ])
    if not output.is_file() or output.stat().st_size == 0:
        raise RuntimeError("Scene assembler did not create a base video.")
    return str(output)
