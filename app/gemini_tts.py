"""Gemini Zephyr TTS adapter. Returns mono PCM WAV bytes at 24 kHz."""
from __future__ import annotations

import base64
import io
import wave

import httpx


class GeminiTTSError(RuntimeError):
    pass


class GeminiTTSProvider:
    ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.8-flash-lite-tts",
        voice: str = "Zephyr",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("Gemini API key is required.")
        self.api_key = api_key
        self.model = model
        self.voice = voice
        self.client = client

    async def synthesize(self, text: str) -> bytes:
        if not text.strip():
            raise ValueError("TTS text cannot be empty.")
        payload = {
            "model": self.model,
            "input": (
                "Read the following exact narration in a warm, friendly, natural "
                "lifestyle-creator voice. Use relaxed pacing and clear pronunciation. "
                "Do not add, remove or paraphrase any words.\n\n" + text.strip()
            ),
            "response_format": {"type": "audio"},
            "generation_config": {
                "speech_config": [{"voice": self.voice}]
            },
        }

        async def send(client: httpx.AsyncClient):
            return await client.post(
                self.ENDPOINT,
                headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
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
        body = response.json()
        try:
            pcm = base64.b64decode(body["output_audio"]["data"], validate=True)
        except (KeyError, TypeError, ValueError) as exc:
            raise GeminiTTSError("Gemini TTS response did not contain valid PCM audio.") from exc
        if not pcm:
            raise GeminiTTSError("Gemini TTS returned an empty audio segment.")

        wav_buffer = io.BytesIO()
        with wave.open(wav_buffer, "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(24000)
            wav_file.writeframes(pcm)
        return wav_buffer.getvalue()
