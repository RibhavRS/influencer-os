"""Async Replicate adapter for Wan 2.2 image-to-video generation."""
from typing import Any

import httpx


class ReplicateProviderError(RuntimeError):
    pass


class ReplicateVideoProvider:
    MODEL = "wan-video/wan-2.2-i2v-fast"
    BASE_URL = "https://api.replicate.com/v1"

    def __init__(
        self,
        api_token: str,
        model: str = MODEL,
        resolution: str = "480p",
        client: httpx.AsyncClient | None = None,
        api_base: str = BASE_URL,
    ) -> None:
        if not api_token or len(api_token.strip()) < 10:
            raise ValueError("A valid REPLICATE_API_TOKEN is required.")
        if model.count("/") != 1:
            raise ValueError("Replicate model must use owner/name format.")
        if resolution not in {"480p", "720p"}:
            raise ValueError("Wan 2.2 I2V Fast supports 480p or 720p.")
        self.api_token = api_token.strip()
        self.model = model
        self.resolution = resolution
        self.api_base = api_base.rstrip("/")
        self.client = client

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
            "Prefer": "wait=5",
            "Cancel-After": "5m",
        }

    @staticmethod
    def build_input(
        prompt: str,
        reference_image_url: str,
        num_frames: int = 81,
        resolution: str = "480p",
    ) -> dict[str, Any]:
        if not prompt or not prompt.strip():
            raise ValueError("Prompt cannot be blank.")
        if not reference_image_url.startswith("https://"):
            raise ValueError("Reference image must be a publicly accessible HTTPS URL.")
        if not 81 <= num_frames <= 121:
            raise ValueError("Wan 2.2 I2V Fast accepts 81–121 frames.")
        if resolution not in {"480p", "720p"}:
            raise ValueError("Resolution must be 480p or 720p.")
        return {
            "image": reference_image_url,
            "prompt": prompt.strip(),
            "go_fast": True,
            "num_frames": num_frames,
            "resolution": resolution,
            "aspect_ratio": "9:16",
            "frames_per_second": 16,
            "interpolate_output": False,
            "sample_shift": 12,
        }

    async def submit(
        self,
        prompt: str,
        reference_image_url: str,
        num_frames: int = 81,
    ) -> dict[str, Any]:
        model_owner, model_name = self.model.split("/", maxsplit=1)
        payload = {
            "input": self.build_input(
                prompt, reference_image_url, num_frames, self.resolution
            )
        }
        url = f"{self.api_base}/models/{model_owner}/{model_name}/predictions"

        async def _request(client: httpx.AsyncClient):
            return await client.post(
                url, headers=self._headers(), json=payload, timeout=45.0
            )

        if self.client:
            response = await _request(self.client)
        else:
            async with httpx.AsyncClient() as client:
                response = await _request(client)

        if response.is_error:
            raise ReplicateProviderError(
                f"Replicate create prediction failed ({response.status_code}): {response.text[:1000]}"
            )
        prediction = response.json()
        if not prediction.get("id") or not prediction.get("urls", {}).get("get"):
            raise ReplicateProviderError("Replicate returned an incomplete prediction response.")
        return {
            "provider": "replicate",
            "model": self.model,
            "prediction_id": prediction["id"],
            "status": prediction.get("status", "starting"),
            "poll_url": prediction["urls"]["get"],
            "created_at": prediction.get("created_at"),
            "resolution": self.resolution,
            "aspect_ratio": "9:16",
            "num_frames": num_frames,
            "estimated_duration_seconds": (num_frames - 1) / 16,
        }

    async def poll(self, poll_url: str) -> dict[str, Any]:
        parsed = httpx.URL(poll_url)
        if parsed.scheme != "https" or parsed.host != "api.replicate.com":
            raise ValueError("Prediction poll URL must be on api.replicate.com over HTTPS.")

        async def _request(client: httpx.AsyncClient):
            return await client.get(poll_url, headers=self._headers(), timeout=30.0)

        if self.client:
            response = await _request(self.client)
        else:
            async with httpx.AsyncClient() as client:
                response = await _request(client)

        if response.is_error:
            raise ReplicateProviderError(
                f"Replicate prediction lookup failed ({response.status_code}): {response.text[:1000]}"
            )
        prediction = response.json()
        status = prediction.get("status")
        if status not in {"starting", "processing", "succeeded", "failed", "canceled"}:
            raise ReplicateProviderError(f"Unexpected Replicate prediction status: {status!r}")
        output = prediction.get("output")
        output_url = output if isinstance(output, str) else None
        if isinstance(output, list):
            output_url = next((item for item in output if isinstance(item, str)), None)
        return {
            "provider": "replicate",
            "prediction_id": prediction.get("id"),
            "status": status,
            "output_url": output_url,
            "error": prediction.get("error"),
            "started_at": prediction.get("started_at"),
            "completed_at": prediction.get("completed_at"),
            "metrics": prediction.get("metrics"),
        }
