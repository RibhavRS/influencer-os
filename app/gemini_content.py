"""Gemini content planning and script generation via the Developer REST API.

The free tier may use submitted content to improve Google products. Only
fictional Aanya scripts and non-sensitive creator prompts should be sent.
"""
from __future__ import annotations

import json
from typing import Any

import httpx


class GeminiContentError(RuntimeError):
    pass


class GeminiContentProvider:
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.8-flash",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("Gemini API key is required.")
        if not model or "/" in model:
            raise ValueError("Gemini model must be a model ID, not a URL.")
        self.api_key = api_key
        self.model = model
        self.client = client

    async def _generate_json(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        if not prompt.strip():
            raise ValueError("Prompt cannot be empty.")
        url = f"{self.BASE_URL}/{self.model}:generateContent"
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": schema,
                "temperature": 0.75,
            },
        }

        async def send(client: httpx.AsyncClient):
            return await client.post(
                url,
                params={"key": self.api_key},
                json=payload,
                timeout=60.0,
            )

        if self.client is not None:
            response = await send(self.client)
        else:
            async with httpx.AsyncClient() as client:
                response = await send(client)

        if response.is_error:
            raise GeminiContentError(
                f"Gemini content request failed ({response.status_code}): {response.text[:1200]}"
            )
        body = response.json()
        try:
            text = body["candidates"][0]["content"]["parts"][0]["text"]
            result = json.loads(text)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise GeminiContentError("Gemini returned no valid structured JSON content.") from exc
        if not isinstance(result, dict):
            raise GeminiContentError("Gemini structured output must be a JSON object.")
        return result

    async def create_ideas(self, recent_topics: list[str] | None = None) -> list[dict[str, str]]:
        recent = recent_topics or []
        schema = {
            "type": "OBJECT",
            "properties": {
                "ideas": {
                    "type": "ARRAY",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "idea": {"type": "STRING"},
                            "hook": {"type": "STRING"},
                            "format": {"type": "STRING"},
                            "reason": {"type": "STRING"},
                        },
                        "required": ["idea", "hook", "format", "reason"],
                    },
                }
            },
            "required": ["ideas"],
        }
        prompt = (
            "Act as the creative producer for Aanya Sharma, a fictional AI-generated "
            "lifestyle creator. Return exactly five distinct short-form video ideas for "
            "Instagram Reels and YouTube Shorts. Themes: cafes, fashion, travel, slow "
            "living and relatable everyday moments. Each idea must be feasible to create "
            "with one 5-second image-to-video scene plus still-image motion and licensed "
            "B-roll. Avoid fake claims that Aanya visited a real venue or used a product. "
            "Make each hook compelling in the first two seconds. Do not repeat these recent "
            f"topics: {json.dumps(recent)}. Return only the requested structured JSON array."
        )
        result = await self._generate_json(prompt, schema)
        ideas = result.get("ideas")
        if not isinstance(ideas, list):
            raise GeminiContentError("Gemini ideas response must include an ideas array.")
        if len(ideas) != 5 or not all(
            isinstance(item, dict) and all(isinstance(item.get(k), str) for k in
                                           ("idea", "hook", "format", "reason"))
            for item in ideas
        ):
            raise GeminiContentError("Gemini ideas must contain exactly five complete idea objects.")
        return ideas

    async def create_script(self, idea: str) -> str:
        schema = {
            "type": "OBJECT",
            "properties": {
                "hook": {"type": "STRING"},
                "voiceover_segments": {"type": "ARRAY", "items": {"type": "STRING"}},
                "scene_prompts": {"type": "ARRAY", "items": {"type": "STRING"}},
                "instagram_caption": {"type": "STRING"},
                "youtube_title": {"type": "STRING"},
                "youtube_description": {"type": "STRING"},
                "hashtags": {"type": "ARRAY", "items": {"type": "STRING"}},
            },
            "required": [
                "hook", "voiceover_segments", "scene_prompts",
                "instagram_caption", "youtube_title", "youtube_description", "hashtags",
            ],
        }
        prompt = (
            "Write a production-ready 15–20 second short-video package for Aanya Sharma, "
            "a fictional AI-generated lifestyle creator. The selected idea is: "
            f"{idea!r}. Produce 3–5 short voiceover segments with natural spoken English, "
            "warm friendly conversational energy and a gentle playful tone. Each segment "
            "must be a complete phrase or sentence suitable for separate TTS rendering "
            "with precise phrase-level caption timing. Keep spoken copy concise and avoid "
            "claims about real people, venues or experiences. Scene prompts must describe "
            "Aanya consistently using the supplied master reference image; specify a "
            "single simple action per scene and vertical 9:16 framing. Do not include "
            "captions or typography in generated scenes. Provide platform-specific post "
            "copy and relevant hashtags. Return JSON only."
        )
        result = await self._generate_json(prompt, schema)
        segments = result.get("voiceover_segments")
        scenes = result.get("scene_prompts")
        if not (
            isinstance(result.get("hook"), str)
            and isinstance(segments, list) and 3 <= len(segments) <= 5
            and all(isinstance(line, str) and line.strip() for line in segments)
            and isinstance(scenes, list) and 1 <= len(scenes) <= 5
            and all(isinstance(line, str) and line.strip() for line in scenes)
        ):
            raise GeminiContentError("Gemini script does not satisfy the required scene/voiceover structure.")
        required_strings = ("instagram_caption", "youtube_title", "youtube_description")
        if not all(isinstance(result.get(key), str) for key in required_strings):
            raise GeminiContentError("Gemini script is missing platform metadata.")
        if not isinstance(result.get("hashtags"), list):
            raise GeminiContentError("Gemini script hashtags must be an array.")
        return json.dumps(result, ensure_ascii=False)
