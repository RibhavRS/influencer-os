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
        "estimated_generation_seconds": 5,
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
