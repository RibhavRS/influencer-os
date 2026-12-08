import pytest
from pydantic import ValidationError

from app.config import Settings


def secure_production_settings(**overrides):
    values = {
        "app_env": "production",
        "api_bearer_token": "a" * 40,
        "database_url": "postgresql+psycopg://user:pass@host/db",
        "llm_provider": "vertex",
        "vertex_text_model": "gemini-3.8-flash",
        "tts_provider": "vertex",
        "vertex_project": "influencer-test",
        "video_provider": "replicate",
        "replicate_api_token": "r8_test_replicate_token",
        "replicate_model": "wan-video/wan-2.2-i2v-fast",
        "replicate_resolution": "480p",
        "object_storage_endpoint": "https://account.r2.cloudflarestorage.com",
        "object_storage_bucket": "influenceros",
        "object_storage_access_key": "test-access-key",
        "object_storage_secret_key": "test-secret-key",
        "cloud_tasks_enabled": True,
        "cloud_tasks_project": "influencer-test",
        "cloud_tasks_location": "asia-south1",
        "cloud_tasks_queue": "video-polls",
        "cloud_tasks_base_url": "https://api.example.run.app",
        "cloud_tasks_service_account_email": "tasks@influencer-test.iam.gserviceaccount.com",
        "cloud_scheduler_enabled": True,
        "cloud_scheduler_service_account_email": "scheduler@influencer-test.iam.gserviceaccount.com",
        "cloud_scheduler_audience": "https://api.example.run.app",
        "aanya_reference_object_uri": "s3://influenceros/aanya/references/aanya-master.jpg",
        "music_catalogue_uri": "s3://influenceros/aanya/music/catalog.json",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_production_rejects_default_secret():
    with pytest.raises(ValidationError):
        secure_production_settings(api_bearer_token="dev-only-change-me")


def test_production_requires_postgres():
    with pytest.raises(ValidationError):
        secure_production_settings(database_url="sqlite:///./influenceros.db")


def test_production_requires_private_storage():
    with pytest.raises(ValidationError):
        secure_production_settings(object_storage_access_key="")


def test_production_requires_cloud_tasks_for_unattended_video():
    with pytest.raises(ValidationError, match="Cloud Tasks"):
        secure_production_settings(cloud_tasks_enabled=False)


def test_production_accepts_all_required_cloud_integrations():
    value = secure_production_settings()
    assert value.app_env == "production"
    assert value.tts_voice == "Zephyr"
    assert value.replicate_resolution == "480p"
    assert value.cloud_scheduler_enabled is True
