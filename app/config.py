from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    database_url: str = "sqlite:///./influenceros.db"
    api_bearer_token: str = "dev-only-change-me"
    monthly_budget_inr: float = 1000
    estimated_inr_per_generated_second: float = 2.10
    publish_enabled: bool = False
    dry_run: bool = True
    video_provider: str = "stub"
    video_provider_api_key: str = ""
    video_provider_model: str = ""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @model_validator(mode="after")
    def require_production_secrets_and_database(self):
        if self.app_env.lower() == "production":
            if self.api_bearer_token == "dev-only-change-me" or len(self.api_bearer_token) < 32:
                raise ValueError("Production requires API_BEARER_TOKEN with at least 32 characters.")
            if not self.database_url.startswith("postgresql"):
                raise ValueError("Production requires a managed PostgreSQL DATABASE_URL.")
        return self


settings = Settings()
