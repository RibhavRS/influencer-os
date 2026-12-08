from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    database_url: str = "sqlite:///./influenceros.db"
    api_bearer_token: str = "dev-only-change-me"
    monthly_budget_inr: float = 1000
    # Wan 3.0 480p is listed at $0.05/output second.
    # ₹5.10 includes a conservative FX/fee reserve; provider hard caps remain mandatory.
    estimated_inr_per_generated_second: float = 5.10
    publish_enabled: bool = False
    dry_run: bool = True
    video_provider: str = "stub"
    video_provider_api_key: str = ""
    video_provider_model: str = ""
    video_provider_input_template_json: str = ""
    replicate_api_token: str = ""
    replicate_model: str = "alibaba/wan-3"
    replicate_resolution: str = "480p"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @model_validator(mode="after")
    def enforce_production_security(self):
        if self.app_env.lower() == "production":
            if self.api_bearer_token == "dev-only-change-me" or len(self.api_bearer_token) < 32:
                raise ValueError("Production requires a unique API_BEARER_TOKEN of at least 32 characters.")
            if not self.database_url.startswith(("postgresql://", "postgresql+psycopg://")):
                raise ValueError("Production requires a managed PostgreSQL DATABASE_URL.")
            if self.publish_enabled and self.dry_run:
                raise ValueError("PUBLISH_ENABLED and DRY_RUN conflict; set DRY_RUN=false only after release gates pass.")
            if self.video_provider == "replicate" and not self.replicate_api_token:
                raise ValueError("REPLICATE_API_TOKEN is required when VIDEO_PROVIDER=replicate.")
            if self.replicate_resolution not in {"480p", "720p", "1080p"}:
                raise ValueError("REPLICATE_RESOLUTION must be 480p, 720p or 1080p.")
        return self


settings = Settings()
