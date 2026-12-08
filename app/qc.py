import json
import subprocess
from pathlib import Path

def probe_video(path: str) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path],
        capture_output=True, text=True, check=True,
    )
    return json.loads(result.stdout)

def quality_check(path: str, min_seconds: float = 5, max_seconds: float = 35) -> dict:
    file_path = Path(path)
    if not file_path.exists() or file_path.stat().st_size == 0:
        return {"passed": False, "reason": "Final video file missing or empty"}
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
        "passed": True, "duration": duration, "width": width, "height": height,
        "audio": True, "caption_render_proof_required": True,
        "music_licence_record_required": True,
    }
