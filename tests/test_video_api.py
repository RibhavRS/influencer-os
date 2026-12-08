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


def test_video_job_submits_portrait_clip_and_prevents_duplicate(monkeypatch):
    provider = FakeVideoProvider()
    monkeypatch.setattr(main_module, "get_video_provider", lambda: provider)
    job_id = create_scripted_job()

    payload = {
        "prompt": "Aanya sits by a cafe window and gently lifts her coffee cup.",
        "reference_image_url": "https://media.example.com/aanya-reference.jpg",
        "duration_seconds": 5,
    }
    first = client.post(f"/v1/jobs/{job_id}/video", json=payload, headers=AUTH)
    second = client.post(f"/v1/jobs/{job_id}/video", json=payload, headers=AUTH)

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert len(provider.submissions) == 1
    assert provider.submissions[0]["num_frames"] == 81


def test_video_poll_moves_successful_generation_to_editing(monkeypatch):
    provider = FakeVideoProvider()
    monkeypatch.setattr(main_module, "get_video_provider", lambda: provider)
    job_id = create_scripted_job()
    payload = {
        "prompt": "Aanya strolls into a warm little cafe.",
        "reference_image_url": "https://media.example.com/aanya-reference.jpg",
        "duration_seconds": 7,
    }
    submitted = client.post(f"/v1/jobs/{job_id}/video", json=payload, headers=AUTH)
    assert submitted.status_code == 200
    polled = client.post(f"/v1/jobs/{job_id}/video/poll", headers=AUTH)
    assert polled.status_code == 200
    assert polled.json()["status"] == "EDITING"
    assert polled.json()["video_generation"]["output_url"].endswith("test-output.mp4")
