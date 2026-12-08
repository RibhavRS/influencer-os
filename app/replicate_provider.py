"""Asynchronous image-to-video adapter retained for legacy provider comparisons."""
from __future__ import annotations

from typing import Any

import httpx


class ReplicateProviderError(RuntimeError):
    pass


class ReplicateWanI2V:
    BASE_URL = "https://api.replicate.com/v1"

    def __init__(
        self,
        api_token: str,
        model: str = "wan-video/wan-2.2-i2v-fast",
        resolution: str = "480p",
    ):
        if not api_token:
            raise ValueError("Replicate API token is required")
        if model.count("/") != 1:
            raise ValueError("Replicate model must be owner/name")
        if resolution not in {"480p", "720p"}:
            raise ValueError("Resolution must be 480p or 720p")
        self.api_token = api_token
        self.model = model
        self.resolution = resolution

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
            "Prefer": "wait=5",
            "Cancel-After": "5m",
        }

    @staticmethod
    def build_input(
        image_url: str,
        prompt: str,
        duration_seconds: int = 5,
        seed: int | None = None,
        resolution: str = "480p",
    ) -> dict[str, Any]:
        if not image_url.startswith("https://"):
            raise ValueError("Reference image must be an HTTPS URL")
        if not prompt.strip():
            raise ValueError("Prompt cannot be empty")
        if not 5 <= duration_seconds <= 7:
            raise ValueError("Wan 2.2 I2V Fast supports 5–7 second clips in this pipeline")
        num_frames = duration_seconds * 16 + 1
        if not 81 <= num_frames <= 121:
            raise ValueError("Generated frame count is outside the model schema")
        payload: dict[str, Any] = {
            "image": image_url,
            "prompt": prompt,
            "go_fast": True,
            "num_frames": num_frames,
            "resolution": resolution,
            "aspect_ratio": "9:16",
            "frames_per_second": 16,
            "interpolate_output": False,
            "sample_shift": 12,
        }
        if seed is not None:
            payload["seed"] = seed
        return payload

    async def create_prediction(
        self,
        image_url: str,
        prompt: str,
        duration_seconds: int = 5,
        seed: int | None = None,
    ) -> dict[str, Any]:
        url = f"{self.BASE_URL}/models/{self.model}/predictions"
        body = {
            "input": self.build_input(
                image_url, prompt, duration_seconds, seed, self.resolution
            )
        }
        async with httpx.AsyncClient(timeout=45) as client:
            response = await client.post(url, headers=self._headers(), json=body)
        if response.is_error:
            raise ReplicateProviderError(
                f"Replicate create prediction failed ({response.status_code}): {response.text[:1000]}"
            )
        data = response.json()
        if not data.get("id"):
            raise ReplicateProviderError("Replicate response did not contain a prediction ID")
        return data

    async def get_prediction(self, prediction_id: str) -> dict[str, Any]:
        if not prediction_id or "/" in prediction_id:
            raise ValueError("Invalid Replicate prediction ID")
        url = f"{self.BASE_URL}/predictions/{prediction_id}"
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(url, headers=self._headers())
        if response.is_error:
            raise ReplicateProviderError(
                f"Replicate get prediction failed ({response.status_code}): {response.text[:1000]}"
            )
        return response.json()

    @staticmethod
    def output_url(prediction: dict[str, Any]) -> str | None:
        output = prediction.get("output")
        if isinstance(output, str):
            return output
        if isinstance(output, list):
            return next((item for item in output if isinstance(item, str)), None)
        return None
