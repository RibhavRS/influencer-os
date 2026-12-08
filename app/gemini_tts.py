"""Gemini 3.8 Flash-Lite TTS through Vertex AI, authenticated with Cloud Run ADC."""
from __future__ import annotations

import asyncio
import base64
import io
import struct
import wave
from typing import Callable

import google.auth
import httpx
from google.auth.transport.requests import Request as GoogleAuthRequest


class GeminiTTSError(RuntimeError):
    pass


def _cloud_run_access_token() -> str:
    credentials, _ = google.auth.default(
        scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )
    if not credentials.valid or not credentials.token:
        credentials.refresh(GoogleAuthRequest())
    if not credentials.token:
        raise GeminiTTSError("Cloud Run ADC did not return an access token.")
    return credentials.token


class GeminiTTSProvider:
    """Synthesize a verbatim voiceover; output is a complete mono 24 kHz WAV."""

    def __init__(
        self,
        project_id: str,
        location: str = "global",
        model: str = "gemini-3.8-flash-lite-tts",
        voice: str = "Zephyr",
        style: str = (
            "Warm, friendly, natural Indian English lifestyle storyteller; "
            "relaxed pacing, clear pronunciation and lightly playful energy. "
            "Read the exact text; do not add, omit or paraphrase words."
        ),
        client: httpx.AsyncClient | None = None,
        token_provider: Callable[[], str] | None = None,
    ) -> None:
        if not project_id or any(char.isspace() for char in project_id):
            raise ValueError("VERTEX_PROJECT is required.")
        if location not in {"global", "us", "eu"}:
            raise ValueError("Gemini TTS location must be global, us or eu.")
        if model not in {"gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"}:
            raise ValueError("Unsupported Gemini 3.8 TTS model.")
        if not voice.strip():
            raise ValueError("TTS voice cannot be empty.")
        if len(style.encode("utf-8")) > 4000:
            raise ValueError("TTS style prompt exceeds the 4 KB limit.")

        self.project_id = project_id
        self.location = location
        self.model = model
        self.voice = voice.strip()
        self.style = style
        self.client = client
        self.token_provider = token_provider or _cloud_run_access_token

    def _url(self) -> str:
        if self.location == "global":
            host = "https://aiplatform.googleapis.com"
        elif self.location == "us":
            host = "https://aiplatform.us.rep.googleapis.com"
        else:
            host = "https://aiplatform.eu.rep.googleapis.com"
        return (
            f"{host}/v1/projects/{self.project_id}/locations/{self.location}"
            f"/publishers/google/models/{self.model}:generateContent"
        )

    async def synthesize(self, text: str) -> bytes:
        transcript = text.strip()
        if not transcript:
            raise ValueError("TTS text cannot be empty.")
        if len(transcript.encode("utf-8")) > 4000:
            raise ValueError("TTS transcript exceeds Gemini's 4 KB text limit.")

        try:
            access_token = await asyncio.to_thread(self.token_provider)
        except Exception as exc:
            raise GeminiTTSError(
                f"Could not obtain Cloud Run service identity token: {str(exc)[:500]}"
            ) from exc

        payload = {
            "contents": [{
                "role": "user",
                "parts": [{
                    "text": transcript,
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
                self._url(),
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=90.0,
            )

        try:
            if self.client is not None:
                response = await send(self.client)
            else:
                async with httpx.AsyncClient() as client:
                    response = await send(client)
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as exc:
            raise GeminiTTSError(
                f"Vertex Gemini TTS failed ({exc.response.status_code}): "
                f"{exc.response.text[:1000]}"
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise GeminiTTSError(f"Vertex Gemini TTS request failed: {str(exc)[:800]}") from exc

        try:
            candidates = body.get("candidates") or []
            parts = candidates[0].get("content", {}).get("parts", [])
            audio_part = next(
                (
                    part.get("inlineData") or part.get("inline_data")
                    for part in parts
                    if isinstance(part, dict)
                    and (part.get("inlineData") or part.get("inline_data"))
                ),
                None,
            )
            encoded = audio_part["data"]
            wav_bytes = base64.b64decode(encoded, validate=True)
            with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
                valid_audio = (
                    wav.getnchannels() == 1
                    and wav.getsampwidth() == 2
                    and wav.getframerate() == 24000
                    and wav.getnframes() > 0
                )
        except (KeyError, IndexError, TypeError, ValueError, EOFError, wave.Error) as exc:
            raise GeminiTTSError("Gemini TTS returned no valid 24 kHz mono PCM WAV.") from exc

        if not valid_audio or len(wav_bytes) > 20 * 1024 * 1024:
            raise GeminiTTSError("Gemini TTS WAV failed audio validation or exceeds 20 MB.")
        return wav_bytes
