import enum
from datetime import datetime, timezone

from sqlalchemy import String, DateTime, Float, Text, Enum, JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class JobStatus(str, enum.Enum):
    IDEA = "IDEA"
    SCRIPTED = "SCRIPTED"
    GENERATING = "GENERATING"
    STORAGE_PENDING = "STORAGE_PENDING"
    RECONCILIATION_REQUIRED = "RECONCILIATION_REQUIRED"
    EDITING = "EDITING"
    QC_PASSED = "QC_PASSED"
    PUBLISHING = "PUBLISHING"
    PUBLISHED = "PUBLISHED"
    FAILED = "FAILED"
    BLOCKED_BUDGET = "BLOCKED_BUDGET"


class MusicAsset(Base):
    __tablename__ = "music_assets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    track_id: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    object_uri: Mapped[str] = mapped_column(Text)
    content_type: Mapped[str] = mapped_column(String(80))
    source_url: Mapped[str] = mapped_column(Text)
    licence_url: Mapped[str] = mapped_column(Text)
    evidence_uri: Mapped[str] = mapped_column(Text)
    permitted_platforms: Mapped[list] = mapped_column(JSON)
    mood_tags: Mapped[list] = mapped_column(JSON, default=list)
    commercial_use_allowed: Mapped[bool] = mapped_column(default=False)
    attribution_required: Mapped[bool] = mapped_column(default=False)
    attribution_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )


class ContentJob(Base):
    __tablename__ = "content_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    idea: Mapped[str] = mapped_column(Text)
    script: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[JobStatus] = mapped_column(Enum(JobStatus), default=JobStatus.IDEA)
    estimated_cost_inr: Mapped[float] = mapped_column(Float, default=0)
    final_video_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    publish_receipts: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
