"""Gemini 3.8 Flash TTS adapter using the documented generateContent API.

Returns the model's complete WAV payload (16-bit PCM, mono, 24 kHz).
"""
from __future__ import annotations

import base64
import httpx


class GeminiTTSError(RuntimeError):
    pass


class GeminiTTSProvider:
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.8-flash-tts",
        voice: str = "Zephyr",
        style: str = (
            "Warm, friendly, natural Indian English lifestyle storyteller; "
            "relaxed pacing, clear pronunciation and lightly playful energy. "
            "Read the exact text; do not add or paraphrase words."
        ),
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("Gemini API key is required.")
        if not model or "/" in model:
            raise ValueError("TTS model must be a Gemini model ID.")
        if not voice.strip():
            raise ValueError("TTS voice cannot be empty.")
        self.api_key = api_key.strip()
        self.model = model
        self.voice = voice.strip()
        self.style = style
        self.client = client

    async def synthesize(self, text: str) -> bytes:
        if not text or not text.strip():
            raise ValueError("TTS text cannot be empty.")

        url = f"{self.BASE_URL}/{self.model}:generateContent"
        payload = {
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
        }

        async def send(client: httpx.AsyncClient):
            return await client.post(
                url,
                params={"key": self.api_key},
                headers={"Content-Type": "application/json"},
                json=payload,
                timeout=120.0,
            )

        if self.client is not None:
            response = await send(self.client)
        else:
            async with httpx.AsyncClient() as client:
                response = await send(client)

        if response.is_error:
            raise GeminiTTSError(
                f"Gemini TTS request failed ({response.status_code}): {response.text[:1200]}"
            )
        try:
            body = response.json()
            candidates = body.get("candidates") or []
            parts = candidates[0].get("content", {}).get("parts", [])
            audio_part = next(
                (part.get("inlineData") or part.get("inline_data") for part in parts
                 if isinstance(part, dict) and (part.get("inlineData") or part.get("inline_data"))),
                None,
            )
            encoded = audio_part["data"]
            wav_bytes = base64.b64decode(encoded, validate=True)
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise GeminiTTSError("Gemini TTS returned no valid inline audio data.") from exc

        if not wav_bytes.startswith(b"RIFF") or b"WAVE" not in wav_bytes[:16]:
            raise GeminiTTSError("Gemini TTS response was not a complete WAV file.")
        return wav_bytes
