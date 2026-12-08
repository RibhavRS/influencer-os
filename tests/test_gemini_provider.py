import asyncio
import json

import httpx
import pytest

from app.providers import (
    ContentProviderError,
    GeminiContentProvider,
    validate_ideas,
    validate_script,
)


def _idea_payload():
    return {
        "ideas": [
            {
                "title": "A slow cafe morning",
                "angle": "Aanya takes a quiet coffee break",
                "hook": "POV: you found a little pause in the day",
                "content_pillar": "cafes",
                "why_it_fits": "Relatable everyday lifestyle format.",
            },
            {
                "title": "A tiny outfit refresh",
                "angle": "One styling detail changes an everyday look",
                "hook": "One tiny detail made this feel new",
                "content_pillar": "fashion",
                "why_it_fits": "Quick visual story with a clear hook.",
            },
        ]
    }


def _script_payload():
    return {
        "hook": "POV: you found a little pause in the day",
        "voiceover": "Aanya finds a cosy cafe corner. She takes a little pause.",
        "voiceover_segments": [
            "Aanya finds a cosy cafe corner.",
            "She takes a little pause.",
        ],
        "scenes": [
            {
                "scene_number": 1,
                "scene_type": "image_to_video",
                "visual_direction": "Aanya sits by a cafe window and lifts her coffee cup.",
                "generation_prompt": "Aanya gently lifts a ceramic coffee cup in warm window light, natural candid lifestyle cinematography.",
                "duration_seconds": 5,
            },
            {
                "scene_number": 2,
                "scene_type": "still_motion",
                "visual_direction": "Coffee close-up on a wooden cafe table.",
                "generation_prompt": "Slow push-in on an approved cafe still.",
                "duration_seconds": 5,
            },
            {
                "scene_number": 3,
                "scene_type": "still_motion",
                "visual_direction": "Aanya smiles by the cafe window.",
                "generation_prompt": "Gentle pan across an approved Aanya portrait still.",
                "duration_seconds": 5,
            },
        ],
        "caption_segments": [
            {"start_seconds": 0, "end_seconds": 3, "text": "POV: a little pause"},
            {"start_seconds": 3, "end_seconds": 7, "text": "A cosy corner and coffee"},
            {"start_seconds": 7, "end_seconds": 12, "text": "nowhere else to be"},
        ],
        "instagram_caption": "A little pause, a warm coffee and a moment to slow down. ☕",
        "youtube_title": "A Little Cafe Escape | Aanya's Lifestyle Diary",
        "youtube_description": "A cosy cafe moment from Aanya's lifestyle diary.",
        "hashtags": ["aanyasharma", "#cafediary", "lifestyle"],
        "music_mood": "Soft instrumental lo-fi piano, no vocals.",
    }


def test_validate_ideas_deduplicates_titles():
    payload = _idea_payload()
    payload["ideas"].append(dict(payload["ideas"][0]))
    result = validate_ideas(payload, 5)
    assert len(result) == 2
    assert result[0]["title"] == "A slow cafe morning"


def test_validate_script_requires_exactly_one_generated_scene():
    result = validate_script(_script_payload())
    assert len(result["scenes"]) == 3
    assert sum(s["scene_type"] == "image_to_video" for s in result["scenes"]) == 1
    assert result["hashtags"] == ["aanyasharma", "cafediary", "lifestyle"]


def test_validate_script_rejects_multiple_paid_scenes():
    payload = _script_payload()
    payload["scenes"][1]["scene_type"] = "image_to_video"
    with pytest.raises(ContentProviderError):
        validate_script(payload)


def test_validate_script_rejects_overlapping_captions():
    payload = _script_payload()
    payload["caption_segments"][1]["start_seconds"] = 2
    with pytest.raises(ContentProviderError):
        validate_script(payload)


def test_gemini_provider_generate_ideas_and_script_contract():
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        assert request.headers["x-goog-api-key"] == "test-gemini-key"
        body = json.loads(request.content)
        assert body["generationConfig"]["responseMimeType"] == "application/json"
        assert "responseSchema" in body["generationConfig"]
        if call_count == 1:
            result = _idea_payload()
        else:
            result = _script_payload()
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [{"text": json.dumps(result)}],
                        },
                        "finishReason": "STOP",
                    }
                ]
            },
        )

    async def run():
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            provider = GeminiContentProvider(
                "test-gemini-key",
                client=client,
                model="gemini-2.5-flash-lite",
            )
            ideas = await provider.generate_ideas("Recently posted: a cafe reel", count=2)
            script = await provider.create_script(ideas[0]["title"])
            return ideas, script

    ideas, script = asyncio.run(run())
    assert call_count == 2
    assert len(ideas) == 2
    assert script["youtube_title"].startswith("A Little Cafe")


def test_gemini_provider_surfaces_api_errors_without_fallback_or_second_paid_call():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, json={"error": {"message": "quota exceeded"}})

    async def run():
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            provider = GeminiContentProvider("test-gemini-key", client=client)
            with pytest.raises(ContentProviderError, match="429"):
                await provider.generate_ideas("", count=2)

    asyncio.run(run())
    assert calls == 1
