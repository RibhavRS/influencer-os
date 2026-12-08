"""Private S3-compatible object storage for generated media.

Replicate output URLs are temporary. Copy each successful clip into private
object storage before rendering or publishing.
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

    def __init__(self):
        required = (
            settings.object_storage_bucket,
            settings.object_storage_access_key,
            settings.object_storage_secret_key,
            settings.object_storage_endpoint,
        )
        if not all(required):
            raise ObjectStorageNotConfigured(
                "Private object storage is not configured; refusing to rely on a temporary provider URL."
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

    def copy_remote_video(self, source_url: str, object_key: str) -> str:
        parsed = urlparse(source_url)
        if parsed.scheme != "https" or not (
            parsed.hostname == "replicate.delivery"
            or (parsed.hostname or "").endswith(".replicate.delivery")
        ):
            raise ValueError("Provider video URL must be an HTTPS Replicate delivery URL.")

        key = f"{self.prefix}/{object_key}".strip("/") if self.prefix else object_key.lstrip("/")
        with SpooledTemporaryFile(max_size=64 * 1024 * 1024, mode="w+b") as media:
            total_bytes = 0
            with httpx.stream("GET", source_url, follow_redirects=True, timeout=180) as response:
                response.raise_for_status()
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
