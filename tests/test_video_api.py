from uuid import uuid4

from fastapi.testclient import TestClient

import app.main as main_module
from app.config import settings
from app.main import app

client = TestClient(app)
AUTH = {"Authorization": f"Bearer {settings.api_bearer_token}"}


class FakeVideoProvider:
    def __init__(self):
        self.submissions = []

    async def submit(self, prompt, reference_image_url, num_frames=81):
        self.submissions.append({
            "prompt": prompt,
            "reference_image_url": reference_image_url,
            "num_frames": num_frames,
        })
        return {
            "provider": "replicate",
            "model": "wan-video/wan-2.2-i2v-fast",
            "prediction_id": "prediction-test-123",
            "status": "starting",
            "poll_url": "https://api.replicate.com/v1/predictions/prediction-test-123",
            "num_frames": num_frames,
        }

    async def poll(self, poll_url):
        assert poll_url.endswith("/prediction-test-123")
        return {
            "provider": "replicate",
            "prediction_id": "prediction-test-123",
            "status": "succeeded",
            "output_url": "https://replicate.delivery/test-output.mp4",
        }


class FakeObjectStorage:
    def __init__(self, fail=False):
        self.fail = fail
        self.copies = []

    def copy_remote_video(self, source_url, object_key):
        self.copies.append((source_url, object_key))
        if self.fail:
            raise RuntimeError("simulated R2 outage")
        return f"s3://test-bucket/aanya/{object_key}"


def create_scripted_job():
    payload = {
        "idea": "Aanya shares a slow Sunday cafe moment",
        "idempotency_key": str(uuid4()),
        "duration_seconds": 15,
        "estimated_generation_seconds": 5,
    }
    created = client.post("/v1/jobs", json=payload, headers=AUTH)
    assert created.status_code == 200
    job_id = created.json()["id"]
    script = client.post(f"/v1/jobs/{job_id}/script", headers=AUTH)
    assert script.status_code == 200
    return job_id


def submit_video(job_id):
    return client.post(
        f"/v1/jobs/{job_id}/video",
        json={
            "prompt": "Aanya sits by a cafe window and gently lifts her coffee cup.",
            "reference_image_url": "https://media.example.com/aanya-reference.jpg",
            "duration_seconds": 5,
        },
        headers=AUTH,
    )


def test_video_job_submits_portrait_clip_and_prevents_duplicate(monkeypatch):
    provider = FakeVideoProvider()
    storage = FakeObjectStorage()
    monkeypatch.setattr(main_module, "get_video_provider", lambda: provider)
    monkeypatch.setattr(main_module, "ObjectStorage", lambda: storage)
    job_id = create_scripted_job()

    first = submit_video(job_id)
    second = submit_video(job_id)

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert len(provider.submissions) == 1
    assert provider.submissions[0]["num_frames"] == 81


def test_video_poll_persists_to_private_storage_before_editing(monkeypatch):
    provider = FakeVideoProvider()
    storage = FakeObjectStorage()
    monkeypatch.setattr(main_module, "get_video_provider", lambda: provider)
    monkeypatch.setattr(main_module, "ObjectStorage", lambda: storage)
    job_id = create_scripted_job()

    submitted = submit_video(job_id)
    assert submitted.status_code == 200

    polled = client.post(f"/v1/jobs/{job_id}/video/poll", headers=AUTH)
    assert polled.status_code == 200
    body = polled.json()
    assert body["status"] == "EDITING"
    assert body["final_video_uri"] == "s3://test-bucket/aanya/jobs/" + job_id + "/scene-01.mp4"
    assert body["video_generation"]["output_url"] is None
    assert len(storage.copies) == 1


def test_video_poll_stays_storage_pending_when_r2_is_unavailable(monkeypatch):
    provider = FakeVideoProvider()
    storage = FakeObjectStorage(fail=True)
    monkeypatch.setattr(main_module, "get_video_provider", lambda: provider)
    monkeypatch.setattr(main_module, "ObjectStorage", lambda: storage)
    job_id = create_scripted_job()
    assert submit_video(job_id).status_code == 200

    polled = client.post(f"/v1/jobs/{job_id}/video/poll", headers=AUTH)
    assert polled.status_code == 200
    assert polled.json()["status"] == "STORAGE_PENDING"
    assert polled.json()["final_video_uri"] is None
    assert "simulated R2 outage" in polled.json()["error"]


def test_video_submit_requires_storage_before_paid_call(monkeypatch):
    provider = FakeVideoProvider()
    monkeypatch.setattr(main_module, "get_video_provider", lambda: provider)

    def missing_storage():
        raise main_module.ObjectStorageNotConfigured("R2 is not configured")

    monkeypatch.setattr(main_module, "ObjectStorage", missing_storage)
    job_id = create_scripted_job()
    response = submit_video(job_id)
    assert response.status_code == 503
    assert len(provider.submissions) == 0


def test_submit_enqueues_first_cloud_poll_task(monkeypatch):
    provider = FakeVideoProvider()
    storage = FakeObjectStorage()
    enqueued = []
    monkeypatch.setattr(settings, "cloud_tasks_enabled", True)
    monkeypatch.setattr(main_module, "get_video_provider", lambda: provider)
    monkeypatch.setattr(main_module, "ObjectStorage", lambda: storage)
    monkeypatch.setattr(
        main_module,
        "enqueue_video_poll",
        lambda job_id, attempt, delay_seconds: enqueued.append((job_id, attempt, delay_seconds))
        or {"task_name": f"poll-{job_id}-{attempt}", "attempt": attempt, "duplicate": False},
    )
    job_id = create_scripted_job()

    response = submit_video(job_id)

    assert response.status_code == 200
    assert enqueued == [(job_id, 1, 20)]
    assert response.json()["video_generation"]["poll_attempt"] == 1


def test_cloud_task_callback_schedules_next_poll_when_prediction_is_processing(monkeypatch):
    from app.security import require_cloud_task_identity

    class ProcessingProvider(FakeVideoProvider):
        async def poll(self, poll_url):
            return {
                "provider": "replicate",
                "prediction_id": "prediction-test-123",
                "status": "processing",
                "output_url": None,
            }

    provider = ProcessingProvider()
    storage = FakeObjectStorage()
    enqueued = []
    monkeypatch.setattr(settings, "cloud_tasks_enabled", True)
    monkeypatch.setattr(main_module, "get_video_provider", lambda: provider)
    monkeypatch.setattr(main_module, "ObjectStorage", lambda: storage)
    monkeypatch.setattr(
        main_module,
        "enqueue_video_poll",
        lambda job_id, attempt, delay_seconds: enqueued.append((job_id, attempt, delay_seconds))
        or {"task_name": f"poll-{job_id}-{attempt}", "attempt": attempt, "duplicate": False},
    )

    app.dependency_overrides[require_cloud_task_identity] = lambda: {
        "email": "tasks@test-project.iam.gserviceaccount.com"
    }
    job_id = create_scripted_job()
    assert submit_video(job_id).status_code == 200

    response = client.post(
        "/internal/tasks/video-poll",
        json={"job_id": job_id, "attempt": 1},
    )
    app.dependency_overrides.pop(require_cloud_task_identity, None)

    assert response.status_code == 200
    assert response.json()["status"] == "GENERATING"
    assert response.json()["next"] == "cloud_task_scheduled"
    assert enqueued == [(job_id, 1, 20), (job_id, 2, 20)]
