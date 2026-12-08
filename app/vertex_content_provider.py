"""Vertex AI authentication wrapper for the canonical Gemini content provider."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from app.providers import ContentProviderError, GeminiContentProvider


def _vertex_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Convert JSON-schema lowercase types to Gemini responseSchema enum names."""
    result: dict[str, Any] = {}
    type_map = {
        "object": "OBJECT",
        "array": "ARRAY",
        "string": "STRING",
        "integer": "INTEGER",
        "number": "NUMBER",
        "boolean": "BOOLEAN",
    }
    for key, value in schema.items():
        if key == "type" and isinstance(value, str):
            result[key] = type_map.get(value.lower(), value.upper())
        elif key == "properties" and isinstance(value, dict):
            result[key] = {name: _vertex_schema(child) for name, child in value.items()}
        elif key == "items" and isinstance(value, dict):
            result[key] = _vertex_schema(value)
        else:
            result[key] = value
    return result


class VertexContentProvider(GeminiContentProvider):
    """Use Cloud Run's service account instead of storing an API key."""

    def __init__(
        self,
        project: str,
        location: str,
        model: str,
        max_output_tokens: int = 1800,
        client: httpx.AsyncClient | None = None,
        token_provider=None,
    ) -> None:
        if not project:
            raise ValueError("VERTEX_PROJECT is required for Vertex content generation.")
        if not 512 <= max_output_tokens <= 4096:
            raise ValueError("LLM_MAX_OUTPUT_TOKENS must be between 512 and 4096.")
        self.api_key = ""
        self.model = model
        self.max_output_tokens = max_output_tokens
        self.client = client
        self.vertex_project = project
        self.vertex_location = location or "global"
        self.token_provider = token_provider

        host = (
            "https://aiplatform.googleapis.com"
            if self.vertex_location == "global"
            else f"https://{self.vertex_location}-aiplatform.googleapis.com"
        )
        self.url = (
            f"{host}/v1/projects/{self.vertex_project}/locations/{self.vertex_location}"
            f"/publishers/google/models/{self.model}:generateContent"
        )

    def _service_account_token(self) -> str:
        import google.auth
        from google.auth.transport.requests import Request

        credentials, _ = google.auth.default(
            scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        if not credentials.valid:
            credentials.refresh(Request())
        if not credentials.token:
            raise ContentProviderError("Cloud Run service identity returned no access token.")
        return credentials.token

    async def _headers(self) -> dict[str, str]:
        token = self.token_provider() if self.token_provider else await asyncio.to_thread(
            self._service_account_token
        )
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    async def _generate_json(
        self,
        prompt: str,
        schema: dict[str, Any],
    ) -> dict[str, Any]:
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.75,
                "maxOutputTokens": self.max_output_tokens,
                "responseMimeType": "application/json",
                "responseSchema": _vertex_schema(schema),
            },
        }

        async def send(client: httpx.AsyncClient):
            return await client.post(
                self.url,
                headers=await self._headers(),
                json=body,
                timeout=45.0,
            )

        try:
            if self.client:
                response = await send(self.client)
            else:
                async with httpx.AsyncClient() as client:
                    response = await send(client)
            response.raise_for_status()
            data = response.json()
        except ContentProviderError:
            raise
        except httpx.HTTPStatusError as exc:
            raise ContentProviderError(
                f"Vertex AI request failed (HTTP {exc.response.status_code})."
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise ContentProviderError(f"Vertex AI request failed: {str(exc)[:500]}") from exc

        candidates = data.get("candidates", [])
        if not candidates:
            raise ContentProviderError("Vertex AI returned no candidate.")
        candidate = candidates[0]
        if candidate.get("finishReason") == "MAX_TOKENS":
            raise ContentProviderError("Vertex AI response reached the output token limit.")
        parts = candidate.get("content", {}).get("parts", [])
        raw_text = "".join(
            part.get("text", "") for part in parts if isinstance(part, dict)
        )
        if not raw_text:
            raise ContentProviderError("Vertex AI response contained no JSON text.")
        import json
        try:
            decoded = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise ContentProviderError("Vertex AI returned malformed JSON.") from exc
        if not isinstance(decoded, dict):
            raise ContentProviderError("Vertex AI JSON response was not an object.")
        return decoded

    async def generate_audio(
        self,
        text: str,
        model: str,
        voice: str = "Zephyr",
        style: str = "Warm, friendly, natural Indian English lifestyle storyteller.",
    ) -> bytes:
        """Synthesize exact text to a WAV file using Vertex Gemini 3.8 Flash TTS."""
        import base64
        import io
        import wave

        if not text or not text.strip():
            raise ValueError("TTS text cannot be empty.")
        if not model.startswith("gemini-3.8-") or not model.endswith("-tts"):
            raise ValueError("Vertex TTS must use a Gemini 3.8 TTS model.")
        if not voice or len(voice) > 80:
            raise ValueError("TTS voice is invalid.")

        host = (
            "https://aiplatform.googleapis.com"
            if self.vertex_location == "global"
            else f"https://aiplatform.{self.vertex_location}.rep.googleapis.com"
        )
        url = (
            f"{host}/v1/projects/{self.vertex_project}/locations/{self.vertex_location}"
            f"/publishers/google/models/{model}:generateContent"
        )
        request_body = {
            "contents": [{
                "role": "user",
                "parts": [{
                    "text": text.strip(),
                    "speechMetadata": {"style": style},
                }],
            }],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"voice": voice}},
            },
        }

        async def send(client: httpx.AsyncClient):
            return await client.post(
                url,
                headers=await self._headers(),
                json=request_body,
                timeout=120.0,
            )

        try:
            if self.client:
                response = await send(self.client)
            else:
                async with httpx.AsyncClient() as client:
                    response = await send(client)
            response.raise_for_status()
            data = response.json()
        except ContentProviderError:
            raise
        except httpx.HTTPStatusError as exc:
            raise ContentProviderError(
                f"Vertex TTS failed (HTTP {exc.response.status_code})."
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise ContentProviderError(f"Vertex TTS request failed: {str(exc)[:500]}") from exc

        candidates = data.get("candidates", [])
        if not candidates:
            raise ContentProviderError("Vertex TTS returned no candidate.")
        parts = candidates[0].get("content", {}).get("parts", [])
        audio_part = next(
            (part.get("inlineData") for part in parts
             if isinstance(part, dict) and isinstance(part.get("inlineData"), dict)),
            None,
        )
        if not audio_part or not audio_part.get("data"):
            raise ContentProviderError("Vertex TTS response contained no audio data.")
        try:
            audio = base64.b64decode(audio_part["data"], validate=True)
        except (ValueError, TypeError) as exc:
            raise ContentProviderError("Vertex TTS returned invalid base64 audio.") from exc
        # Gemini 3.8 Flash TTS unary GenerateContent returns a complete WAV (PCM,
        # 24 kHz mono). Do not wrap it again: validate the RIFF header and stream.
        if not audio.startswith(b"RIFF") or b"WAVE" not in audio[:16]:
            raise ContentProviderError("Vertex Gemini 3.8 TTS response was not a complete WAV file.")
        try:
            with wave.open(io.BytesIO(audio), "rb") as wav_file:
                if wav_file.getnchannels() != 1 or wav_file.getsampwidth() != 2 or wav_file.getframerate() != 24000:
                    raise ContentProviderError("Vertex TTS WAV must be mono 16-bit PCM at 24 kHz.")
                if wav_file.getnframes() <= 0:
                    raise ContentProviderError("Vertex TTS WAV contains no audio frames.")
        except wave.Error as exc:
            raise ContentProviderError("Vertex TTS returned an unreadable WAV file.") from exc
        return audio

