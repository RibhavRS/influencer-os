"""YouTube Data API Shorts publisher.

The uploader uses OAuth refresh-token credentials and sends the required
synthetic-media disclosure. The caller must persist a per-platform publish
intent before calling upload_short; uncertain upload outcomes must be
reconciled rather than blindly retried.
"""
from __future__ import annotations

import io
import re
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload


YOUTUBE_UPLOAD_SCOPE = "https://www.googleapis.com/auth/youtube.upload"


class YouTubePublishError(RuntimeError):
    pass


class YouTubeShortsPublisher:
    def __init__(
        self,
        client_id: str = "",
        client_secret: str = "",
        refresh_token: str = "",
        service: Any | None = None,
    ) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self.refresh_token = refresh_token
        self.service = service

    def _service(self):
        if self.service is not None:
            return self.service
        if not all((self.client_id, self.client_secret, self.refresh_token)):
            raise YouTubePublishError(
                "YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET and YOUTUBE_REFRESH_TOKEN are required."
            )
        credentials = Credentials(
            token=None,
            refresh_token=self.refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=self.client_id,
            client_secret=self.client_secret,
            scopes=[YOUTUBE_UPLOAD_SCOPE],
        )
        try:
            credentials.refresh(Request())
        except Exception as exc:
            raise YouTubePublishError(
                f"Could not refresh YouTube OAuth credentials: {str(exc)[:800]}"
            ) from exc
        self.service = build(
            "youtube",
            "v3",
            credentials=credentials,
            cache_discovery=False,
        )
        return self.service

    @staticmethod
    def _validate_tags(tags: list[str]) -> list[str]:
        clean = []
        for item in tags:
            value = str(item).strip().lstrip("#")
            if value and value not in clean:
                clean.append(value[:100])
        return clean[:20]

    def upload_short(
        self,
        video_bytes: bytes,
        *,
        title: str,
        description: str,
        tags: list[str] | None = None,
        privacy_status: str = "public",
        category_id: str = "22",
        made_for_kids: bool = False,
        contains_synthetic_media: bool = True,
    ) -> dict[str, str]:
        if not video_bytes:
            raise ValueError("YouTube upload video is empty.")
        if not title.strip() or len(title) > 100:
            raise ValueError("YouTube title must contain 1–100 characters.")
        if len(description) > 5000:
            raise ValueError("YouTube description exceeds 5,000 characters.")
        if privacy_status not in {"public", "unlisted", "private"}:
            raise ValueError("Invalid YouTube privacy status.")
        if not category_id.isdigit():
            raise ValueError("YouTube category ID must be numeric.")
        if contains_synthetic_media is not True:
            raise ValueError(
                "Aanya's realistic AI-generated Short must carry YouTube's synthetic-media disclosure."
            )

        safe_tags = self._validate_tags(tags or [])
        body = {
            "snippet": {
                "title": title.strip(),
                "description": description.strip(),
                "tags": safe_tags,
                "categoryId": category_id,
            },
            "status": {
                "privacyStatus": privacy_status,
                "selfDeclaredMadeForKids": bool(made_for_kids),
                "containsSyntheticMedia": True,
            },
        }
        media = MediaIoBaseUpload(
            io.BytesIO(video_bytes),
            mimetype="video/mp4",
            chunksize=8 * 1024 * 1024,
            resumable=True,
        )

        try:
            request = self._service().videos().insert(
                part="snippet,status",
                body=body,
                media_body=media,
            )
            response = None
            while response is None:
                _, response = request.next_chunk()
        except Exception as exc:
            # The caller records the outcome as uncertain, not a retry request.
            raise YouTubePublishError(
                f"YouTube upload failed or has an uncertain outcome: {str(exc)[:1200]}"
            ) from exc

        video_id = response.get("id") if isinstance(response, dict) else None
        if not video_id:
            raise YouTubePublishError(
                "YouTube upload response omitted the video ID; reconciliation is required."
            )
        return {
            "video_id": str(video_id),
            "url": f"https://www.youtube.com/shorts/{video_id}",
            "status": "uploaded",
            "contains_synthetic_media": "true",
        }

    def get_processing_status(self, video_id: str) -> dict[str, str]:
        if not video_id or not re.fullmatch(r"[A-Za-z0-9_-]{6,}", video_id):
            raise ValueError("Invalid YouTube video ID.")
        try:
            response = self._service().videos().list(
                part="status,processingDetails",
                id=video_id,
            ).execute()
        except Exception as exc:
            raise YouTubePublishError(
                f"Could not retrieve YouTube processing state: {str(exc)[:800]}"
            ) from exc

        items = response.get("items") or []
        if not items:
            raise YouTubePublishError("YouTube has no video record for the uploaded ID.")
        item = items[0]
        processing = item.get("processingDetails", {}).get("processingStatus", "unknown")
        upload_status = item.get("status", {}).get("uploadStatus", "unknown")
        return {
            "video_id": video_id,
            "processing_status": str(processing),
            "upload_status": str(upload_status),
        }
