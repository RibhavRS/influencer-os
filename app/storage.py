"""Private S3-compatible object storage for generated media.

Replicate output URLs are temporary. Copy successful clips into private R2
before rendering. Keep narration and final exports private as well.
"""
from __future__ import annotations

from tempfile import SpooledTemporaryFile
from urllib.parse import urlparse

import boto3
import httpx
from botocore.client import Config as BotoConfig

from app.config import settings


class ObjectStorageNotConfigured(RuntimeError):
    pass


class ObjectStorage:
    MAX_VIDEO_BYTES = 300 * 1024 * 1024
    MAX_AUDIO_BYTES = 20 * 1024 * 1024
    ALLOWED_AUDIO_TYPES = {"audio/wav", "audio/x-wav", "audio/mpeg", "audio/mp3"}

    def __init__(self):
        required = (
            settings.object_storage_bucket,
            settings.object_storage_access_key,
            settings.object_storage_secret_key,
            settings.object_storage_endpoint,
        )
        if not all(required):
            raise ObjectStorageNotConfigured(
                "Private object storage is not configured; refusing to rely on temporary provider URLs."
            )
        self.bucket = settings.object_storage_bucket
        self.prefix = settings.object_storage_prefix.strip("/")
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.object_storage_endpoint,
            region_name=settings.object_storage_region or "auto",
            aws_access_key_id=settings.object_storage_access_key,
            aws_secret_access_key=settings.object_storage_secret_key,
            config=BotoConfig(signature_version="s3v4"),
        )

    def _key(self, object_key: str) -> str:
        clean = object_key.strip("/")
        if not clean or any(part in {"", ".", ".."} for part in clean.split("/")):
            raise ValueError("Object key must be a non-empty safe relative path.")
        if clean.startswith("aanya/") or not self.prefix:
            return clean
        return f"{self.prefix}/{clean}"

    def put_bytes(self, object_key: str, data: bytes, content_type: str) -> str:
        if not data:
            raise ValueError("Cannot store an empty object.")
        allowed = self.ALLOWED_AUDIO_TYPES | {
            "video/mp4", "application/json", "text/plain", "text/vtt", "application/x-subrip"
        }
        if content_type not in allowed:
            raise ValueError(f"Unsupported object content type: {content_type}")
        max_bytes = self.MAX_AUDIO_BYTES if content_type in self.ALLOWED_AUDIO_TYPES else self.MAX_VIDEO_BYTES
        if len(data) > max_bytes:
            raise ValueError(f"Object exceeds configured {max_bytes // (1024 * 1024)} MB limit.")
        key = self._key(object_key)
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentLength=len(data),
            ContentType=content_type,
            Metadata={"managed-by": "influencer-os"},
        )
        return f"s3://{self.bucket}/{key}"

    def copy_remote_video(self, source_url: str, object_key: str) -> str:
        parsed = urlparse(source_url)
        if parsed.scheme != "https" or not (
            parsed.hostname == "replicate.delivery"
            or (parsed.hostname or "").endswith(".replicate.delivery")
        ):
            raise ValueError("Provider video URL must be an HTTPS Replicate delivery URL.")

        key = self._key(object_key)
        with SpooledTemporaryFile(max_size=64 * 1024 * 1024, mode="w+b") as media:
            total_bytes = 0
            with httpx.stream("GET", source_url, follow_redirects=True, timeout=180) as response:
                response.raise_for_status()
                # Redirect destinations are checked too; never forward media to an arbitrary host.
                final = urlparse(str(response.url))
                if final.scheme != "https" or not (
                    final.hostname == "replicate.delivery"
                    or (final.hostname or "").endswith(".replicate.delivery")
                ):
                    raise ValueError("Replicate media redirect left the approved HTTPS host.")
                content_type = response.headers.get("content-type", "video/mp4").split(";")[0]
                if content_type not in ("video/mp4", "application/octet-stream", "video/quicktime"):
                    raise ValueError(f"Unexpected generated media content type: {content_type}")
                declared_length = response.headers.get("content-length")
                if declared_length and int(declared_length) > self.MAX_VIDEO_BYTES:
                    raise ValueError("Generated video exceeds the 300 MB storage limit.")
                for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                    total_bytes += len(chunk)
                    if total_bytes > self.MAX_VIDEO_BYTES:
                        raise ValueError("Generated video exceeds the 300 MB storage limit.")
                    media.write(chunk)
            if total_bytes == 0:
                raise ValueError("Provider returned an empty video.")
            media.seek(0)
            self.client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=media,
                ContentLength=total_bytes,
                ContentType="video/mp4",
                Metadata={"source": "replicate"},
            )
        return f"s3://{self.bucket}/{key}"


    def get_bytes(self, object_uri: str, max_bytes: int = 20 * 1024 * 1024) -> bytes:
        """Read a private object from the configured bucket with a strict size cap."""
        prefix = f"s3://{self.bucket}/"
        if not object_uri.startswith(prefix):
            raise ValueError("Object URI does not belong to the configured bucket")
        key = object_uri[len(prefix):]
        response = self.client.get_object(Bucket=self.bucket, Key=key)
        declared_length = response.get("ContentLength")
        if declared_length is not None and int(declared_length) > max_bytes:
            response["Body"].close()
            raise ValueError("Stored object exceeds the configured download limit.")
        body = response["Body"]
        try:
            data = body.read(max_bytes + 1)
        finally:
            body.close()
        if len(data) > max_bytes:
            raise ValueError("Stored object exceeds the configured download limit.")
        if not data:
            raise ValueError("Stored object is empty.")
        return data

    def create_upload_url(self, object_key: str, content_type: str, expires_in: int = 900) -> tuple[str, str]:
        """Create a short-lived private R2 PUT URL for a licensed audio track."""
        if content_type not in self.ALLOWED_AUDIO_TYPES:
            raise ValueError("Music uploads must be MP3 or WAV audio.")
        if not 60 <= expires_in <= 3600:
            raise ValueError("Upload URL expiry must be between 60 and 3600 seconds.")
        key = self._key(object_key)
        url = self.client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "ContentType": content_type,
            },
            ExpiresIn=expires_in,
        )
        return f"s3://{self.bucket}/{key}", url

    def create_download_url(self, object_uri: str, expires_in: int = 900) -> str:
        prefix = f"s3://{self.bucket}/"
        if not object_uri.startswith(prefix):
            raise ValueError("Object URI does not belong to the configured bucket")
        key = object_uri[len(prefix):]
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=expires_in,
        )
