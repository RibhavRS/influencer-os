import pytest
from pydantic import ValidationError
from app.config import Settings

def test_production_rejects_default_secret():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production", api_bearer_token="dev-only-change-me", database_url="postgresql+psycopg://user:pass@host/db")

def test_production_requires_postgres():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production", api_bearer_token="a" * 40, database_url="sqlite:///./influenceros.db")

def test_production_accepts_secure_config():
    value = Settings(_env_file=None, app_env="production", api_bearer_token="a" * 40, database_url="postgresql+psycopg://user:pass@host/db")
    assert value.app_env == "production"
