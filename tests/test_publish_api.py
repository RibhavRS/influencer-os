import json
from uuid import uuid4

from fastapi.testclient import TestClient

from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import ContentJob, JobStatus
import app.publish_api as publish_api


class FakeStorage:
    def __init__(self):
        self.url_calls = 0
        self.byte_calls = 0

    def create_download_url(self, object_uri, expires_in=900):
        self.url_calls += 1
        assert object_uri == "s3://influenceros/jobs/test/final.mp4"
        assert expires_in == 3600
        return "https://cdn.example.test/signed-final.mp4"

    def get_bytes(self, object_uri, max_bytes):
        self.byte_calls += 1
        assert object_uri == "s3://influenceros/jobs/test/final.mp4"
        return b"mock-final-mp4"


class FakeInstagramPublisher:
    def __init__(self):
        self.create_calls = 0
        self.publish_calls = 0

    async def create_reel_container(self, video_url, caption, *, is_ai_generated, share_to_feed):
        self.create_calls += 1
        assert video_url.startswith("https://cdn.example.test/")
        assert is_ai_generated is True
        assert share_to_feed is True
        assert "A cosy cafe moment" in caption
        return {"container_id": "ig-container-1"}

    async def get_container_status(self, container_id):
        assert container_id == "ig-container-1"
        return {"status": "FINISHED"}

    async def publish_reel(self, container_id):
        self.publish_calls += 1
        assert container_id == "ig-container-1"
        return {"media_id": "ig-media-1"}

    async def get_permalink(self, media_id):
        assert media_id == "ig-media-1"
        return {
            "permalink": "https://www.instagram.com/reel/abc123/",
            "media_type": "REELS",
        }


class FakeYouTubePublisher:
    def __init__(self):
        self.upload_calls = 0

    def upload_short(self, video_bytes, **kwargs):
        self.upload_calls += 1
        assert video_bytes == b"mock-final-mp4"
        assert kwargs["contains_synthetic_media"] is True
        assert kwargs["made_for_kids"] is False
        assert kwargs["privacy_status"] == "public"
        return {
            "video_id": "yt-short-1",
            "url": "https://www.youtube.com/shorts/yt-short-1",
        }

    def get_processing_status(self, video_id):
        assert video_id == "yt-short-1"
        return {"processing_status": "succeeded", "upload_status": "processed"}


def _create_qc_passed_job():
    job_id = str(uuid4())
    session = SessionLocal()
    try:
        job = ContentJob(
            id=job_id,
            idempotency_key=f"publish-test-{job_id}",
            idea="Aanya shares a cosy cafe moment",
            script=json.dumps({
                "instagram_caption": "A cosy cafe moment ☕",
                "youtube_title": "A Little Cafe Escape",
                "youtube_description": "A little moment from Aanya.",
                "hashtags": ["AanyaSharma", "Lifestyle", "Shorts"],
            }),
            status=JobStatus.QC_PASSED,
            estimated_cost_inr=6.25,
            final_video_uri="s3://influenceros/jobs/test/final.mp4",
            publish_receipts={
                "render": {
                    "status": "qc_passed",
                    "final_video_uri": "s3://influenceros/jobs/test/final.mp4",
                    "captions_burned_in": True,
                }
            },
        )
        session.add(job)
        session.commit()
    finally:
        session.close()
    return job_id


def test_auto_publish_after_qc_pass_is_idempotent(monkeypatch):
    monkeypatch.setattr(settings, "publish_enabled", True)
    monkeypatch.setattr(settings, "dry_run", False)
    monkeypatch.setattr(settings, "meta_ig_user_id", "1784")
    monkeypatch.setattr(settings, "meta_access_token", "test-meta-token")
    monkeypatch.setattr(settings, "youtube_client_id", "test-youtube-client")
    monkeypatch.setattr(settings, "youtube_client_secret", "test-youtube-secret")
    monkeypatch.setattr(settings, "youtube_refresh_token", "test-youtube-refresh")
    monkeypatch.setattr(settings, "cloud_tasks_enabled", False)

    storage = FakeStorage()
    instagram = FakeInstagramPublisher()
    youtube = FakeYouTubePublisher()
    monkeypatch.setattr(publish_api, "ObjectStorage", lambda: storage)
    monkeypatch.setattr(publish_api, "_instagram_publisher", lambda: instagram)
    monkeypatch.setattr(publish_api, "_youtube_publisher", lambda: youtube)

    job_id = _create_qc_passed_job()
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {settings.api_bearer_token}"}

    first = client.post(f"/v1/jobs/{job_id}/publish", headers=headers)
    assert first.status_code == 200, first.text
    payload = first.json()
    assert payload["status"] == "PUBLISHED"
    assert payload["publishing"]["status"] == "completed"
    assert payload["publishing"]["instagram"]["permalink"] == "https://www.instagram.com/reel/abc123/"
    assert payload["publishing"]["youtube"]["url"] == "https://www.youtube.com/shorts/yt-short-1"
    assert payload["publishing"]["ai_disclosure"]["instagram_is_ai_generated"] is True
    assert payload["publishing"]["ai_disclosure"]["youtube_contains_synthetic_media"] is True

    second = client.post(f"/v1/jobs/{job_id}/publish", headers=headers)
    assert second.status_code == 200, second.text
    assert second.json()["duplicate"] is True
    assert instagram.create_calls == 1
    assert instagram.publish_calls == 1
    assert youtube.upload_calls == 1
    assert storage.url_calls == 1
    assert storage.byte_calls == 1


def test_auto_publish_stays_disabled_in_dry_run(monkeypatch):
    monkeypatch.setattr(settings, "publish_enabled", True)
    monkeypatch.setattr(settings, "dry_run", True)
    job_id = _create_qc_passed_job()
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {settings.api_bearer_token}"}
    response = client.post(f"/v1/jobs/{job_id}/publish", headers=headers)
    assert response.status_code == 200
    assert response.json()["status"] == "publishing_disabled"
