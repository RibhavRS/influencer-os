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

    # Gemini 3.1 Flash-Lite is the supported, cost-efficient default for scripts.
    llm_provider: str = "stub"
    llm_api_key: str = ""
    llm_model: str = "gemini-3.1-flash-lite"
    vertex_text_model: str = "gemini-3.1-flash-lite"
    llm_max_output_tokens: int = 1800

    # Vertex AI TTS uses Cloud Run Application Default Credentials (no API key).
    tts_provider: str = "stub"
    vertex_project: str = ""
    vertex_location: str = "global"
    tts_model: str = "gemini-3.8-flash-lite-tts"
    tts_voice: str = "Zephyr"
    tts_style: str = (
        "Warm, friendly, natural Indian English lifestyle storyteller; "
        "relaxed pacing, clear pronunciation and lightly playful energy. "
        "Read the exact text; do not add, omit or paraphrase words."
    )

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

    cloud_scheduler_enabled: bool = False
    cloud_scheduler_service_account_email: str = ""
    cloud_scheduler_audience: str = ""
    aanya_reference_object_uri: str = ""
    music_catalogue_uri: str = ""

    meta_graph_api_version: str = "v27.0"
    meta_ig_user_id: str = ""
    meta_access_token: str = ""
    youtube_client_id: str = ""
    youtube_client_secret: str = ""
    youtube_refresh_token: str = ""
    youtube_privacy_status: str = "public"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @model_validator(mode="after")
    def enforce_production_security(self):
        if self.app_env.lower() != "production":
            return self

        if self.api_bearer_token == "dev-only-change-me" or len(self.api_bearer_token) < 32:
            raise ValueError("Production requires a unique API_BEARER_TOKEN of at least 32 characters.")
        if not self.database_url.startswith(("postgresql://", "postgresql+psycopg://")):
            raise ValueError("Production requires managed PostgreSQL.")
        if self.publish_enabled and self.dry_run:
            raise ValueError("PUBLISH_ENABLED and DRY_RUN conflict.")

        if self.publish_enabled:
            if not all((self.meta_ig_user_id, self.meta_access_token)):
                raise ValueError("Publishing requires META_IG_USER_ID and META_ACCESS_TOKEN.")
            if not all((self.youtube_client_id, self.youtube_client_secret, self.youtube_refresh_token)):
                raise ValueError("Publishing requires YouTube OAuth client ID, client secret and refresh token.")
            if self.youtube_privacy_status not in {"public", "unlisted", "private"}:
                raise ValueError("YOUTUBE_PRIVACY_STATUS must be public, unlisted or private.")

        if self.llm_provider == "gemini" and not self.llm_api_key:
            raise ValueError("LLM_API_KEY is required when LLM_PROVIDER=gemini.")
        if self.llm_provider == "vertex" and not self.vertex_project:
            raise ValueError("VERTEX_PROJECT is required when LLM_PROVIDER=vertex.")
        if self.llm_provider not in {"stub", "gemini", "vertex"}:
            raise ValueError("LLM_PROVIDER must be stub, gemini or vertex.")

        if self.tts_provider == "vertex" and not self.vertex_project:
            raise ValueError("VERTEX_PROJECT is required when TTS_PROVIDER=vertex.")
        if self.tts_provider not in {"stub", "vertex"}:
            raise ValueError("TTS_PROVIDER must be stub or vertex.")

        # Safe production smoke tests can boot with provider stubs. As soon as
        # daily scheduling or publishing is enabled, require the full pipeline.
        live_automation_requested = self.cloud_scheduler_enabled or self.publish_enabled
        if live_automation_requested:
            if self.llm_provider not in {"gemini", "vertex"}:
                raise ValueError("Live automation requires Gemini or Vertex AI for ideation and scripts.")
            if self.tts_provider != "vertex" or not self.vertex_project:
                raise ValueError("Live automation requires Vertex Gemini TTS and VERTEX_PROJECT.")
            if self.video_provider != "replicate" or not self.replicate_api_token:
                raise ValueError("Live automation requires VIDEO_PROVIDER=replicate and REPLICATE_API_TOKEN.")
            if not self.aanya_reference_object_uri.startswith("s3://"):
                raise ValueError("Live automation requires AANYA_REFERENCE_OBJECT_URI in private R2.")
            # When no external catalogue is configured, the pipeline uses its
            # original procedural music generator and stores a provenance record in R2.
            if not self.cloud_tasks_enabled:
                raise ValueError("Live automation requires Cloud Tasks for unattended video polling.")
            if not self.cloud_scheduler_service_account_email or not self.cloud_scheduler_audience:
                raise ValueError("Live automation requires Cloud Scheduler OIDC identity configuration.")

        if self.video_provider == "replicate":
            if not self.replicate_api_token:
                raise ValueError("REPLICATE_API_TOKEN is required when VIDEO_PROVIDER=replicate.")
            if self.replicate_model != "wan-video/wan-2.2-i2v-fast":
                raise ValueError("Phase 1 uses only wan-video/wan-2.2-i2v-fast.")
            if self.replicate_resolution != "480p":
                raise ValueError("Phase 1 production is locked to 480p to protect the monthly budget.")

        if self.video_provider == "replicate" or live_automation_requested:
            if not all((
                self.object_storage_endpoint,
                self.object_storage_bucket,
                self.object_storage_access_key,
                self.object_storage_secret_key,
            )):
                raise ValueError("Private R2/S3 storage is required for video generation.")
        if self.video_provider == "replicate" or live_automation_requested or self.cloud_tasks_enabled:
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
