"""Replicate video generation adapter.

Uses Alibaba Wan 3.0 via Replicate's model predictions API.
The adapter submits async jobs and returns provider prediction IDs; polling and
media persistence are handled by orchestration workers.
"""
from __future__ import annotations

from typing import Any

import httpx


class ReplicateAPIError(RuntimeError):
    """Raised when Replicate rejects or fails a prediction request."""


class ReplicateWan3Provider:
    MODEL = "alibaba/wan-3"
    BASE_URL = "https://api.replicate.com/v1"

    def __init__(
        self,
        api_token: str,
        model: str = MODEL,
        resolution: str = "480p",
        timeout_seconds: float = 45.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not api_token:
            raise ValueError("Replicate API token is required")
        if resolution not in {"480p", "720p", "1080p"}:
            raise ValueError("resolution must be 480p, 720p or 1080p")
        self.api_token = api_token
        self.model = model
        self.resolution = resolution
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
            "Prefer": "wait=1",
        }

    async def submit(
        self,
        prompt: str,
        duration_seconds: int = 5,
        reference_image_url: str | None = None,
        negative_prompt: str = "",
    ) -> dict[str, Any]:
        """Submit a prediction and return its provider ID and status.

        reference_image_url must be a provider-accessible HTTPS URL, preferably
        a short-lived signed URL from private object storage.
        """
        if not prompt or not prompt.strip():
            raise ValueError("prompt is required")
        if not 2 <= duration_seconds <= 30:
            raise ValueError("Wan 3.0 duration must be between 2 and 30 seconds")
        if reference_image_url and not reference_image_url.startswith("https://"):
            raise ValueError("reference_image_url must be an HTTPS URL")

        model_owner, model_name = self.model.split("/", maxsplit=1)
        endpoint = f"{self.BASE_URL}/models/{model_owner}/{model_name}/predictions"
        model_input: dict[str, Any] = {
            "prompt": prompt.strip(),
            "resolution": self.resolution,
            "duration": duration_seconds,
            "enable_prompt_expansion": True,
        }
        if negative_prompt:
            model_input["negative_prompt"] = negative_prompt
        if reference_image_url:
            model_input["image"] = reference_image_url

        async with httpx.AsyncClient(
            timeout=self.timeout_seconds, transport=self.transport
        ) as client:
            response = await client.post(
                endpoint, headers=self._headers(), json={"input": model_input}
            )
        return self._normalize_response(response)

    async def get_prediction(self, prediction_id: str) -> dict[str, Any]:
        """Read a prediction; call repeatedly while status is starting/processing."""
        if not prediction_id:
            raise ValueError("prediction_id is required")
        async with httpx.AsyncClient(
            timeout=self.timeout_seconds, transport=self.transport
        ) as client:
            response = await client.get(
                f"{self.BASE_URL}/predictions/{prediction_id}",
                headers=self._headers(),
            )
        return self._normalize_response(response)

    @staticmethod
    def _normalize_response(response: httpx.Response) -> dict[str, Any]:
        try:
            payload = response.json()
        except ValueError as exc:
            raise ReplicateAPIError("Replicate returned a non-JSON response") from exc

        if response.is_error:
            detail = payload.get("detail") or payload.get("error") or response.text
            raise ReplicateAPIError(
                f"Replicate API returned HTTP {response.status_code}: {detail}"
            )

        output = payload.get("output")
        return {
            "prediction_id": payload.get("id"),
            "status": payload.get("status"),
            "output": output,
            "video_url": ReplicateWan3Provider.output_url(output),
            "error": payload.get("error"),
            "created_at": payload.get("created_at"),
            "started_at": payload.get("started_at"),
            "completed_at": payload.get("completed_at"),
        }

    @staticmethod
    def output_url(output: Any) -> str | None:
        if isinstance(output, str) and output.startswith("https://"):
            return output
        if isinstance(output, list):
            for item in output:
                if isinstance(item, str) and item.startswith("https://"):
                    return item
        if isinstance(output, dict):
            for key in ("url", "video", "mp4"):
                value = output.get(key)
                if isinstance(value, str) and value.startswith("https://"):
                    return value
        return None
