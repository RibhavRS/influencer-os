import json
import subprocess
from pathlib import Path

from app.render import sha256_file


def probe_video(path: str) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


def quality_check(
    path: str,
    min_seconds: float = 5,
    max_seconds: float = 35,
    render_manifest_path: str | None = None,
) -> dict:
    file_path = Path(path)
    if not file_path.is_file() or file_path.stat().st_size == 0:
        return {"passed": False, "reason": "Final video file missing or empty"}

    manifest_file = Path(render_manifest_path) if render_manifest_path else file_path.with_suffix(".render.json")
    if not manifest_file.is_file():
        return {"passed": False, "reason": "Caption render receipt is missing"}
    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"passed": False, "reason": "Caption render receipt is unreadable"}

    if manifest.get("subtitle_filter_applied") is not True or int(manifest.get("subtitle_cue_count", 0)) < 1:
        return {"passed": False, "reason": "Caption burn-in was not recorded"}
    if manifest.get("output_sha256") != sha256_file(file_path):
        return {"passed": False, "reason": "Caption render receipt does not match this output video"}

    data = probe_video(path)
    streams = data.get("streams", [])
    video = next((item for item in streams if item.get("codec_type") == "video"), None)
    audio = next((item for item in streams if item.get("codec_type") == "audio"), None)
    if not video:
        return {"passed": False, "reason": "No video stream"}

    duration = float(data.get("format", {}).get("duration", 0))
    if not min_seconds <= duration <= max_seconds:
        return {"passed": False, "reason": f"Duration out of range: {duration:.2f}s"}

    width, height = int(video.get("width", 0)), int(video.get("height", 0))
    if height <= width:
        return {"passed": False, "reason": "Video is not portrait"}
    if not audio:
        return {"passed": False, "reason": "Audio stream missing"}

    return {
        "passed": True,
        "duration": duration,
        "width": width,
        "height": height,
        "audio": True,
        "captions": {
            "burned_in_render_receipt": True,
            "cue_count": int(manifest["subtitle_cue_count"]),
        },
        "music_licence_record_required": True,
    }
