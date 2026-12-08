"""Gemini-backed idea and script generation with strict JSON validation."""

from __future__ import annotations

import json
from typing import Any

import httpx


IDEA_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "title": {"type": "STRING"},
        "content_pillar": {
            "type": "STRING",
            "enum": ["cafe", "everyday_lifestyle", "fashion", "travel", "routine"],
        },
        "concept": {"type": "STRING"},
        "hook": {"type": "STRING"},
        "hero_scene_prompt": {"type": "STRING"},
        "why_it_works": {"type": "STRING"},
    },
    "required": ["title", "content_pillar", "concept", "hook", "hero_scene_prompt", "why_it_works"],
}

SCRIPT_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "hook": {"type": "STRING"},
        "voiceover": {"type": "STRING"},
        "hero_scene_prompt": {"type": "STRING"},
        "scenes": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "scene_number": {"type": "INTEGER"},
                    "visual_direction": {"type": "STRING"},
                    "duration_seconds": {"type": "INTEGER"},
                    "caption_text": {"type": "STRING"},
                },
                "required": ["scene_number", "visual_direction", "duration_seconds", "caption_text"],
            },
        },
        "instagram_caption": {"type": "STRING"},
        "youtube_title": {"type": "STRING"},
        "youtube_description": {"type": "STRING"},
        "hashtags": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
    "required": [
        "hook", "voiceover", "hero_scene_prompt", "scenes",
        "instagram_caption", "youtube_title", "youtube_description", "hashtags",
    ],
}


class ContentProviderError(RuntimeError):
    """Raised when the content provider fails or returns an invalid response."""


class GeminiContentProvider:
    """Text-only Gemini API adapter for Aanya ideation and short scripts."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.5-flash-lite",
        max_output_tokens: int = 1800,
        timeout_seconds: float = 40.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("LLM_API_KEY is required when LLM_PROVIDER=gemini.")
        if not model:
            raise ValueError("LLM_MODEL is required.")
        if not 512 <= max_output_tokens <= 4096:
            raise ValueError("LLM_MAX_OUTPUT_TOKENS must be between 512 and 4096.")
        self.api_key = api_key.strip()
        self.model = model
        self.max_output_tokens = max_output_tokens
        self.timeout_seconds = timeout_seconds
        self.client = client

    async def _generate_json(
        self,
        instruction: str,
        prompt: str,
        response_schema: dict[str, Any],
        max_output_tokens: int,
    ) -> dict[str, Any]:
        url = f"{self.BASE_URL}/{self.model}:generateContent"
        payload = {
            "systemInstruction": {
                "parts": [{
                    "text": (
                        "You are the editorial producer for Aanya Sharma, a fictional, AI-created "
                        "lifestyle personality. Keep content warm, natural, specific and voiceover-led. "
                        "Never invent verifiable real-world events, endorsements or personal claims. "
                        "Do not write dialogue for lip-sync; all spoken words are voiceover narration. "
                        + instruction
                    )
                }]
            },
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.75,
                "maxOutputTokens": min(max_output_tokens, self.max_output_tokens),
                "responseMimeType": "application/json",
                "responseSchema": response_schema,
            },
        }

        async def send(client: httpx.AsyncClient) -> httpx.Response:
            return await client.post(
                url,
                headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                json=payload,
                timeout=self.timeout_seconds,
            )

        if self.client:
            response = await send(self.client)
        else:
            async with httpx.AsyncClient() as client:
                response = await send(client)

        if response.is_error:
            raise ContentProviderError(f"Gemini API returned HTTP {response.status_code}.")

        try:
            data = response.json()
            candidate = data["candidates"][0]
            finish_reason = candidate.get("finishReason")
            if finish_reason == "MAX_TOKENS":
                raise ContentProviderError("Gemini output reached its token limit; no partial script was saved.")
            parts = candidate["content"]["parts"]
            text = "".join(part.get("text", "") for part in parts)
            parsed = json.loads(text)
        except ContentProviderError:
            raise
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ContentProviderError("Gemini returned an invalid structured JSON response.") from exc

        if not isinstance(parsed, dict):
            raise ContentProviderError("Gemini response must be a JSON object.")
        return parsed

    async def generate_idea(self, recent_ideas: list[str] | None = None) -> dict[str, Any]:
        prior = (recent_ideas or [])[:20]
        prompt = (
            "Create ONE original, practical 15–20 second vertical short-form video idea for Aanya. "
            "Choose one content pillar from cafe, everyday_lifestyle, fashion, travel, routine. "
            "Make it visually achievable with one 5-second AI-generated hero clip plus simple "
            "supporting shots that can be made from approved stills or licensed B-roll. "
            "Do not claim this is trending unless trend evidence was supplied. "
            f"Recent ideas to avoid repeating: {json.dumps(prior, ensure_ascii=False)}. "
            "Keep the hero scene prompt focused on a single clear action and preserve the fictional "
            "character's appearance from the reference image."
        )
        result = await self._generate_json(
            instruction="Generate an idea brief, not a full script.",
            prompt=prompt,
            response_schema=IDEA_SCHEMA,
            max_output_tokens=700,
        )
        required = ("title", "content_pillar", "concept", "hook", "hero_scene_prompt", "why_it_works")
        if any(not isinstance(result.get(key), str) or not result[key].strip() for key in required):
            raise ContentProviderError("Gemini idea response is missing required text fields.")
        if result["content_pillar"] not in {"cafe", "everyday_lifestyle", "fashion", "travel", "routine"}:
            raise ContentProviderError("Gemini returned an unsupported content pillar.")
        return result

    async def create_script(self, idea: str) -> str:
        prompt = (
            "Write the complete production script for this Aanya short-form video idea. "
            "Target 15–20 seconds. Return a concise voiceover of about 30–45 words, three or four "
            "scene directions totalling the target duration, short readable caption_text per scene, "
            "a single 5-second hero_scene_prompt suitable for Wan 2.2 image-to-video at 480p, "
            "an Instagram caption, a YouTube Shorts title and description, and a small set of relevant "
            "hashtags. The hero scene must use the supplied image as the identity reference. "
            "Do not include music suggestions or assert real experiences as fact. "
            f"Idea brief: {idea}"
        )
        result = await self._generate_json(
            instruction="Generate a publish-ready script and scene plan.",
            prompt=prompt,
            response_schema=SCRIPT_SCHEMA,
            max_output_tokens=self.max_output_tokens,
        )
        required = (
            "hook", "voiceover", "hero_scene_prompt", "scenes",
            "instagram_caption", "youtube_title", "youtube_description", "hashtags",
        )
        if any(key not in result for key in required):
            raise ContentProviderError("Gemini script response is missing required fields.")
        if not isinstance(result["scenes"], list) or not 3 <= len(result["scenes"]) <= 4:
            raise ContentProviderError("Gemini script must include three or four scenes.")
        if not isinstance(result["hashtags"], list):
            raise ContentProviderError("Gemini hashtags must be a list.")
        return json.dumps(result, ensure_ascii=False)


class StubContentProvider:
    """Deterministic no-cost fallback for CI and unconfigured environments."""

    async def generate_idea(self, recent_ideas: list[str] | None = None) -> dict[str, Any]:
        return {
            "title": "A quiet little cafe reset",
            "content_pillar": "cafe",
            "concept": "Aanya takes a small pause in a cosy cafe and enjoys the little details.",
            "hook": "Sometimes all you need is a little coffee break.",
            "hero_scene_prompt": (
                "Aanya sits beside a cafe window, gently lifts a ceramic coffee cup, "
                "soft natural afternoon light, subtle handheld camera movement, photorealistic."
            ),
            "why_it_works": "Simple, relatable lifestyle moment with a clear visual action.",
        }

    async def create_script(self, idea: str) -> str:
        return (
            "Hook: A tiny moment worth remembering.\n"
            f"Voiceover: Today, Aanya explores {idea}. "
            "Sometimes the simplest moments make the loveliest memories.\n"
            "Scenes: 1) Establishing shot 2) Detail close-up 3) Aanya enjoying the moment.\n"
            "Captions: Match the voiceover, short readable phrases."
        )


def create_content_provider(provider: str, api_key: str, model: str, max_output_tokens: int = 1800):
    if provider.lower() == "gemini":
        return GeminiContentProvider(
            api_key=api_key,
            model=model,
            max_output_tokens=max_output_tokens,
        )
    return StubContentProvider()
