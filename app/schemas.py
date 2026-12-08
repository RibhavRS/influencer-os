from pydantic import BaseModel, Field, HttpUrl, field_validator


class JobCreate(BaseModel):
    idea: str = Field(min_length=8, max_length=1000)
    duration_seconds: int = Field(default=15, ge=5, le=30)
    idempotency_key: str = Field(min_length=8, max_length=160)
    # Every job reserves one 5-second Wan scene; callers cannot understate spend.
    estimated_generation_seconds: int = Field(default=5, ge=5, le=5)


class IdeaRequest(BaseModel):
    context: str = Field(default="", max_length=3000)
    count: int = Field(default=5, ge=1, le=5)


class VideoGenerateRequest(BaseModel):
    prompt: str = Field(min_length=12, max_length=2000)
    reference_image_url: HttpUrl
    duration_seconds: int = Field(default=5, ge=5, le=5)

    @field_validator("reference_image_url")
    @classmethod
    def require_https_reference(cls, value: HttpUrl) -> HttpUrl:
        if value.scheme != "https":
            raise ValueError("Reference image URL must use HTTPS.")
        return value


class VideoPollTask(BaseModel):
    job_id: str = Field(min_length=36, max_length=36)
    attempt: int = Field(ge=1, le=50)
