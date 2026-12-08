"""Copy temporary Replicate outputs into private S3-compatible object storage."""
from __future__ import annotations

from io import BytesIO
from urllib.parse import urlparse

import boto3
import httpx
from botocore.client import Config as BotoConfig

from app.config import settings


class ObjectStorageNotConfigured(RuntimeError):
    pass


class ObjectStorage:
    ALLOWED_OUTPUT_HOSTS = ("replicate.delivery", "stream.replicate.com")
    MAX_VIDEO_BYTES = 100 * 1024 * 1024

    def __init__(self):
        required = (
            settings.object_storage_endpoint,
            settings.object_storage_bucket,
            settings.object_storage_access_key,
            settings.object_storage_secret_key,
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

    @classmethod
    def validate_provider_output_url(cls, source_url: str) -> None:
        parsed = urlparse(source_url)
        host = (parsed.hostname or "").lower()
        allowed = any(
            host == domain or host.endswith("." + domain)
            for domain in cls.ALLOWED_OUTPUT_HOSTS
        )
        if parsed.scheme != "https" or not allowed:
            raise ValueError("Provider output URL must be HTTPS on an approved Replicate media host.")

    def copy_remote_video(self, source_url: str, object_key: str) -> str:
        self.validate_provider_output_url(source_url)
        with httpx.stream("GET", source_url, follow_redirects=True, timeout=180) as response:
            response.raise_for_status()
            self.validate_provider_output_url(str(response.url))
            content_type = response.headers.get("content-type", "video/mp4").split(";")[0]
            if content_type not in ("video/mp4", "application/octet-stream", "video/quicktime"):
                raise ValueError(f"Unexpected generated media content type: {content_type}")
            content_length = response.headers.get("content-length")
            if content_length and int(content_length) > self.MAX_VIDEO_BYTES:
                raise ValueError("Generated video exceeds the 100 MB storage handoff limit.")
            chunks = []
            total_bytes = 0
            for chunk in response.iter_bytes():
                total_bytes += len(chunk)
                if total_bytes > self.MAX_VIDEO_BYTES:
                    raise ValueError("Generated video exceeds the 100 MB storage handoff limit.")
                chunks.append(chunk)

        key = f"{self.prefix}/{object_key}".strip("/") if self.prefix else object_key.lstrip("/")
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=BytesIO(b"".join(chunks)),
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
