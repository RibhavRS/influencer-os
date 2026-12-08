"""Content-provider adapters for Aanya's ideation and scripting stages.

Use only non-sensitive public-facing creator content with the Gemini free tier:
Google's published pricing notes that free-tier prompts may be used to improve
Google products. Change the provider or tier if that data policy is unsuitable.
"""
from __future__ import annotations

import json
from typing import Any, Protocol

import httpx

from app.config import settings


class ContentProviderError(RuntimeError):
    pass


class ContentProvider(Protocol):
    async def generate_ideas(self, context: str, count: int = 5) -> list[dict[str, Any]]: ...
    async def create_script(self, idea: str) -> dict[str, Any]: ...


IDEA_SCHEMA = {
    "type": "object",
    "properties": {
        "ideas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "angle": {"type": "string"},
                    "hook": {"type": "string"},
                    "content_pillar": {"type": "string"},
                    "why_it_fits": {"type": "string"},
                },
                "required": ["title", "angle", "hook", "content_pillar", "why_it_fits"],
            },
        }
    },
    "required": ["ideas"],
}


SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "hook": {"type": "string"},
        "voiceover": {"type": "string"},
        "voiceover_segments": {"type": "array", "items": {"type": "string"}},
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "scene_number": {"type": "integer"},
                    "scene_type": {"type": "string"},
                    "visual_direction": {"type": "string"},
                    "generation_prompt": {"type": "string"},
                    "duration_seconds": {"type": "integer"},
                },
                "required": [
                    "scene_number",
                    "scene_type",
                    "visual_direction",
                    "generation_prompt",
                    "duration_seconds",
                ],
            },
        },
        "caption_segments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "start_seconds": {"type": "number"},
                    "end_seconds": {"type": "number"},
                    "text": {"type": "string"},
                },
                "required": ["start_seconds", "end_seconds", "text"],
            },
        },
        "instagram_caption": {"type": "string"},
        "youtube_title": {"type": "string"},
        "youtube_description": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
        "music_mood": {"type": "string"},
    },
    "required": [
        "hook",
        "voiceover",
        "voiceover_segments",
        "scenes",
        "caption_segments",
        "instagram_caption",
        "youtube_title",
        "youtube_description",
        "hashtags",
        "music_mood",
    ],
}


def _gemini_response_schema(schema: dict[str, Any]) -> dict[str, Any]:
    type_map = {
        "object": "OBJECT",
        "array": "ARRAY",
        "string": "STRING",
        "integer": "INTEGER",
        "number": "NUMBER",
        "boolean": "BOOLEAN",
    }
    converted: dict[str, Any] = {}
    for key, value in schema.items():
        if key == "type" and isinstance(value, str):
            converted[key] = type_map.get(value.lower(), value.upper())
        elif key == "properties" and isinstance(value, dict):
            converted[key] = {name: _gemini_response_schema(child) for name, child in value.items()}
        elif key == "items" and isinstance(value, dict):
            converted[key] = _gemini_response_schema(value)
        else:
            converted[key] = value
    return converted


def _non_empty_string(value: Any, field: str, max_length: int = 3000) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContentProviderError(f"Gemini returned an empty or invalid '{field}'.")
    value = value.strip()
    if len(value) > max_length:
        raise ContentProviderError(f"Gemini returned an oversized '{field}'.")
    return value


def validate_ideas(payload: dict[str, Any], count: int) -> list[dict[str, str]]:
    ideas = payload.get("ideas")
    if not isinstance(ideas, list) or not ideas:
        raise ContentProviderError("Gemini did not return any ideas.")
    result = []
    seen = set()
    for item in ideas[:count]:
        if not isinstance(item, dict):
            raise ContentProviderError("Gemini returned an invalid idea item.")
        cleaned = {
            key: _non_empty_string(item.get(key), key, 500)
            for key in ("title", "angle", "hook", "content_pillar", "why_it_fits")
        }
        dedupe_key = cleaned["title"].casefold()
        if dedupe_key not in seen:
            seen.add(dedupe_key)
            result.append(cleaned)
    if not result:
        raise ContentProviderError("Gemini returned no unique content ideas.")
    return result


def validate_script(payload: dict[str, Any]) -> dict[str, Any]:
    required_text = (
        "hook",
        "voiceover",
        "instagram_caption",
        "youtube_title",
        "youtube_description",
        "music_mood",
    )
    result: dict[str, Any] = {
        key: _non_empty_string(payload.get(key), key, 2000 if key != "voiceover" else 1000)
        for key in required_text
    }

    voiceover_segments = payload.get("voiceover_segments")
    if not isinstance(voiceover_segments, list) or not 2 <= len(voiceover_segments) <= 8:
        raise ContentProviderError("Voiceover must be divided into 2 to 8 exact spoken phrases.")
    cleaned_voiceover_segments = [
        _non_empty_string(phrase, "voiceover segment", 120)
        for phrase in voiceover_segments
    ]
    normalized_full = " ".join(result["voiceover"].split())
    normalized_segments = " ".join(" ".join(cleaned_voiceover_segments).split())
    if normalized_full != normalized_segments:
        raise ContentProviderError("Voiceover segments must reproduce the complete narration verbatim and in order.")

    scenes = payload.get("scenes")
    if not isinstance(scenes, list) or len(scenes) != 3:
        raise ContentProviderError("Script must contain exactly three planned scenes.")
    cleaned_scenes = []
    generated_scenes = 0
    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            raise ContentProviderError("Gemini returned an invalid scene.")
        scene_type = _non_empty_string(scene.get("scene_type"), "scene_type", 40)
        if scene_type not in {"image_to_video", "still_motion", "licensed_broll"}:
            raise ContentProviderError(f"Unsupported scene_type: {scene_type}")
        duration = scene.get("duration_seconds")
        if not isinstance(duration, int) or not 1 <= duration <= 20:
            raise ContentProviderError("Scene duration must be an integer from 1 to 20 seconds.")
        cleaned_scenes.append({
            "scene_number": index,
            "scene_type": scene_type,
            "visual_direction": _non_empty_string(scene.get("visual_direction"), "visual_direction", 500),
            "generation_prompt": _non_empty_string(scene.get("generation_prompt"), "generation_prompt", 1200),
            "duration_seconds": duration,
        })
        if scene_type == "image_to_video":
            generated_scenes += 1
    if generated_scenes != 1:
        raise ContentProviderError("The budget policy requires exactly one generated video scene per Short.")

    captions = payload.get("caption_segments")
    if not isinstance(captions, list) or not 2 <= len(captions) <= 12:
        raise ContentProviderError("Captions must contain 2 to 12 timed segments.")
    cleaned_captions = []
    previous_end = -1.0
    for item in captions:
        if not isinstance(item, dict):
            raise ContentProviderError("Gemini returned an invalid caption segment.")
        start, end = item.get("start_seconds"), item.get("end_seconds")
        if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
            raise ContentProviderError("Caption timestamps must be numeric.")
        if start < 0 or end <= start or start < previous_end:
            raise ContentProviderError("Caption timestamps must be ordered and non-overlapping.")
        cleaned_captions.append({
            "start_seconds": float(start),
            "end_seconds": float(end),
            "text": _non_empty_string(item.get("text"), "caption text", 90),
        })
        previous_end = float(end)

    hashtags = payload.get("hashtags")
    if not isinstance(hashtags, list) or len(hashtags) > 12:
        raise ContentProviderError("Hashtags must be a list of at most 12 items.")
    result["voiceover_segments"] = cleaned_voiceover_segments
    result["scenes"] = cleaned_scenes
    result["caption_segments"] = cleaned_captions
    result["hashtags"] = [
        _non_empty_string(tag, "hashtag", 40).lstrip("#") for tag in hashtags
    ]
    return result


class StubScriptProvider:
    """Deterministic local-free fallback for tests and cloud smoke tests."""

    async def generate_ideas(self, context: str, count: int = 5) -> list[dict[str, str]]:
        seeds = [
            ("A slow cafe morning", "Aanya takes a quiet coffee break", "POV: you found a little pause in the day", "cafes"),
            ("A tiny outfit refresh", "A simple everyday look with one styling detail", "One small detail made this outfit feel complete", "fashion"),
            ("A Sunday reset", "A calm routine with little home and self-care moments", "A softer start to the week", "everyday"),
            ("A city walk", "A short neighbourhood walk and small discoveries", "Sometimes the best plans are no plans", "travel"),
            ("Little things I loved", "A mini diary of three everyday details", "A few moments I want to remember", "personality"),
        ]
        return [
            {
                "title": title,
                "angle": angle,
                "hook": hook,
                "content_pillar": pillar,
                "why_it_fits": "Fits Aanya's warm, voiceover-led lifestyle diary format.",
            }
            for title, angle, hook, pillar in seeds[:count]
        ]

    async def create_script(self, idea: str) -> dict[str, Any]:
        return validate_script({
            "hook": "POV: you found a little pause in the day",
            "voiceover": "Sometimes, the best part of the day is taking a little pause. A warm coffee, a cosy corner, and nowhere else to be.",
            "voiceover_segments": [
                "Sometimes, the best part of the day is taking a little pause.",
                "A warm coffee, a cosy corner,",
                "and nowhere else to be.",
            ],
            "scenes": [
                {
                    "scene_number": 1,
                    "scene_type": "image_to_video",
                    "visual_direction": "Aanya in a cosy cafe, warm window light, candid lifestyle framing.",
                    "generation_prompt": "Aanya sits by a cafe window and gently lifts her coffee cup, subtle natural movement, warm candid lifestyle cinematography.",
                    "duration_seconds": 5,
                },
                {
                    "scene_number": 2,
                    "scene_type": "still_motion",
                    "visual_direction": "Close-up of coffee and a book on the table.",
                    "generation_prompt": "Use an approved cafe still and apply a slow, subtle camera push-in.",
                    "duration_seconds": 5,
                },
                {
                    "scene_number": 3,
                    "scene_type": "still_motion",
                    "visual_direction": "Aanya smiles softly in the cafe, natural and unposed.",
                    "generation_prompt": "Use an approved Aanya reference still and apply a gentle pan.",
                    "duration_seconds": 5,
                },
            ],
            "caption_segments": [
                {"start_seconds": 0, "end_seconds": 3, "text": "POV: you found a little pause"},
                {"start_seconds": 3, "end_seconds": 7, "text": "A coffee, a cosy corner"},
                {"start_seconds": 7, "end_seconds": 12, "text": "and nowhere else to be"},
            ],
            "instagram_caption": "A little pause, a warm coffee and a moment to slow down. ☕✨",
            "youtube_title": "A Little Cafe Escape ☕ | Aanya's Lifestyle Diary",
            "youtube_description": "A cosy little cafe moment from Aanya's lifestyle diary. ☕",
            "hashtags": ["aanyasharma", "lifestyle", "cafediary", "minivlog"],
            "music_mood": "Soft instrumental lo-fi, warm piano and light brushed percussion, no vocals.",
        })


class GeminiContentProvider:
    """Gemini REST adapter for structured daily ideas and Short scripts."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash-lite",
        max_output_tokens: int = 1800,
        client: httpx.AsyncClient | None = None,
        api_base: str = BASE_URL,
    ):
        if not api_key:
            raise ValueError("Gemini API key is required.")
        if not model.startswith("gemini-"):
            raise ValueError("Unexpected Gemini model identifier.")
        self.api_key = api_key
        self.model = model
        self.max_output_tokens = max_output_tokens
        self.api_base = api_base.rstrip("/")
        self.client = client

    async def _generate_json(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.api_base}/{self.model}:generateContent"
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.75,
                "maxOutputTokens": self.max_output_tokens,
                "responseMimeType": "application/json",
                "responseSchema": _gemini_response_schema(schema),
            },
        }

        async def _request(client: httpx.AsyncClient):
            return await client.post(
                url,
                headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                json=body,
                timeout=45.0,
            )

        try:
            if self.client:
                response = await _request(self.client)
            else:
                async with httpx.AsyncClient() as client:
                    response = await _request(client)
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPStatusError as exc:
            raise ContentProviderError(
                f"Gemini request failed ({exc.response.status_code}): {exc.response.text[:800]}"
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise ContentProviderError(f"Gemini request failed: {str(exc)[:800]}") from exc

        candidates = data.get("candidates", [])
        if not candidates:
            raise ContentProviderError("Gemini returned no candidate.")
        parts = candidates[0].get("content", {}).get("parts", [])
        raw_text = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
        if not raw_text:
            raise ContentProviderError("Gemini response contained no JSON text.")
        try:
            decoded = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise ContentProviderError("Gemini returned malformed JSON.") from exc
        if not isinstance(decoded, dict):
            raise ContentProviderError("Gemini JSON response was not an object.")
        return decoded

    async def generate_ideas(self, context: str, count: int = 5) -> list[dict[str, str]]:
        if not 1 <= count <= 5:
            raise ValueError("Idea count must be between 1 and 5.")
        prompt = f"""
You are the content strategist for Aanya Sharma, a fictional, AI-created lifestyle creator.
Audience: young adults who enjoy warm, relatable everyday lifestyle diaries.
Pillars: cafes, everyday routines, fashion, low-key travel, personality-led mini-vlogs.
Style: warm, sincere, modern, lightly playful, not generic motivational content.
Avoid repeating the same hook. Keep ideas filmable with one 5-second AI image-to-video scene
plus two still-image motion/B-roll scenes. Do not claim these are trending or based on real-time
trend research; this planning call has no live trend feed.

Context and recently covered subjects:
{context[:3000]}

Return exactly {count} distinct idea options. Each must have a specific angle and a scroll-stopping
opening hook. Make concepts practical for a 15-second vertical Reel/Short.
""".strip()
        result = await self._generate_json(prompt, IDEA_SCHEMA)
        return validate_ideas(result, count)

    async def create_script(self, idea: str) -> dict[str, Any]:
        prompt = f"""
Create a production-ready 15-second vertical Reel/YouTube Short script for Aanya Sharma,
a fictional AI-created lifestyle personality. The selected idea is:
{idea}

Voiceover-led, no lip-sync. Sound warm, candid, natural and conversational, not like an ad.
Plan exactly 3 scenes totalling about 15 seconds:
- exactly one image_to_video scene, exactly 5 seconds, with Aanya's approved portrait as reference;
- two still_motion scenes that can be produced from approved stills with FFmpeg pan/zoom.
Divide the complete voiceover into 3–5 natural phrase segments in voiceover_segments. When joined
with single spaces, voiceover_segments must reproduce voiceover verbatim, with no omitted or
added words. Each phrase should be short enough to display as one or two subtitle lines.
Caption segments are a display guide only; their exact timing will be calculated from each phrase's
real TTS audio duration. The generated scene prompt must describe visual action only; no dialogue,
written text, subtitles, brand logos or fake UI. Do not claim real events as fact.
Give separate platform metadata, concise and natural. Music mood is an instruction only; no music
track is being selected in this step.
""".strip()
        result = await self._generate_json(prompt, SCRIPT_SCHEMA)
        return validate_script(result)


def get_content_provider():
    if settings.llm_provider == "gemini":
        return GeminiContentProvider(
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            max_output_tokens=settings.llm_max_output_tokens,
        )
    return StubScriptProvider()
