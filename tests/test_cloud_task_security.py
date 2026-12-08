import pytest
from fastapi import HTTPException

from app import security
from app.config import settings


def test_cloud_task_identity_accepts_only_configured_service_account(monkeypatch):
    monkeypatch.setattr(settings, "cloud_tasks_enabled", True)
    monkeypatch.setattr(settings, "cloud_tasks_base_url", "https://api.example.run.app")
    monkeypatch.setattr(settings, "cloud_tasks_audience", "")
    monkeypatch.setattr(settings, "cloud_tasks_service_account_email", "tasks@project.iam.gserviceaccount.com")
    monkeypatch.setattr(
        security.id_token,
        "verify_oauth2_token",
        lambda token, request, audience: {
            "email": "tasks@project.iam.gserviceaccount.com",
            "email_verified": True,
            "aud": audience,
        },
    )

    claims = security.require_cloud_task_identity("Bearer signed-google-id-token")
    assert claims["email_verified"] is True
    assert claims["aud"] == "https://api.example.run.app"


def test_cloud_task_identity_rejects_wrong_service_account(monkeypatch):
    monkeypatch.setattr(settings, "cloud_tasks_enabled", True)
    monkeypatch.setattr(settings, "cloud_tasks_base_url", "https://api.example.run.app")
    monkeypatch.setattr(settings, "cloud_tasks_service_account_email", "tasks@project.iam.gserviceaccount.com")
    monkeypatch.setattr(
        security.id_token,
        "verify_oauth2_token",
        lambda token, request, audience: {
            "email": "attacker@project.iam.gserviceaccount.com",
            "email_verified": True,
        },
    )

    with pytest.raises(HTTPException) as exc:
        security.require_cloud_task_identity("Bearer signed-google-id-token")
    assert exc.value.status_code == 403


def test_cloud_task_identity_is_disabled_until_configured(monkeypatch):
    monkeypatch.setattr(settings, "cloud_tasks_enabled", False)
    with pytest.raises(HTTPException) as exc:
        security.require_cloud_task_identity("Bearer anything")
    assert exc.value.status_code == 503
