import json
from pathlib import Path

from app.licensing import MusicLicenseRecord
from app import media_pipeline


class FakeStorage:
    def __init__(self):
        self.objects = {
            "s3://media/jobs/abc/scene.mp4": b"generated-scene-bytes",
            "s3://media/jobs/abc/voice.wav": b"narration-wav",
            "s3://media/jobs/abc/captions.srt": b"1\n00:00:00,000 --> 00:00:02,000\nA little pause\n",
            "s3://media/music/catalog.json": b"{}",
        }
        self.writes = {}

    def get_bytes(self, uri, max_bytes):
        assert uri in self.objects
        data = self.objects[uri]
        assert len(data) <= max_bytes
        return data

    def put_bytes(self, key, data, content_type):
        uri = f"s3://media/{key}"
        self.writes[uri] = (data, content_type)
        return uri


def test_render_content_job_builds_base_burns_captions_and_uploads_manifest(tmp_path, monkeypatch):
    storage = FakeStorage()
    licence = MusicLicenseRecord(
        track_id="cc0-spring",
        title="Soft instrumental",
        source_url="https://example.org/music",
        licence_url="https://example.org/licence",
        permitted_platforms={"instagram", "youtube"},
        commercial_use_allowed=True,
        attribution_required=False,
        evidence_uri="s3://media/licences/cc0-spring.txt",
    )
    monkeypatch.setattr(
        media_pipeline,
        "select_licensed_track",
        lambda *_args, **_kwargs: (b"licensed-music-bytes", licence),
    )

    def fake_build(source, output, **kwargs):
        Path(output).write_bytes(b"base-video")
        return output

    def fake_render(video, voice, music, subtitles, output, **kwargs):
        Path(output).write_bytes(b"final-video-with-caption-filter")
        manifest = Path(output).with_suffix(".render.json")
        manifest.write_text(json.dumps({
            "subtitle_filter_applied": True,
            "subtitle_cue_count": 1,
            "output_sha256": media_pipeline.render_vertical_with_burned_captions.__globals__["sha256_file"](output),
        }), encoding="utf-8")
        return str(manifest)

    monkeypatch.setattr(media_pipeline, "build_three_scene_vertical_base", fake_build)
    monkeypatch.setattr(media_pipeline, "render_vertical_with_burned_captions", fake_render)
    monkeypatch.setattr(media_pipeline, "quality_check", lambda *_args, **_kwargs: {
        "passed": True, "duration": 15.0, "width": 1080, "height": 1920,
        "captions": {"burned_in_render_receipt": True, "cue_count": 1},
    })

    result = media_pipeline.render_content_job(
        storage,
        job_id="abc",
        scene_video_uri="s3://media/jobs/abc/scene.mp4",
        voiceover_uri="s3://media/jobs/abc/voice.wav",
        captions_uri="s3://media/jobs/abc/captions.srt",
        music_catalogue_uri="s3://media/music/catalog.json",
    )

    assert result["status"] == "QC_PASSED"
    assert result["captions_burned_in"] is True
    assert result["music_licence"]["track_id"] == "cc0-spring"
    assert result["final_video_uri"] == "s3://media/jobs/abc/final.mp4"
    assert result["render_manifest_uri"] == "s3://media/jobs/abc/final.render.json"
    assert storage.writes["s3://media/jobs/abc/final.mp4"][1] == "video/mp4"
    assert storage.writes["s3://media/jobs/abc/final.render.json"][1] == "application/json"
