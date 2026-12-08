from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    database_url: str = "sqlite:///./influenceros.db"
    api_bearer_token: str = "dev-only-change-me"
    monthly_budget_inr: float = 1000

    # Conservative reserve for one 5-second Wan 2.2 I2V Fast 480p clip.
    estimated_inr_per_generated_second: float = 1.25

    publish_enabled: bool = False
    dry_run: bool = True

    video_provider: str = "stub"
    replicate_api_token: str = ""
    replicate_model: str = "wan-video/wan-2.2-i2v-fast"
    replicate_resolution: str = "480p"

    llm_provider: str = "stub"
    llm_api_key: str = ""
    llm_model: str = "gemini-3.8-flash"
    llm_max_output_tokens: int = 1800

    tts_provider: str = "stub"
    tts_api_key: str = ""
    tts_model: str = "gemini-3.8-flash-tts"
    tts_voice: str = "Zephyr"
    tts_style: str = (
        "Warm, friendly, natural Indian English lifestyle storyteller; "
        "relaxed pacing, clear pronunciation and lightly playful energy. "
        "Read the exact text; do not add or paraphrase words."
    )

    # Optional Vertex AI settings are retained for future ADC-based integrations.
    vertex_project: str = ""
    vertex_location: str = "global"
    vertex_text_model: str = "gemini-3.8-flash"
    vertex_tts_model: str = "gemini-3.8-flash-tts"
    vertex_tts_voice: str = "Zephyr"
    vertex_tts_style: str = "Warm, friendly, natural Indian English lifestyle storyteller."

    object_storage_endpoint: str = ""
    object_storage_bucket: str = ""
    object_storage_access_key: str = ""
    object_storage_secret_key: str = ""
    object_storage_prefix: str = "aanya"
    object_storage_region: str = "auto"

    cloud_tasks_enabled: bool = False
    cloud_tasks_project: str = ""
    cloud_tasks_location: str = "asia-south1"
    cloud_tasks_queue: str = "influencer-video-polls"
    cloud_tasks_base_url: str = ""
    cloud_tasks_service_account_email: str = ""
    cloud_tasks_audience: str = ""
    cloud_tasks_max_video_poll_attempts: int = 20

    meta_graph_api_version: str = "v27.0"
    meta_ig_user_id: str = ""
    meta_access_token: str = ""
    youtube_client_id: str = ""
    youtube_client_secret: str = ""
    youtube_refresh_token: str = ""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @model_validator(mode="after")
    def enforce_production_security(self):
        if self.app_env.lower() == "production":
            if self.api_bearer_token == "dev-only-change-me" or len(self.api_bearer_token) < 32:
                raise ValueError("Production requires a unique API_BEARER_TOKEN of at least 32 characters.")
            if not self.database_url.startswith(("postgresql://", "postgresql+psycopg://")):
                raise ValueError("Production requires managed PostgreSQL.")
            if self.publish_enabled and self.dry_run:
                raise ValueError("PUBLISH_ENABLED and DRY_RUN conflict.")
            if self.llm_provider == "gemini" and not self.llm_api_key:
                raise ValueError("LLM_API_KEY is required when LLM_PROVIDER=gemini.")
            if self.tts_provider == "gemini" and not self.tts_api_key:
                raise ValueError("TTS_API_KEY is required when TTS_PROVIDER=gemini.")
            if self.video_provider == "replicate":
                if not self.replicate_api_token:
                    raise ValueError("REPLICATE_API_TOKEN is required when VIDEO_PROVIDER=replicate.")
                if self.replicate_model != "wan-video/wan-2.2-i2v-fast":
                    raise ValueError("Phase 1 uses only wan-video/wan-2.2-i2v-fast.")
                if self.replicate_resolution != "480p":
                    raise ValueError("Phase 1 production is locked to 480p to protect the monthly budget.")
                if not all((
                    self.object_storage_endpoint,
                    self.object_storage_bucket,
                    self.object_storage_access_key,
                    self.object_storage_secret_key,
                )):
                    raise ValueError("Private R2/S3 storage is required when VIDEO_PROVIDER=replicate.")
                if not self.cloud_tasks_enabled:
                    raise ValueError("Cloud Tasks must be enabled for unattended video polling.")
                if not all((
                    self.cloud_tasks_project,
                    self.cloud_tasks_location,
                    self.cloud_tasks_queue,
                    self.cloud_tasks_base_url,
                    self.cloud_tasks_service_account_email,
                )):
                    raise ValueError("Cloud Tasks project, queue, API URL and service account are required.")
                if not 1 <= self.cloud_tasks_max_video_poll_attempts <= 50:
                    raise ValueError("CLOUD_TASKS_MAX_VIDEO_POLL_ATTEMPTS must be between 1 and 50.")
        return self


settings = Settings()
