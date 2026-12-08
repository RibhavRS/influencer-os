import asyncio
import json
from uuid import uuid4

from app.db import SessionLocal
from app.models import ContentJob, JobStatus
import app.publish_workflow as workflow


class FakeStorage:
    def __init__(self):
        self.reads = []
        self.urls = []

    def get_bytes(self, uri, max_bytes=20 * 1024 * 1024):
        self.reads.append(uri)
        return b"final-approved-mp4"

    def create_download_url(self, uri, expires_in=900):
        self.urls.append((uri, expires_in))
        return "https://r2.example.com/final.mp4?signature=temporary"


class FakeInstagram:
    def __init__(self, status="FINISHED"):
        self.status = status
        self.created = 0
        self.published = 0
        self.permalink_reads = 0

    async def create_reel_container(self, video_url, caption, *, is_ai_generated=True):
        self.created += 1
        assert video_url.startswith("https://")
        assert "#aanyasharma" in caption
        assert is_ai_generated is True
        return {"container_id": "123456"}

    async def get_container_status(self, container_id):
        assert container_id == "123456"
        return {"status": self.status, "ready_to_publish": self.status == "FINISHED"}

    async def publish_reel(self, container_id):
        self.published += 1
        return {"media_id": "654321", "status": "published"}

    async def get_permalink(self, media_id):
        self.permalink_reads += 1
        return {
            "media_id": media_id,
            "permalink": "https://www.instagram.com/reel/AbCdEf/",
            "media_type": "REELS",
            "timestamp": "2026-12-08T18:00:00+0000",
        }


class FakeYouTube:
    def __init__(self, error=None, processing_statuses=None):
        self.error = error
        self.uploads = 0
        self.processing_statuses = list(processing_statuses or ["succeeded"])
        self.processing_checks = 0

    def get_processing_status(self, video_id):
        assert video_id == "aanyaShort001"
        self.processing_checks += 1
        state = self.processing_statuses.pop(0) if self.processing_statuses else "succeeded"
        return {
            "video_id": video_id,
            "processing_status": state,
            "upload_status": "processed" if state == "succeeded" else "uploaded",
        }

    def upload_short(self, video_bytes, **kwargs):
        self.uploads += 1
        assert video_bytes == b"final-approved-mp4"
        assert kwargs["contains_synthetic_media"] is True
        assert kwargs["privacy_status"] == "public"
        if self.error:
            raise self.error
        return {
            "video_id": "aanyaShort001",
            "url": "https://www.youtube.com/shorts/aanyaShort001",
            "status": "uploaded",
            "contains_synthetic_media": "true",
        }


def _make_job():
    db = SessionLocal()
    job_id = str(uuid4())
    job = ContentJob(
        id=job_id,
        idempotency_key=f"publishing-test-{job_id}",
        idea="Aanya has a quiet coffee break",
        script=json.dumps({
            "hook": "A little pause in the day",
            "voiceover": "Aanya takes a moment to slow down.",
            "scenes": [],
            "instagram_caption": "A little cafe escape.",
            "youtube_title": "A Little Cafe Escape | Aanya",
            "youtube_description": "A cosy cafe moment from Aanya.",
            "hashtags": ["aanyasharma", "cafediary"],
        }),
        status=JobStatus.QC_PASSED,
        estimated_cost_inr=6.25,
        final_video_uri="s3://influenceros/aanya/jobs/test/final-short.mp4",
        publish_receipts={
            "render": {
                "status": "qc_passed",
                "final_video_uri": "s3://influenceros/aanya/jobs/test/final-short.mp4",
                "captions_burned_in": True,
                "caption_cue_count": 5,
                "music_licence_validated": True,
            },
            "music_license": {
                "track_id": "original-ambient-test",
                "permitted_platforms": ["instagram", "youtube"],
                "commercial_use_allowed": True,
                "evidence_uri": "s3://influenceros/aanya/jobs/test/music-provenance.json",
            },
        },
    )
    db.add(job)
    db.commit()
    return db, job_id


def _enable_publish(monkeypatch):
    monkeypatch.setattr(workflow.settings, "publish_enabled", True)
    monkeypatch.setattr(workflow.settings, "dry_run", False)
    monkeypatch.setattr(workflow.settings, "meta_ig_user_id", "1784")
    monkeypatch.setattr(workflow.settings, "meta_access_token", "meta-test-token")
    monkeypatch.setattr(workflow.settings, "meta_graph_api_version", "v27.0")
    monkeypatch.setattr(workflow.settings, "youtube_client_id", "youtube-test-client")
    monkeypatch.setattr(workflow.settings, "youtube_client_secret", "youtube-test-secret")
    monkeypatch.setattr(workflow.settings, "youtube_refresh_token", "youtube-test-refresh")
    monkeypatch.setattr(workflow.settings, "youtube_privacy_status", "public")


def test_publishes_both_platforms_and_is_idempotent(monkeypatch):
    _enable_publish(monkeypatch)
    db, job_id = _make_job()
    storage = FakeStorage()
    instagram = FakeInstagram()
    youtube = FakeYouTube()
    monkeypatch.setattr(workflow, "ObjectStorage", lambda: storage)
    monkeypatch.setattr(workflow, "InstagramReelsPublisher", lambda *a, **k: instagram)
    monkeypatch.setattr(workflow, "YouTubeShortsPublisher", lambda **k: youtube)

    try:
        first = asyncio.run(workflow.publish_qc_approved_job(job_id, 1, db))
        assert first["status"] == "PUBLISHED"
        assert first["instagram"]["status"] == "published"
        assert first["instagram"]["is_ai_generated"] is True
        assert first["youtube"]["status"] == "published"
        assert first["youtube"]["contains_synthetic_media"] is True
        assert instagram.created == 1
        assert instagram.published == 1
        assert youtube.uploads == 1

        second = asyncio.run(workflow.publish_qc_approved_job(job_id, 2, db))
        assert second["duplicate"] is True
        assert instagram.created == 1
        assert instagram.published == 1
        assert youtube.uploads == 1
    finally:
        db.close()


def test_ambiguous_youtube_upload_is_not_retried(monkeypatch):
    _enable_publish(monkeypatch)
    db, job_id = _make_job()
    storage = FakeStorage()
    instagram = FakeInstagram()
    youtube = FakeYouTube(error=RuntimeError("socket reset after upload request"))
    monkeypatch.setattr(workflow, "ObjectStorage", lambda: storage)
    monkeypatch.setattr(workflow, "InstagramReelsPublisher", lambda *a, **k: instagram)
    monkeypatch.setattr(workflow, "YouTubeShortsPublisher", lambda **k: youtube)

    try:
        first = asyncio.run(workflow.publish_qc_approved_job(job_id, 1, db))
        assert first["status"] == "RECONCILIATION_REQUIRED"
        assert first["youtube"]["status"] == "reconciliation_required"
        assert first["instagram"]["status"] == "published"
        second = asyncio.run(workflow.publish_qc_approved_job(job_id, 2, db))
        assert second["duplicate"] is True
        assert youtube.uploads == 1
        assert instagram.created == 1
        assert instagram.published == 1
    finally:
        db.close()


def test_instagram_processing_is_retried_without_reuploading_youtube(monkeypatch):
    _enable_publish(monkeypatch)
    db, job_id = _make_job()
    storage = FakeStorage()
    instagram = FakeInstagram(status="IN_PROGRESS")
    youtube = FakeYouTube()
    retry_calls = []
    monkeypatch.setattr(workflow, "ObjectStorage", lambda: storage)
    monkeypatch.setattr(workflow, "InstagramReelsPublisher", lambda *a, **k: instagram)
    monkeypatch.setattr(workflow, "YouTubeShortsPublisher", lambda **k: youtube)
    monkeypatch.setattr(
        workflow,
        "_schedule_retry",
        lambda job_id, attempt, delay: retry_calls.append((job_id, attempt, delay)) or {"task_name": "publish-retry"},
    )

    try:
        first = asyncio.run(workflow.publish_qc_approved_job(job_id, 1, db))
        assert first["status"] == "PUBLISHING"
        assert first["instagram"]["status"] == "awaiting_processing"
        assert first["youtube"]["status"] == "published"
        assert first["next_task"]["task_name"] == "publish-retry"
        assert youtube.uploads == 1
        assert instagram.published == 0

        instagram.status = "FINISHED"
        second = asyncio.run(workflow.publish_qc_approved_job(job_id, 2, db))
        assert second["status"] == "PUBLISHED"
        assert second["instagram"]["status"] == "published"
        assert second["youtube"]["status"] == "published"
        assert youtube.uploads == 1
        assert instagram.created == 1
        assert instagram.published == 1
        assert retry_calls == [(job_id, 1, 30)]
    finally:
        db.close()



def test_youtube_processing_is_polled_without_a_second_upload(monkeypatch):
    _enable_publish(monkeypatch)
    db, job_id = _make_job()
    storage = FakeStorage()
    instagram = FakeInstagram()
    youtube = FakeYouTube(processing_statuses=["processing", "succeeded"])
    retry_calls = []
    monkeypatch.setattr(workflow, "ObjectStorage", lambda: storage)
    monkeypatch.setattr(workflow, "InstagramReelsPublisher", lambda *a, **k: instagram)
    monkeypatch.setattr(workflow, "YouTubeShortsPublisher", lambda **k: youtube)
    monkeypatch.setattr(
        workflow,
        "_schedule_retry",
        lambda job_id, attempt, delay: retry_calls.append((job_id, attempt, delay)) or {"task_name": "publish-retry"},
    )

    try:
        first = asyncio.run(workflow.publish_qc_approved_job(job_id, 1, db))
        assert first["status"] == "PUBLISHING"
        assert first["instagram"]["status"] == "published"
        assert first["youtube"]["status"] == "processing"
        assert youtube.uploads == 1
        assert first["next_task"]["task_name"] == "publish-retry"

        second = asyncio.run(workflow.publish_qc_approved_job(job_id, 2, db))
        assert second["status"] == "PUBLISHED"
        assert second["youtube"]["status"] == "published"
        assert youtube.uploads == 1
        assert youtube.processing_checks == 2
        assert retry_calls == [(job_id, 1, 30)]
    finally:
        db.close()


def test_safe_instagram_processing_continues_when_youtube_needs_reconciliation(monkeypatch):
    _enable_publish(monkeypatch)
    db, job_id = _make_job()
    storage = FakeStorage()
    instagram = FakeInstagram(status="IN_PROGRESS")
    youtube = FakeYouTube(error=RuntimeError("socket reset after upload request"))
    retry_calls = []
    monkeypatch.setattr(workflow, "ObjectStorage", lambda: storage)
    monkeypatch.setattr(workflow, "InstagramReelsPublisher", lambda *a, **k: instagram)
    monkeypatch.setattr(workflow, "YouTubeShortsPublisher", lambda **k: youtube)
    monkeypatch.setattr(
        workflow,
        "_schedule_retry",
        lambda job_id, attempt, delay: retry_calls.append((job_id, attempt, delay)) or {"task_name": "publish-retry"},
    )

    try:
        first = asyncio.run(workflow.publish_qc_approved_job(job_id, 1, db))
        assert first["status"] == "RECONCILIATION_REQUIRED"
        assert first["instagram"]["status"] == "awaiting_processing"
        assert first["youtube"]["status"] == "reconciliation_required"
        assert first["next_task"]["task_name"] == "publish-retry"

        instagram.status = "FINISHED"
        second = asyncio.run(workflow.publish_qc_approved_job(job_id, 2, db))
        assert second["status"] == "RECONCILIATION_REQUIRED"
        assert second["instagram"]["status"] == "published"
        assert second["youtube"]["status"] == "reconciliation_required"
        assert youtube.uploads == 1
        assert instagram.created == 1
        assert instagram.published == 1
        assert retry_calls == [(job_id, 1, 30)]
    finally:
        db.close()



def test_publish_rejects_render_without_burned_in_caption_cues(monkeypatch):
    _enable_publish(monkeypatch)
    db, job_id = _make_job()
    job = db.get(ContentJob, job_id)
    receipts = dict(job.publish_receipts)
    receipts["render"] = {**receipts["render"], "captions_burned_in": False}
    job.publish_receipts = receipts
    db.commit()

    try:
        import pytest
        with pytest.raises(ValueError, match="captions are burned"):
            asyncio.run(workflow.publish_qc_approved_job(job_id, 1, db))
    finally:
        db.close()


def test_publish_rejects_music_without_both_platforms(monkeypatch):
    _enable_publish(monkeypatch)
    db, job_id = _make_job()
    job = db.get(ContentJob, job_id)
    receipts = dict(job.publish_receipts)
    receipts["music_license"] = {
        **receipts["music_license"],
        "permitted_platforms": ["youtube"],
    }
    job.publish_receipts = receipts
    db.commit()

    try:
        import pytest
        with pytest.raises(ValueError, match="Instagram and YouTube"):
            asyncio.run(workflow.publish_qc_approved_job(job_id, 1, db))
    finally:
        db.close()
