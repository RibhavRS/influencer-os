import io
import wave
from uuid import uuid4

from fastapi.testclient import TestClient

import app.main as main_module
from app.config import settings


def _wav_bytes():
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\x00\x00" * 2400)
    return output.getvalue()


class FakeTTSProvider:
    async def synthesize(self, transcript: str) -> bytes:
        assert transcript.strip()
        return _wav_bytes()


class FakeObjectStorage:
    def __init__(self):
        self.calls = []

    def put_bytes(self, object_key: str, data: bytes, content_type: str) -> str:
        self.calls.append((object_key, data, content_type))
        return f"s3://influenceros/{object_key}"


def test_voiceover_route_synthesizes_once_and_persists_private_asset(monkeypatch):
    client = TestClient(main_module.app)
    monkeypatch.setattr(main_module, "get_tts_provider", lambda: FakeTTSProvider())
    storage = FakeObjectStorage()
    monkeypatch.setattr(main_module, "ObjectStorage", lambda: storage)
    headers = {"Authorization": f"Bearer {settings.api_bearer_token}"}

    created = client.post(
        "/v1/jobs",
        headers=headers,
        json={
            "idea": "Aanya shares a slow Sunday cafe moment",
            "idempotency_key": str(uuid4()),
            "duration_seconds": 15,
            "estimated_generation_seconds": 5,
        },
    )
    assert created.status_code == 200
    job_id = created.json()["id"]

    script = client.post(f"/v1/jobs/{job_id}/script", headers=headers)
    assert script.status_code == 200
    assert script.json()["script_package"]["voiceover"]

    response = client.post(f"/v1/jobs/{job_id}/voiceover", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["voiceover"]["status"] == "stored"
    assert body["voiceover"]["mime_type"] == "audio/wav"
    assert body["voiceover"]["object_uri"].startswith("s3://")
    assert len(storage.calls) == 1
    assert storage.calls[0][2] == "audio/wav"

    duplicate = client.post(f"/v1/jobs/{job_id}/voiceover", headers=headers)
    assert duplicate.status_code == 200
    assert duplicate.json()["duplicate"] is True
    assert len(storage.calls) == 1
