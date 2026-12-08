import re
from typing import Any

import httpx


class ReplicateVideoProvider:
    """Async Replicate Wan 2.2 I2V Fast adapter for portrait Aanya scenes.

    Wan 2.2 I2V Fast is billed per output video at the selected 480p base
    setting. Keep interpolation disabled to avoid the higher priced variant.
    """

    MODEL = "wan-video/wan-2.2-i2v-fast"

    def __init__(
        self,
        api_token: str,
        model: str = MODEL,
        resolution: str = "480p",
        client: httpx.AsyncClient | None = None,
        api_base: str = "https://api.replicate.com/v1",
    ) -> None:
        if not api_token or len(api_token.strip()) < 10:
            raise ValueError("A valid REPLICATE_API_TOKEN is required.")
        if not re.fullmatch(r"[a-z0-9.-]+/[a-z0-9.-]+", model):
            raise ValueError("Replicate model must use owner/name format.")
        if model != self.MODEL:
            raise ValueError("Phase 1 supports only wan-video/wan-2.2-i2v-fast.")
        if resolution != "480p":
            raise ValueError("Phase 1 is locked to 480p to protect the monthly budget.")
        self.api_token = api_token.strip()
        self.model = model
        self.resolution = resolution
        self.api_base = api_base.rstrip("/")
        self.client = client

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
        }

    async def submit(
        self,
        prompt: str,
        reference_image_url: str,
        num_frames: int = 81,
        last_image_url: str | None = None,
        seed: int | None = None,
    ) -> dict[str, Any]:
        if not prompt.strip():
            raise ValueError("Prompt cannot be blank.")
        if not reference_image_url.startswith("https://"):
            raise ValueError("Reference image must be a provider-accessible HTTPS URL.")
        if not 81 <= num_frames <= 121:
            raise ValueError("Wan 2.2 I2V Fast accepts 81–121 frames.")
        if last_image_url and not last_image_url.startswith("https://"):
            raise ValueError("Last frame image must use HTTPS.")

        model_owner, model_name = self.model.split("/", maxsplit=1)
        model_input: dict[str, Any] = {
            "image": reference_image_url,
            "prompt": prompt.strip(),
            "go_fast": True,
            "num_frames": num_frames,
            "resolution": self.resolution,
            "aspect_ratio": "9:16",
            "frames_per_second": 16,
            "interpolate_output": False,
            "sample_shift": 12,
        }
        if last_image_url:
            model_input["last_image"] = last_image_url
        if seed is not None:
            model_input["seed"] = seed

        async def _request(client: httpx.AsyncClient):
            return await client.post(
                f"{self.api_base}/models/{model_owner}/{model_name}/predictions",
                headers=self._headers(),
                json={"input": model_input},
                timeout=45.0,
            )

        if self.client:
            response = await _request(self.client)
        else:
            async with httpx.AsyncClient() as client:
                response = await _request(client)

        response.raise_for_status()
        prediction = response.json()
        poll_url = prediction.get("urls", {}).get("get")
        if not prediction.get("id") or not poll_url:
            raise RuntimeError("Replicate returned an incomplete prediction response.")
        return {
            "provider": "replicate",
            "model": self.model,
            "prediction_id": prediction["id"],
            "status": prediction.get("status", "starting"),
            "poll_url": poll_url,
            "created_at": prediction.get("created_at"),
            "estimated_resolution": self.resolution,
            "num_frames": num_frames,
            "frames_per_second": 16,
            "aspect_ratio": "9:16",
            "interpolation_enabled": False,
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

        response.raise_for_status()
        prediction = response.json()
        status = prediction.get("status")
        if status not in {"starting", "processing", "succeeded", "failed", "canceled"}:
            raise RuntimeError(f"Unexpected Replicate prediction status: {status!r}")

        output = prediction.get("output")
        output_url = output if isinstance(output, str) else None
        if isinstance(output, list):
            output_url = next((item for item in output if isinstance(item, str)), None)
        if isinstance(output, dict):
            output_url = next(
                (output[key] for key in ("url", "video", "mp4") if isinstance(output.get(key), str)),
                None,
            )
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
