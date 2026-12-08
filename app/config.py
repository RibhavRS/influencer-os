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

settings = Settings()
