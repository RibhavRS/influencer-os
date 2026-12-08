import re
from typing import Any

import httpx


class ReplicateVideoProvider:
    """Async adapter for Replicate model predictions.

    Default model: wan-video/wan-2.2-i2v-fast. A caller must provide a public
    HTTPS reference-image URL, normally a short-lived object-storage URL.
    This class only submits/polls predictions; it never downloads generated
    media or publishes posts.
    """

    def __init__(
        self,
        api_token: str,
        model: str = "wan-video/wan-2.2-i2v-fast",
        resolution: str = "480p",
        client: httpx.AsyncClient | None = None,
        api_base: str = "https://api.replicate.com/v1",
    ) -> None:
        if not api_token or len(api_token.strip()) < 10:
            raise ValueError("A valid REPLICATE_API_TOKEN is required.")
        if not re.fullmatch(r"[a-z0-9-]+/[a-z0-9-]+", model):
            raise ValueError("Replicate model must use owner/name format.")
        if resolution not in {"480p", "720p"}:
            raise ValueError("Resolution must be 480p or 720p.")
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
        seed: int | None = None,
    ) -> dict[str, Any]:
        if not prompt.strip():
            raise ValueError("Prompt cannot be blank.")
        if not reference_image_url.startswith("https://"):
            raise ValueError("Reference image must be a publicly accessible HTTPS URL.")
        if num_frames not in {81, 97, 113, 121}:
            raise ValueError("num_frames must be 81, 97, 113 or 121.")

        payload: dict[str, Any] = {
            "input": {
                "prompt": prompt.strip(),
                "image": reference_image_url,
                "num_frames": num_frames,
                "resolution": self.resolution,
                "frames_per_second": 16,
                "go_fast": True,
                "interpolate_output": False,
            }
        }
        if seed is not None:
            payload["input"]["seed"] = seed

        async def _request(client: httpx.AsyncClient):
            return await client.post(
                f"{self.api_base}/models/{self.model}/predictions",
                headers=self._headers(),
                json=payload,
                timeout=30.0,
            )

        if self.client:
            response = await _request(self.client)
        else:
            async with httpx.AsyncClient() as client:
                response = await _request(client)

        response.raise_for_status()
        prediction = response.json()
        if not prediction.get("id") or not prediction.get("urls", {}).get("get"):
            raise RuntimeError("Replicate returned an incomplete prediction response.")
        return {
            "provider": "replicate",
            "model": self.model,
            "prediction_id": prediction["id"],
            "status": prediction.get("status", "starting"),
            "poll_url": prediction["urls"]["get"],
            "created_at": prediction.get("created_at"),
            "estimated_resolution": self.resolution,
            "num_frames": num_frames,
        }

    async def poll(self, poll_url: str) -> dict[str, Any]:
        # Prevent an untrusted URL from being used as an authenticated target.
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
        if isinstance(output, list) and output:
            output_url = output[0] if isinstance(output[0], str) else None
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
