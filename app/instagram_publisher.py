"""Instagram Graph API Reels publishing adapter.

Creates a Reel media container, checks readiness, publishes once, then retrieves
its permalink. No retry is made for the irreversible publish call; callers must
persist a publish-intent receipt before invoking publish_reel and reconcile
ambiguous outcomes instead of submitting duplicates.
"""
from __future__ import annotations

import re
from typing import Any

import httpx


class InstagramPublishError(RuntimeError):
    pass


class InstagramReelsPublisher:
    def __init__(
        self,
        ig_user_id: str,
        access_token: str,
        graph_version: str = "v27.0",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not ig_user_id or not ig_user_id.isdigit():
            raise ValueError("META_IG_USER_ID must be a numeric Instagram user ID.")
        if not access_token:
            raise ValueError("META_ACCESS_TOKEN is required.")
        if not re.fullmatch(r"v[0-9]{2}\.0", graph_version):
            raise ValueError("META_GRAPH_API_VERSION must use the vNN.0 format.")
        self.ig_user_id = ig_user_id
        self.access_token = access_token
        self.graph_version = graph_version
        self.base_url = f"https://graph.facebook.com/{graph_version}"
        self.client = client

    async def _request(
        self,
        method: str,
        path: str,
        *,
        data: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        merged_params = dict(params or {})
        merged_params["access_token"] = self.access_token

        async def send(client: httpx.AsyncClient):
            return await client.request(
                method,
                f"{self.base_url}/{path.lstrip('/')}",
                params=merged_params,
                data=data,
                timeout=45.0,
            )

        if self.client:
            response = await send(self.client)
        else:
            async with httpx.AsyncClient() as client:
                response = await send(client)

        try:
            body = response.json()
        except ValueError as exc:
            raise InstagramPublishError("Instagram Graph API returned non-JSON data.") from exc

        if response.is_error or "error" in body:
            message = body.get("error", {}).get("message") or response.text[:1000]
            code = body.get("error", {}).get("code")
            raise InstagramPublishError(f"Instagram Graph API error {code}: {message}")
        return body

    async def create_reel_container(
        self,
        video_url: str,
        caption: str,
        *,
        is_ai_generated: bool = True,
        share_to_feed: bool = True,
    ) -> dict[str, str]:
        if not video_url.startswith("https://"):
            raise ValueError("Instagram requires an externally accessible HTTPS video URL.")
        if len(caption) > 2200:
            raise ValueError("Instagram caption exceeds 2,200 characters.")

        result = await self._request(
            "POST",
            f"{self.ig_user_id}/media",
            data={
                "media_type": "REELS",
                "video_url": video_url,
                "caption": caption,
                "share_to_feed": "true" if share_to_feed else "false",
                "is_ai_generated": "true" if is_ai_generated else "false",
            },
        )
        container_id = result.get("id")
        if not container_id:
            raise InstagramPublishError("Instagram did not return a Reel container ID.")
        return {"container_id": str(container_id), "status": "container_created"}

    async def get_container_status(self, container_id: str) -> dict[str, Any]:
        if not container_id or not container_id.isdigit():
            raise ValueError("Invalid Instagram media container ID.")
        result = await self._request(
            "GET",
            container_id,
            params={"fields": "id,status_code,status"},
        )
        status = result.get("status_code")
        if status not in {"IN_PROGRESS", "FINISHED", "ERROR", "EXPIRED", "PUBLISHED"}:
            raise InstagramPublishError(f"Unexpected Instagram container status: {status!r}")
        if status == "ERROR":
            raise InstagramPublishError(
                f"Instagram Reel container failed: {result.get('status') or 'unknown error'}"
            )
        return {
            "container_id": container_id,
            "status": status,
            "status_message": result.get("status"),
            "ready_to_publish": status == "FINISHED",
        }

    async def publish_reel(self, container_id: str) -> dict[str, str]:
        # A caller must persist publish_intent before this method. Never auto-retry.
        readiness = await self.get_container_status(container_id)
        if not readiness["ready_to_publish"]:
            raise InstagramPublishError(
                f"Reel container is not ready: {readiness['status']}"
            )
        result = await self._request(
            "POST",
            f"{self.ig_user_id}/media_publish",
            data={"creation_id": container_id},
        )
        media_id = result.get("id")
        if not media_id:
            raise InstagramPublishError(
                "Instagram publish response omitted the media ID; reconciliation is required."
            )
        return {"media_id": str(media_id), "status": "published"}

    async def get_permalink(self, media_id: str) -> dict[str, str]:
        if not media_id or not media_id.isdigit():
            raise ValueError("Invalid Instagram media ID.")
        result = await self._request(
            "GET",
            media_id,
            params={"fields": "id,permalink,media_type,timestamp"},
        )
        permalink = result.get("permalink")
        if not permalink:
            raise InstagramPublishError("Instagram did not return a permalink.")
        return {
            "media_id": str(result.get("id", media_id)),
            "permalink": str(permalink),
            "media_type": str(result.get("media_type", "REELS")),
            "timestamp": str(result.get("timestamp", "")),
        }
