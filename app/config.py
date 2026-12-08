from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    database_url: str = "sqlite:///./influenceros.db"
    api_bearer_token: str = "dev-only-change-me"
    monthly_budget_inr: float = 1000
    # Wan 3.0 480p is listed at USD 0.05/output second.
    # INR 5.70/second includes a conservative FX/tax reserve; set a provider hard cap too.
    estimated_inr_per_generated_second: float = 5.70
    publish_enabled: bool = False
    dry_run: bool = True

    video_provider: str = "stub"
    replicate_api_token: str = ""
    replicate_model: str = "alibaba/wan-3"
    replicate_resolution: str = "480p"

    object_storage_endpoint: str = ""
    object_storage_bucket: str = ""
    object_storage_access_key: str = ""
    object_storage_secret_key: str = ""
    object_storage_prefix: str = "aanya"
    object_storage_region: str = "auto"

    llm_provider: str = "stub"
    llm_api_key: str = ""
    tts_provider: str = "stub"
    tts_api_key: str = ""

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
            if self.video_provider == "replicate":
                if not self.replicate_api_token:
                    raise ValueError("REPLICATE_API_TOKEN is required when VIDEO_PROVIDER=replicate.")
                if self.replicate_model != "alibaba/wan-3":
                    raise ValueError("Phase 1 supports only the budget-approved alibaba/wan-3 model.")
                if self.replicate_resolution != "480p":
                    raise ValueError("Phase 1 locks generation to 480p to protect the monthly budget.")
        return self


settings = Settings()
