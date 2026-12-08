import json
from pathlib import Path

from app import qc
from app.render import sha256_file


def test_qc_requires_caption_receipt(tmp_path):
    video = tmp_path / "final.mp4"
    video.write_bytes(b"some-video")
    result = qc.quality_check(str(video))
    assert result["passed"] is False
    assert "receipt" in result["reason"]


def test_qc_accepts_matching_caption_receipt(tmp_path, monkeypatch):
    video = tmp_path / "final.mp4"
    video.write_bytes(b"rendered-video")
    manifest = video.with_suffix(".render.json")
    manifest.write_text(json.dumps({
        "subtitle_filter_applied": True,
        "subtitle_cue_count": 2,
        "output_sha256": sha256_file(video),
    }), encoding="utf-8")
    monkeypatch.setattr(qc, "probe_video", lambda _: {
        "format": {"duration": "15.0"},
        "streams": [
            {"codec_type": "video", "width": 1080, "height": 1920},
            {"codec_type": "audio"},
        ],
    })
    result = qc.quality_check(str(video))
    assert result["passed"] is True
    assert result["captions"]["burned_in_render_receipt"] is True


def test_qc_rejects_receipt_for_different_video(tmp_path):
    video = tmp_path / "final.mp4"
    video.write_bytes(b"video-a")
    manifest = video.with_suffix(".render.json")
    manifest.write_text(json.dumps({
        "subtitle_filter_applied": True,
        "subtitle_cue_count": 1,
        "output_sha256": "wrong-hash",
    }), encoding="utf-8")
    result = qc.quality_check(str(video))
    assert result["passed"] is False
    assert "does not match" in result["reason"]
