import asyncio
import httpx
import pytest

from app.replicate_video import ReplicateAPIError, ReplicateWan3Provider


def test_submit_sends_reference_image_and_returns_prediction_id():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.headers["Authorization"] == "Bearer test-token"
        payload = __import__("json").loads(request.content)
        assert payload["input"]["image"] == "https://media.example/aanya.png"
        assert payload["input"]["resolution"] == "480p"
        return httpx.Response(201, json={"id": "pred-123", "status": "starting"})

    provider = ReplicateWan3Provider(
        "test-token", transport=httpx.MockTransport(handler)
    )
    result = asyncio.run(provider.submit(
        "Aanya enjoying a quiet cafe", 5, "https://media.example/aanya.png"
    ))
    assert result["prediction_id"] == "pred-123"
    assert result["status"] == "starting"


def test_poll_extracts_succeeded_video_url():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/predictions/pred-123")
        return httpx.Response(200, json={
            "id": "pred-123",
            "status": "succeeded",
            "output": "https://replicate.delivery/output.mp4",
        })

    provider = ReplicateWan3Provider(
        "test-token", transport=httpx.MockTransport(handler)
    )
    result = asyncio.run(provider.get_prediction("pred-123"))
    assert result["status"] == "succeeded"
    assert result["video_url"] == "https://replicate.delivery/output.mp4"


def test_invalid_duration_is_rejected_before_api_call():
    provider = ReplicateWan3Provider("test-token")
    with pytest.raises(ValueError):
        asyncio.run(provider.submit("Aanya", duration_seconds=31))


def test_http_failure_becomes_provider_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"detail": "rate limit"})

    provider = ReplicateWan3Provider(
        "test-token", transport=httpx.MockTransport(handler)
    )
    with pytest.raises(ReplicateAPIError, match="HTTP 429"):
        asyncio.run(provider.submit("Aanya at a cafe"))
