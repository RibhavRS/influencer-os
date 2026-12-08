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
    def __init__(self):
        self.phrases = []

    async def synthesize(self, transcript: str) -> bytes:
        self.phrases.append(transcript)
        return _wav_bytes()


class FakeObjectStorage:
    def __init__(self):
        self.calls = []
        self.objects = {}

    def put_bytes(self, object_key: str, data: bytes, content_type: str) -> str:
        self.calls.append((object_key, data, content_type))
        self.objects[object_key] = data
        return f"s3://influenceros/{object_key}"


def test_voiceover_route_creates_audio_and_duration_aligned_caption_assets(monkeypatch):
    client = TestClient(main_module.app)
    provider = FakeTTSProvider()
    monkeypatch.setattr(main_module, "get_tts_provider", lambda: provider)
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
    package = script.json()["script_package"]
    assert len(package["voiceover_segments"]) == 3

    response = client.post(f"/v1/jobs/{job_id}/voiceover", headers=headers)
    assert response.status_code == 200
    body = response.json()
    receipt = body["voiceover"]
    assert receipt["status"] == "stored"
    assert receipt["mime_type"] == "audio/wav"
    assert receipt["audio_uri"].startswith("s3://")
    assert receipt["captions_uri"].startswith("s3://")
    assert receipt["caption_cues"] == 3
    assert len(receipt["segment_durations_seconds"]) == 3
    assert len(provider.phrases) == 3

    audio_calls = [call for call in storage.calls if call[2] == "audio/wav"]
    caption_calls = [call for call in storage.calls if call[2] == "application/x-subrip"]
    assert len(audio_calls) == 1
    assert len(caption_calls) == 1
    srt = caption_calls[0][1].decode("utf-8")
    assert srt.count(" --> ") == 3
    assert "A warm coffee, a cosy corner" in srt

    duplicate = client.post(f"/v1/jobs/{job_id}/voiceover", headers=headers)
    assert duplicate.status_code == 200
    assert duplicate.json()["duplicate"] is True
    assert len(provider.phrases) == 3
    assert len(storage.calls) == 2
