"""Reject music assets without explicit cross-platform usage evidence."""
from dataclasses import dataclass
from datetime import date

REQUIRED_PLATFORMS = {"instagram", "youtube"}


@dataclass(frozen=True)
class MusicLicenseRecord:
    track_id: str
    title: str
    source_url: str
    licence_url: str
    permitted_platforms: set[str]
    commercial_use_allowed: bool
    attribution_required: bool
    attribution_text: str | None = None
    valid_until: date | None = None
    evidence_uri: str | None = None
    object_uri: str | None = None


def validate_cross_platform_music(record: MusicLicenseRecord, today: date | None = None) -> None:
    today = today or date.today()
    missing = REQUIRED_PLATFORMS - record.permitted_platforms
    if missing:
        raise ValueError(f"Music licence does not explicitly permit: {', '.join(sorted(missing))}")
    if not record.source_url or not record.licence_url:
        raise ValueError("Music source and licence URLs are required")
    if not record.evidence_uri:
        raise ValueError("A saved copy or durable URI of licence evidence is required")
    if record.commercial_use_allowed is not True:
        raise ValueError("Music licence does not permit commercial use")
    if record.valid_until and record.valid_until < today:
        raise ValueError("Music licence has expired")
    if record.attribution_required and not record.attribution_text:
        raise ValueError("Required music attribution text is missing")
