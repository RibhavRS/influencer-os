import asyncio
import json

import httpx
import pytest

from app.video_providers import ReplicateVideoProvider


def test_replicate_submit_and_poll():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "POST":
            body = json.loads(request.content)
            assert body["input"]["resolution"] == "480p"
            assert body["input"]["duration"] == 5
            assert body["input"]["image"].startswith("https://")
            return httpx.Response(201, json={
                "id": "pred-123",
                "status": "starting",
                "created_at": "2026-12-08T00:00:00Z",
                "urls": {"get": "https://api.replicate.com/v1/predictions/pred-123"},
            })
        return httpx.Response(200, json={
            "id": "pred-123",
            "status": "succeeded",
            "output": "https://replicate.delivery/output.mp4",
            "metrics": {"predict_time": 31.2},
        })

    async def run():
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            provider = ReplicateVideoProvider("r8_test_token_123456", client=client)
            submitted = await provider.submit(
                "Aanya smiles in a quiet cafe, gentle handheld camera movement",
                "https://cdn.example.com/aanya-reference.jpg",
                duration_seconds=5,
            )
            result = await provider.poll(submitted["poll_url"])
            return submitted, result

    submitted, result = asyncio.run(run())
    assert submitted["model"] == "alibaba/wan-3"
    assert submitted["prediction_id"] == "pred-123"
    assert submitted["status"] == "starting"
    assert result["status"] == "succeeded"
    assert result["output_url"] == "https://replicate.delivery/output.mp4"
    assert len(seen) == 2


def test_replicate_rejects_non_https_reference():
    provider = ReplicateVideoProvider("r8_test_token_123456")
    with pytest.raises(ValueError):
        asyncio.run(provider.submit("Aanya in a cafe", "http://example.com/ref.jpg"))


def test_replicate_rejects_untrusted_poll_url():
    provider = ReplicateVideoProvider("r8_test_token_123456")
    with pytest.raises(ValueError):
        asyncio.run(provider.poll("https://attacker.example/prediction"))


def test_replicate_rejects_duration_out_of_range():
    provider = ReplicateVideoProvider("r8_test_token_123456")
    with pytest.raises(ValueError):
        asyncio.run(provider.submit("Aanya", "https://cdn.example.com/ref.jpg", 31))
