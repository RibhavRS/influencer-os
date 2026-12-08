from datetime import date, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.licensing import MusicLicenseRecord, validate_cross_platform_music
from app.main import app

client = TestClient(app)
AUTH = {"Authorization": f"Bearer {settings.api_bearer_token}"}


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_auth_required():
    response = client.post(
        "/v1/jobs",
        json={"idea": "Aanya cafe mini vlog", "idempotency_key": str(uuid4())},
    )
    assert response.status_code == 401


def test_create_and_idempotency():
    payload = {
        "idea": "Aanya explores a quiet book cafe",
        "idempotency_key": str(uuid4()),
        "duration_seconds": 15,
        "estimated_generation_seconds": 5,
    }
    first = client.post("/v1/jobs", json=payload, headers=AUTH)
    assert first.status_code == 200
    assert first.json()["estimated_cost_inr"] == 5 * settings.estimated_inr_per_generated_second
    second = client.post("/v1/jobs", json=payload, headers=AUTH)
    assert second.status_code == 200
    assert second.json()["duplicate"] is True


def test_generation_budget_cannot_be_understated_by_caller():
    payload = {
        "idea": "Aanya explores a quiet book cafe",
        "idempotency_key": str(uuid4()),
        "estimated_generation_seconds": 0,
    }
    response = client.post("/v1/jobs", json=payload, headers=AUTH)
    assert response.status_code == 422


def test_script_generation():
    payload = {
        "idea": "Aanya shares her slow Sunday routine",
        "idempotency_key": str(uuid4()),
        "duration_seconds": 15,
        "estimated_generation_seconds": 5,
    }
    created = client.post("/v1/jobs", json=payload, headers=AUTH).json()
    response = client.post(f"/v1/jobs/{created['id']}/script", headers=AUTH)
    assert response.status_code == 200
    assert "Hook:" in response.json()["script"]


def test_music_license_requires_both_platforms_and_evidence():
    record = MusicLicenseRecord(
        track_id="track-test",
        title="Test instrumental",
        source_url="https://example.com/track",
        licence_url="https://example.com/licence",
        permitted_platforms={"instagram", "youtube"},
        commercial_use_allowed=True,
        attribution_required=False,
        evidence_uri="s3://influenceros/licences/test.pdf",
        valid_until=date.today() + timedelta(days=30),
    )
    validate_cross_platform_music(record)


def test_music_license_rejects_missing_platform():
    record = MusicLicenseRecord(
        track_id="track-test",
        title="Test instrumental",
        source_url="https://example.com/track",
        licence_url="https://example.com/licence",
        permitted_platforms={"youtube"},
        commercial_use_allowed=True,
        attribution_required=False,
        evidence_uri="s3://influenceros/licences/test.pdf",
    )
    with pytest.raises(ValueError):
        validate_cross_platform_music(record)

from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import ContentJob, JobStatus


def test_failed_generation_reservation_still_counts_toward_monthly_cap(monkeypatch):
    db = SessionLocal()
    try:
        existing_total = float(
            db.scalar(
                select(func.coalesce(func.sum(ContentJob.estimated_cost_inr), 0)).where(
                    ContentJob.status != JobStatus.BLOCKED_BUDGET
                )
            ) or 0
        )
    finally:
        db.close()

    generation_reserve = 5 * settings.estimated_inr_per_generated_second
    monkeypatch.setattr(settings, "monthly_budget_inr", existing_total + generation_reserve)

    first_payload = {
        "idea": "Aanya tests a short cafe video generation",
        "idempotency_key": str(uuid4()),
        "estimated_generation_seconds": 5,
    }
    first = client.post("/v1/jobs", json=first_payload, headers=AUTH)
    assert first.status_code == 200

    db = SessionLocal()
    try:
        job = db.get(ContentJob, first.json()["id"])
        job.status = JobStatus.FAILED
        db.commit()
    finally:
        db.close()

    second_payload = {
        "idea": "Aanya tests another cafe video generation",
        "idempotency_key": str(uuid4()),
        "estimated_generation_seconds": 5,
    }
    second = client.post("/v1/jobs", json=second_payload, headers=AUTH)
    assert second.status_code == 402


def test_daily_idea_endpoint_returns_candidates_without_claiming_live_trends():
    response = client.post(
        "/v1/planning/ideas",
        json={"context": "Recently covered: cafe diary", "count": 3},
        headers=AUTH,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 3
    assert len(body["ideas"]) == 3
    assert body["trend_research_included"] is False
