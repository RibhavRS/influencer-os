import hashlib
import json
import subprocess
from pathlib import Path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def probe_video(path: str) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


def quality_check(path: str, min_seconds: float = 5, max_seconds: float = 35) -> dict:
    file_path = Path(path)
    if not file_path.is_file() or file_path.stat().st_size == 0:
        return {"passed": False, "reason": "Final video file missing or empty"}

    manifest_path = file_path.with_suffix(".render.json")
    if not manifest_path.is_file():
        return {"passed": False, "reason": "Caption render manifest is missing"}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"passed": False, "reason": "Caption render manifest is unreadable"}

    if manifest.get("caption_burn_in") is not True or manifest.get("captions_present") is not True:
        return {"passed": False, "reason": "Burned-in captions were not confirmed by the render worker"}
    actual_hash = _sha256(file_path)
    if manifest.get("output_sha256") != actual_hash:
        return {"passed": False, "reason": "Render manifest does not match this exact output video"}

    data = probe_video(path)
    streams = data.get("streams", [])
    video = next((item for item in streams if item.get("codec_type") == "video"), None)
    audio = next((item for item in streams if item.get("codec_type") == "audio"), None)
    if video is None:
        return {"passed": False, "reason": "No video stream"}

    duration = float(data.get("format", {}).get("duration", 0))
    if not min_seconds <= duration <= max_seconds:
        return {"passed": False, "reason": f"Duration out of range: {duration:.2f}s"}

    width, height = int(video.get("width", 0)), int(video.get("height", 0))
    if height <= width:
        return {"passed": False, "reason": "Video is not portrait"}
    if audio is None:
        return {"passed": False, "reason": "Audio stream missing"}

    return {
        "passed": True,
        "duration": duration,
        "width": width,
        "height": height,
        "audio": True,
        "captions_burned_in": True,
        "render_manifest": str(manifest_path),
        "music_licence_record_required": True,
    }
