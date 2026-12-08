"""Load a private, rights-checked cross-platform music catalogue from R2."""
from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Any

from app.licensing import MusicLicenseRecord, validate_cross_platform_music
from app.storage import ObjectStorage


class MusicCatalogueError(RuntimeError):
    pass


def select_licensed_track(
    storage: ObjectStorage,
    catalogue_uri: str,
    deterministic_key: str,
) -> tuple[bytes, MusicLicenseRecord]:
    if not catalogue_uri.startswith("s3://"):
        raise MusicCatalogueError("MUSIC_CATALOG_URI must reference a private R2/S3 object.")
    if not deterministic_key:
        raise ValueError("A deterministic selection key is required.")

    try:
        raw = storage.get_bytes(catalogue_uri, max_bytes=1024 * 1024)
        payload = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise MusicCatalogueError(f"Could not read music catalogue: {str(exc)[:500]}") from exc

    records = payload.get("tracks") if isinstance(payload, dict) else None
    if not isinstance(records, list) or not records:
        raise MusicCatalogueError("Music catalogue must contain at least one track.")
    valid: list[tuple[dict[str, Any], MusicLicenseRecord]] = []
    rejected: list[str] = []

    for item in records:
        if not isinstance(item, dict):
            continue
        try:
            expires = item.get("valid_until")
            license_record = MusicLicenseRecord(
                track_id=str(item["track_id"]),
                title=str(item["title"]),
                source_url=str(item["source_url"]),
                licence_url=str(item["licence_url"]),
                permitted_platforms=set(item.get("permitted_platforms", [])),
                commercial_use_allowed=item.get("commercial_use_allowed") is True,
                attribution_required=item.get("attribution_required") is True,
                attribution_text=item.get("attribution_text"),
                valid_until=date.fromisoformat(expires) if expires else None,
                evidence_uri=str(item["evidence_uri"]),
                object_uri=str(item["object_uri"]),
            )
            object_uri = str(item["object_uri"])
            if not object_uri.startswith("s3://"):
                raise ValueError("Music audio must be stored in the configured private bucket.")
            if not all(part in license_record.permitted_platforms for part in ("instagram", "youtube")):
                raise ValueError("Licence does not explicitly allow both platforms.")
            validate_cross_platform_music(license_record)
            valid.append((item, license_record))
        except (KeyError, TypeError, ValueError) as exc:
            rejected.append(str(exc)[:160])

    if not valid:
        detail = "; ".join(rejected[:3]) if rejected else "No valid licence records."
        raise MusicCatalogueError(f"No music track passes the cross-platform licence gate: {detail}")

    digest = hashlib.sha256(deterministic_key.encode("utf-8")).digest()
    selected = valid[int.from_bytes(digest[:8], "big") % len(valid)]
    item, license_record = selected
    try:
        audio = storage.get_bytes(str(item["object_uri"]), max_bytes=20 * 1024 * 1024)
    except Exception as exc:
        raise MusicCatalogueError(f"Could not load selected licensed music asset: {str(exc)[:500]}") from exc

    return audio, license_record
