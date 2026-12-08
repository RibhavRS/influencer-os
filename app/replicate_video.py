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



class ReplicateWan22I2VFastProvider(ReplicateWan3Provider):
    """Low-cost image-to-video adapter for Wan 2.2 I2V Fast.

    Replicate bills this model per output video at 480p. It requires one
    provider-accessible starting image; use a short-lived signed URL from
    private object storage rather than a public permanent asset URL.
    """

    MODEL = "wan-video/wan-2.2-i2v-fast"

    def __init__(
        self,
        api_token: str,
        resolution: str = "480p",
        timeout_seconds: float = 45.0,
        transport: httpx.AsyncBaseTransport | None = None,
        frames_per_second: int = 16,
        go_fast: bool = True,
        sample_shift: int = 12,
    ) -> None:
        if resolution not in {"480p", "720p"}:
            raise ValueError("Wan 2.2 I2V Fast supports 480p or 720p in this adapter")
        if not 5 <= frames_per_second <= 30:
            raise ValueError("frames_per_second must be between 5 and 30")
        super().__init__(
            api_token=api_token,
            model=self.MODEL,
            resolution=resolution,
            timeout_seconds=timeout_seconds,
            transport=transport,
        )
        self.frames_per_second = frames_per_second
        self.go_fast = go_fast
        self.sample_shift = sample_shift

    async def submit(
        self,
        prompt: str,
        duration_seconds: float = 5.0,
        reference_image_url: str | None = None,
        negative_prompt: str = "",
        last_image_url: str | None = None,
    ) -> dict[str, Any]:
        if not prompt or not prompt.strip():
            raise ValueError("prompt is required")
        if not reference_image_url or not reference_image_url.startswith("https://"):
            raise ValueError("Wan 2.2 I2V Fast requires an HTTPS starting image URL")
        if not 5.0 <= duration_seconds <= 7.5:
            raise ValueError("Wan 2.2 I2V Fast duration must be between 5 and 7.5 seconds")
        if last_image_url and not last_image_url.startswith("https://"):
            raise ValueError("last_image_url must be an HTTPS URL")

        num_frames = max(81, min(121, round(duration_seconds * self.frames_per_second)))
        model_input: dict[str, Any] = {
            "image": reference_image_url,
            "prompt": prompt.strip(),
            "go_fast": self.go_fast,
            "num_frames": num_frames,
            "resolution": self.resolution,
            "sample_shift": self.sample_shift,
            "frames_per_second": self.frames_per_second,
            "interpolate_output": False,
        }
        if last_image_url:
            model_input["last_image"] = last_image_url

        model_owner, model_name = self.MODEL.split("/", maxsplit=1)
        endpoint = f"{self.BASE_URL}/models/{model_owner}/{model_name}/predictions"
        async with httpx.AsyncClient(
            timeout=self.timeout_seconds, transport=self.transport
        ) as client:
            response = await client.post(
                endpoint, headers=self._headers(), json={"input": model_input}
            )
        return self._normalize_response(response)
