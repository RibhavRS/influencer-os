import secrets
from fastapi import Header, HTTPException
from app.config import settings

def require_token(authorization: str | None = Header(default=None)):
    expected = f"Bearer {settings.api_bearer_token}"
    if not authorization or not secrets.compare_digest(authorization, expected):
        raise HTTPException(status_code=401, detail="Invalid bearer token")
