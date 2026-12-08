import asyncio
import base64
import io
import json
import wave

import httpx
import pytest

from app.gemini_tts import GeminiTTSProvider, GeminiTTSError


def _fake_wav():
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\x00\x00" * 24000)
    return output.getvalue()


def test_vertex_gemini_tts_uses_cloud_run_identity_and_zephyr_voice():
    expected_audio = _fake_wav()
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["request"] = request
        body = json.loads(request.content)
        assert body["contents"][0]["parts"][0]["text"] == "A little coffee break."
        assert body["contents"][0]["parts"][0]["speechMetadata"]["style"].startswith("Warm")
        assert body["generationConfig"]["responseModalities"] == ["AUDIO"]
        assert body["generationConfig"]["speechConfig"]["voiceConfig"]["voice"] == "Zephyr"
        return httpx.Response(
            200,
            json={
                "candidates": [{
                    "content": {
                        "parts": [{
                            "inlineData": {
                                "mimeType": "audio/wav",
                                "data": base64.b64encode(expected_audio).decode("ascii"),
                            }
                        }]
                    }
                }]
            },
        )

    async def run():
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            provider = GeminiTTSProvider(
                project_id="influencer-test",
                location="global",
                model="gemini-3.8-flash-lite-tts",
                voice="Zephyr",
                token_provider=lambda: "fake-cloud-run-access-token",
                client=client,
            )
            return await provider.synthesize("A little coffee break.")

    audio = asyncio.run(run())
    assert audio == expected_audio
    request = captured["request"]
    assert request.url.host == "aiplatform.googleapis.com"
    assert request.url.path.endswith(
        "/projects/influencer-test/locations/global/publishers/google/models/gemini-3.8-flash-lite-tts:generateContent"
    )
    assert request.headers["authorization"] == "Bearer fake-cloud-run-access-token"


def test_vertex_gemini_tts_rejects_empty_text():
    provider = GeminiTTSProvider(
        project_id="influencer-test",
        token_provider=lambda: "fake-token",
        client=httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(500))),
    )
    with pytest.raises(ValueError):
        asyncio.run(provider.synthesize("   "))


def test_vertex_gemini_tts_rejects_invalid_wav():
    async def run():
        transport = httpx.MockTransport(lambda _: httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{
                "inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(b"not-wav").decode()}
            }]}}]},
        ))
        async with httpx.AsyncClient(transport=transport) as client:
            provider = GeminiTTSProvider(
                project_id="influencer-test",
                token_provider=lambda: "fake-token",
                client=client,
            )
            with pytest.raises(GeminiTTSError):
                await provider.synthesize("Test narration.")

    asyncio.run(run())
