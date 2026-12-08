"""Cloud rendering helpers: 3-shot vertical edit, burned captions and QC receipts."""
import hashlib
import json
import subprocess
import tempfile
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
    cue_count = sum(1 for line in content.splitlines() if "-->" in line)
    visible_text = [
        line.strip()
        for line in content.splitlines()
        if line.strip() and "-->" not in line and not line.strip().isdigit()
    ]
    if cue_count < 1 or not visible_text:
        raise ValueError("Subtitle file must contain at least one valid SRT cue")
    return cue_count


def _run_ffmpeg(command: list[str], expected_output: Path) -> None:
    subprocess.run(command, check=True, capture_output=True, text=True)
    if not expected_output.is_file() or expected_output.stat().st_size == 0:
        raise RuntimeError(f"FFmpeg did not create expected output: {expected_output.name}")


def render_vertical_with_burned_captions(
    video_in: str,
    voiceover: str,
    music: str,
    subtitles_srt: str,
    output_mp4: str,
    music_volume: float = 0.12,
    target_duration_seconds: float | None = None,
) -> str:
    inputs = [Path(video_in), Path(voiceover), Path(music), Path(subtitles_srt)]
    for path in inputs:
        if not path.is_file():
            raise FileNotFoundError(str(path))
    if not 0 <= music_volume <= 1:
        raise ValueError("music_volume must be between 0 and 1")
    if target_duration_seconds is not None and not 5 <= target_duration_seconds <= 30:
        raise ValueError("Target render duration must be between 5 and 30 seconds")
    cue_count = _validate_srt(inputs[3])

    output = Path(output_mp4)
    output.parent.mkdir(parents=True, exist_ok=True)
    subtitle_path = (
        str(inputs[3].resolve())
        .replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
    )
    video_filter = (
        "scale=1080:1920:force_original_aspect_ratio=increase,"
        f"crop=1080:1920,subtitles='{subtitle_path}':"
        "force_style='FontName=DejaVu Sans,FontSize=18,Outline=2,Shadow=1,Alignment=2,MarginV=130'"
    )

    # The voiceover is padded to the final timeline; the selected licensed
    # instrumental is looped and ducked under it. We never use platform-only
    # music catalog audio in a cross-posted master.
    if target_duration_seconds is not None:
        duration = float(target_duration_seconds)
        filter_complex = (
            f"[1:a]apad=pad_dur={duration},atrim=0:{duration},volume=1.0[voice];"
            f"[2:a]atrim=0:{duration},volume={music_volume}[music];"
            "[voice][music]amix=inputs=2:duration=first:dropout_transition=2[aout]"
        )
        input_args = [
            "-i", str(inputs[0]),
            "-i", str(inputs[1]),
            "-stream_loop", "-1", "-i", str(inputs[2]),
        ]
    else:
        filter_complex = (
            "[1:a]volume=1.0[voice];"
            f"[2:a]volume={music_volume}[music];"
            "[voice][music]amix=inputs=2:duration=first:dropout_transition=2[aout]"
        )
        input_args = ["-i", str(inputs[0]), "-i", str(inputs[1]), "-i", str(inputs[2])]

    command = [
        "ffmpeg", "-y",
        *input_args,
        "-filter_complex", filter_complex,
        "-vf", video_filter,
        "-map", "0:v:0", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
    ]
    if target_duration_seconds is not None:
        command.extend(["-t", str(target_duration_seconds)])
    command.extend(["-shortest", "-movflags", "+faststart", str(output)])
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
        "ffmpeg_return_code": getattr(completed, "returncode", 0),
        "target_duration_seconds": target_duration_seconds,
        "render_filter": "scale+crop + libass subtitle burn-in + voice/music mix",
    }
    manifest_path = output.with_suffix(".render.json")
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return str(manifest_path)


def render_vertical_short_from_one_generated_scene(
    generated_scene_mp4: str,
    voiceover_wav: str,
    music_file: str,
    subtitles_srt: str,
    output_mp4: str,
    target_duration_seconds: int = 15,
    music_volume: float = 0.12,
) -> str:
    """Build a three-shot edit from one paid image-to-video scene.

    The generated 5-second shot is followed by two distinct motion treatments
    made from still frames extracted from that same generated clip. This keeps
    the first daily workflow within the one-scene video-generation budget. It
    is an interim shot strategy until the private Aanya still-image library is
    populated with additional approved assets.
    """
    source = Path(generated_scene_mp4)
    voice = Path(voiceover_wav)
    music = Path(music_file)
    captions = Path(subtitles_srt)
    output = Path(output_mp4)
    for path in (source, voice, music, captions):
        if not path.is_file():
            raise FileNotFoundError(str(path))
    if target_duration_seconds != 15:
        raise ValueError("Phase 1 uses a 15-second three-shot edit.")
    cue_count = _validate_srt(captions)

    with tempfile.TemporaryDirectory(prefix="influenceros-render-") as temp_dir:
        work = Path(temp_dir)
        clip_a = work / "scene-a.mp4"
        frame_b = work / "scene-b.jpg"
        frame_c = work / "scene-c.jpg"
        clip_b = work / "scene-b.mp4"
        clip_c = work / "scene-c.mp4"
        concat_list = work / "scenes.txt"
        joined = work / "joined-15s.mp4"

        normalize = (
            "scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,fps=25,format=yuv420p"
        )
        _run_ffmpeg([
            "ffmpeg", "-y", "-i", str(source), "-t", "5",
            "-vf", normalize, "-an", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "21", "-pix_fmt", "yuv420p", str(clip_a),
        ], clip_a)

        _run_ffmpeg([
            "ffmpeg", "-y", "-ss", "1.2", "-i", str(source),
            "-frames:v", "1", "-q:v", "2", str(frame_b),
        ], frame_b)
        _run_ffmpeg([
            "ffmpeg", "-y", "-ss", "3.8", "-i", str(source),
            "-frames:v", "1", "-q:v", "2", str(frame_c),
        ], frame_c)

        still_filter_b = (
            "scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,"
            "zoompan=z='min(1.0+0.0008*on,1.10)':"
            "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            "d=125:s=1080x1920:fps=25,format=yuv420p"
        )
        still_filter_c = (
            "scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,"
            "zoompan=z='max(1.10-0.0008*on,1.0)':"
            "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            "d=125:s=1080x1920:fps=25,format=yuv420p"
        )
        _run_ffmpeg([
            "ffmpeg", "-y", "-loop", "1", "-i", str(frame_b), "-t", "5",
            "-vf", still_filter_b, "-an", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "21", "-pix_fmt", "yuv420p", str(clip_b),
        ], clip_b)
        _run_ffmpeg([
            "ffmpeg", "-y", "-loop", "1", "-i", str(frame_c), "-t", "5",
            "-vf", still_filter_c, "-an", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "21", "-pix_fmt", "yuv420p", str(clip_c),
        ], clip_c)

        concat_list.write_text(
            "\n".join(
                f"file '{path.as_posix()}'" for path in (clip_a, clip_b, clip_c)
            ) + "\n",
            encoding="utf-8",
        )
        _run_ffmpeg([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-pix_fmt", "yuv420p", str(joined),
        ], joined)

        manifest_path = render_vertical_with_burned_captions(
            str(joined),
            str(voice),
            str(music),
            str(captions),
            str(output),
            music_volume=music_volume,
            target_duration_seconds=15,
        )
        manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
        manifest.update({
            "scene_count": 3,
            "scene_strategy": "one-generated-clip plus two extracted-frame motion shots",
            "source_generated_scene_sha256": sha256_file(source),
            "subtitle_cue_count": cue_count,
            "target_duration_seconds": 15,
        })
        Path(manifest_path).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return manifest_path
