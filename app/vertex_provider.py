"""Vertex AI Gemini provider for scripts, daily ideas and voiceover.

Uses Cloud Run Application Default Credentials (service account identity).
No API keys or downloaded service-account JSON are required.
"""
from __future__ import annotations

import asyncio
import base64
import json
from typing import Any

import google.auth
from google.auth.transport.requests import Request
import httpx


class VertexProviderError(RuntimeError):
    pass


class VertexGeminiProvider:
    CLOUD_SCOPE = "https://www.googleapis.com/auth/cloud-platform"

    def __init__(
        self,
        project_id: str,
        location: str = "global",
        text_model: str = "gemini-3.8-flash",
        tts_model: str = "gemini-3.8-flash-tts",
        voice: str = "Zephyr",
        style: str = "Warm, friendly, natural Indian English lifestyle storyteller; calm, lightly playful, conversational pacing.",
        client: httpx.AsyncClient | None = None,
        token_provider=None,
    ) -> None:
        if not project_id:
            raise ValueError("GOOGLE_CLOUD_PROJECT is required for Vertex AI.")
        if location not in {"global", "us", "eu"}:
            raise ValueError("Vertex AI location must be global, us or eu.")
        self.project_id = project_id
        self.location = location
        self.text_model = text_model
        self.tts_model = tts_model
        self.voice = voice
        self.style = style
        self.client = client
        self.token_provider = token_provider
        self._credentials = None

    @property
    def api_host(self) -> str:
        if self.location == "global":
            return "https://aiplatform.googleapis.com"
        return f"https://aiplatform.{self.location}.rep.googleapis.com"

    def _model_url(self, model: str) -> str:
        return (
            f"{self.api_host}/v1/projects/{self.project_id}/locations/"
            f"{self.location}/publishers/google/models/{model}:generateContent"
        )

    async def _access_token(self) -> str:
        if self.token_provider is not None:
            token = self.token_provider()
            if asyncio.iscoroutine(token):
                token = await token
            return str(token)

        def refresh_token() -> str:
            if self._credentials is None:
                self._credentials, _ = google.auth.default(scopes=[self.CLOUD_SCOPE])
            if not self._credentials.valid:
                self._credentials.refresh(Request())
            if not self._credentials.token:
                raise VertexProviderError("Cloud Run service account did not return an access token.")
            return self._credentials.token

        return await asyncio.to_thread(refresh_token)

    async def _generate(self, model: str, body: dict[str, Any]) -> dict[str, Any]:
        token = await self._access_token()
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

        async def send(client: httpx.AsyncClient):
            return await client.post(
                self._model_url(model),
                headers=headers,
                json=body,
                timeout=90.0,
            )

        if self.client is not None:
            response = await send(self.client)
        else:
            async with httpx.AsyncClient() as client:
                response = await send(client)

        try:
            payload = response.json()
        except ValueError as exc:
            raise VertexProviderError("Vertex AI returned a non-JSON response.") from exc
        if response.is_error:
            message = payload.get("error", {}).get("message") or response.text[:1000]
            raise VertexProviderError(f"Vertex AI HTTP {response.status_code}: {message}")
        return payload

    @staticmethod
    def _text_from_response(payload: dict[str, Any]) -> str:
        candidates = payload.get("candidates") or []
        if not candidates:
            raise VertexProviderError("Gemini returned no candidates.")
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
        if not text.strip():
            raise VertexProviderError("Gemini returned an empty text response.")
        return text.strip()

    async def create_idea(self, recent_topics: list[str] | None = None) -> str:
        recent = ", ".join((recent_topics or [])[:20]) or "none supplied"
        prompt = (
            "You are the content strategist for Aanya Sharma, a fictional AI-generated "
            "lifestyle creator. Propose exactly one fresh, easy-to-produce 15-20 second "
            "vertical Reel/Short idea for a new India-based lifestyle account. Themes: "
            "cafes, everyday routines, fashion, travel and small personal moments. "
            "Avoid repeating recent topics. Recent topics: " + recent + ". "
            "Return only JSON with keys: title, concept, audience_hook, production_notes, "
            "estimated_scene_count. Do not invent real visits, endorsements or factual personal experiences."
        )
        payload = await self._generate(
            self.text_model,
            {
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "temperature": 0.8,
                    "maxOutputTokens": 600,
                },
            },
        )
        text = self._text_from_response(payload)
        try:
            idea = json.loads(text)
        except json.JSONDecodeError as exc:
            raise VertexProviderError("Gemini idea response was not valid JSON.") from exc
        if not isinstance(idea, dict) or not idea.get("title") or not idea.get("concept"):
            raise VertexProviderError("Gemini idea response is missing title or concept.")
        return json.dumps(idea, ensure_ascii=False)

    async def create_script(self, idea: str) -> str:
        prompt = f"""
Create a production-ready short-form video script for Aanya Sharma, a fictional AI-generated lifestyle creator.
Idea: {idea}

Constraints:
- 15–20 seconds total, vertical 9:16.
- Voiceover-led; do not require lip-sync or on-camera dialogue.
- Write natural, warm, lightly playful English suitable for Indian lifestyle viewers.
- Keep narration to about 30–42 words.
- The video generator produces one 5-second image-to-video scene per call; plan 3–4 visually coherent scenes.
- Every scene must include a clear visual prompt that can use Aanya's reference portrait, one action only, camera movement, setting, light and mood.
- Do not ask the generator to render text, logos or captions into the scene.
- Captions will be burned into the video separately.
- Be transparent: do not present fabricated real-world brand endorsements or actual personal events as facts.

Return only JSON with this exact structure:
{{
  "hook": "short opening hook",
  "voiceover": "complete narration",
  "scenes": [
    {{"scene_number": 1, "visual_prompt": "visual instruction", "voiceover_segment": "spoken words for this segment", "caption": "short readable caption"}}
  ],
  "instagram_caption": "Instagram post caption",
  "youtube_title": "Shorts title",
  "youtube_description": "YouTube description",
  "hashtags": ["tag1", "tag2"],
  "music_mood": "instrumental style suggestion"
}}
"""
        payload = await self._generate(
            self.text_model,
            {
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "temperature": 0.7,
                    "maxOutputTokens": 2200,
                },
            },
        )
        text = self._text_from_response(payload)
        try:
            script = json.loads(text)
        except json.JSONDecodeError as exc:
            raise VertexProviderError("Gemini script response was not valid JSON.") from exc
        if not isinstance(script, dict):
            raise VertexProviderError("Gemini script response must be a JSON object.")
        voiceover = script.get("voiceover", "")
        scenes = script.get("scenes", [])
        if not isinstance(voiceover, str) or not voiceover.strip():
            raise VertexProviderError("Gemini script is missing voiceover text.")
        if not isinstance(scenes, list) or not 3 <= len(scenes) <= 4:
            raise VertexProviderError("Gemini script must contain three or four scenes.")
        for scene in scenes:
            if not isinstance(scene, dict) or not scene.get("visual_prompt") or not scene.get("caption"):
                raise VertexProviderError("Each scene needs visual_prompt and caption.")
        return json.dumps(script, ensure_ascii=False)

    async def generate_voiceover(self, text: str) -> tuple[bytes, str]:
        if not text or not text.strip():
            raise ValueError("Voiceover text cannot be blank.")
        payload = await self._generate(
            self.tts_model,
            {
                "contents": [{
                    "role": "user",
                    "parts": [{
                        "text": text.strip(),
                        "speechMetadata": {"style": self.style},
                    }],
                }],
                "generationConfig": {
                    "responseModalities": ["AUDIO"],
                    "speechConfig": {"voiceConfig": {"voice": self.voice}},
                },
            },
        )
        candidates = payload.get("candidates") or []
        if not candidates:
            raise VertexProviderError("Gemini TTS returned no candidates.")
        parts = candidates[0].get("content", {}).get("parts", [])
        audio_part = next(
            (part.get("inlineData") or part.get("inline_data") for part in parts
             if isinstance(part, dict) and (part.get("inlineData") or part.get("inline_data"))),
            None,
        )
        if not audio_part or not audio_part.get("data"):
            raise VertexProviderError("Gemini TTS response did not include audio data.")
        try:
            audio_bytes = base64.b64decode(audio_part["data"], validate=True)
        except (ValueError, TypeError) as exc:
            raise VertexProviderError("Gemini TTS returned invalid base64 audio.") from exc
        mime_type = audio_part.get("mimeType") or audio_part.get("mime_type") or "audio/wav"
        if not audio_bytes.startswith(b"RIFF") or b"WAVE" not in audio_bytes[:16]:
            raise VertexProviderError("Gemini TTS audio was not a valid WAV payload.")
        return audio_bytes, mime_type
