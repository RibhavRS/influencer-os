from pydantic import BaseModel, Field, HttpUrl, field_validator


class JobCreate(BaseModel):
    idea: str = Field(min_length=8, max_length=1000)
    duration_seconds: int = Field(default=15, ge=5, le=30)
    idempotency_key: str = Field(min_length=8, max_length=160)
    # The first release reserves one 5-second Wan scene for every planned job.
    # The caller cannot lower this value to bypass the monthly spend guard.
    estimated_generation_seconds: int = Field(default=5, ge=5, le=5)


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
