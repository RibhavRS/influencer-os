import json
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

import app.main as main_module
from app.config import settings
from app.db import SessionLocal
from app.models import ContentJob


class FakeObjectStorage:
    def __init__(self):
        self.get_calls = []
        self.put_calls = []

    def get_bytes(self, object_uri: str, max_bytes: int = 20 * 1024 * 1024) -> bytes:
        self.get_calls.append(object_uri)
        return b"test-media-bytes"

    def put_bytes(self, object_key: str, data: bytes, content_type: str) -> str:
        self.put_calls.append((object_key, content_type, len(data)))
        return f"s3://influenceros/aanya/{object_key}"


def test_render_endpoint_blocks_unlicensed_music_then_stores_qc_passed_master(monkeypatch, tmp_path):
    client = TestClient(main_module.app)
    headers = {"Authorization": f"Bearer {settings.api_bearer_token}"}

    created = client.post(
        "/v1/jobs",
        headers=headers,
        json={
            "idea": "Aanya enjoys a quiet afternoon coffee",
            "idempotency_key": str(uuid4()),
            "duration_seconds": 15,
            "estimated_generation_seconds": 5,
        },
    )
    assert created.status_code == 200
    job_id = created.json()["id"]

    db = SessionLocal()
    try:
        job = db.get(ContentJob, job_id)
        job.final_video_uri = f"s3://influenceros/aanya/jobs/{job_id}/scene-01.mp4"
        job.publish_receipts = {
            "voiceover": {
                "status": "stored",
                "audio_uri": f"s3://influenceros/aanya/jobs/{job_id}/voiceover.wav",
                "captions_uri": f"s3://influenceros/aanya/jobs/{job_id}/captions.srt",
            }
        }
        db.commit()
    finally:
        db.close()

    storage = FakeObjectStorage()
    monkeypatch.setattr(main_module, "ObjectStorage", lambda: storage)

    def fake_render(source, voice, music, captions, output, duration, volume):
        output_path = Path(output)
        output_path.write_bytes(b"final-rendered-mp4")
        manifest_path = output_path.with_suffix(".render.json")
        manifest_path.write_text(json.dumps({
            "subtitle_filter_applied": True,
            "subtitle_cue_count": 3,
            "caption_burn_in": True,
            "captions_present": True,
            "output_sha256": "mock-sha",
            "scene_count": 3,
        }))
        return str(manifest_path)

    monkeypatch.setattr(
        main_module,
        "render_vertical_short_from_one_generated_scene",
        fake_render,
    )
    monkeypatch.setattr(
        main_module,
        "quality_check",
        lambda *args, **kwargs: {
            "passed": True,
            "duration": 15.0,
            "width": 1080,
            "height": 1920,
            "captions": {"burned_in_render_receipt": True, "cue_count": 3},
        },
    )

    base = {
        "music_object_uri": "s3://influenceros/aanya/music/approved-track.mp3",
        "track_id": "cc0-track-001",
        "track_title": "Soft Cafe Instrumental",
        "source_url": "https://music.example.com/track/cc0-track-001",
        "licence_url": "https://music.example.com/licences/cc0",
        "commercial_use_allowed": True,
        "attribution_required": False,
        "evidence_uri": "s3://influenceros/aanya/licences/cc0-track-001.pdf",
    }

    rejected = client.post(
        f"/v1/jobs/{job_id}/render",
        headers=headers,
        json={**base, "permitted_platforms": ["instagram"]},
    )
    assert rejected.status_code == 422
    assert "youtube" in rejected.json()["detail"].lower()
    assert storage.get_calls == []

    accepted = client.post(
        f"/v1/jobs/{job_id}/render",
        headers=headers,
        json={**base, "permitted_platforms": ["instagram", "youtube"]},
    )
    assert accepted.status_code == 200
    body = accepted.json()
    assert body["status"] == "QC_PASSED"
    assert body["render"]["status"] == "qc_passed"
    assert body["render"]["final_video_uri"].startswith("s3://")
    assert body["render"]["captions_burned_in"] is True
    assert body["music_license"]["commercial_use_allowed"] is True
    assert set(body["music_license"]["permitted_platforms"]) == {"instagram", "youtube"}
    assert len(storage.get_calls) == 5
    assert {item[1] for item in storage.put_calls} == {"video/mp4", "application/json"}

    duplicate = client.post(
        f"/v1/jobs/{job_id}/render",
        headers=headers,
        json={**base, "permitted_platforms": ["instagram", "youtube"]},
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["duplicate"] is True
    assert len(storage.get_calls) == 5
