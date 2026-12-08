import secrets

from fastapi import Header, HTTPException
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from app.config import settings


def require_token(authorization: str | None = Header(default=None)):
    expected = f"Bearer {settings.api_bearer_token}"
    if not authorization or not secrets.compare_digest(authorization, expected):
        raise HTTPException(status_code=401, detail="Invalid bearer token")


def require_cloud_task_identity(authorization: str | None = Header(default=None)):
    """Verify the OIDC ID token Cloud Tasks sends for its configured service account."""
    if not settings.cloud_tasks_enabled:
        raise HTTPException(status_code=503, detail="Cloud Tasks endpoint is disabled.")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Cloud Tasks OIDC token.")

    token = authorization.split(" ", 1)[1]
    audience = settings.cloud_tasks_audience or settings.cloud_tasks_base_url
    try:
        claims = id_token.verify_oauth2_token(
            token,
            google_requests.Request(),
            audience=audience,
        )
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid Cloud Tasks OIDC token.") from exc

    expected_email = settings.cloud_tasks_service_account_email
    if claims.get("email") != expected_email or claims.get("email_verified") is not True:
        raise HTTPException(status_code=403, detail="Cloud Tasks service identity is not allowed.")
    return claims


def require_cloud_scheduler_identity(authorization: str | None = Header(default=None)):
    """Verify the Google-signed OIDC token from the configured Cloud Scheduler identity."""
    if not settings.cloud_scheduler_enabled:
        raise HTTPException(status_code=503, detail="Cloud Scheduler callback is disabled.")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Cloud Scheduler OIDC token.")

    token = authorization.split(" ", 1)[1]
    audience = settings.cloud_scheduler_audience or settings.cloud_tasks_base_url
    try:
        claims = id_token.verify_oauth2_token(
            token,
            google_requests.Request(),
            audience=audience,
        )
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid Cloud Scheduler OIDC token.") from exc

    expected_email = settings.cloud_scheduler_service_account_email
    if claims.get("email") != expected_email or claims.get("email_verified") is not True:
        raise HTTPException(status_code=403, detail="Cloud Scheduler service identity is not allowed.")
    return claims
