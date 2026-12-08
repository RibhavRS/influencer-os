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



class RenderRequest(BaseModel):
    music_object_uri: str = Field(min_length=12, max_length=1024)
    track_id: str = Field(min_length=1, max_length=120)
    track_title: str = Field(min_length=1, max_length=200)
    source_url: HttpUrl
    licence_url: HttpUrl
    permitted_platforms: list[str] = Field(min_length=1, max_length=8)
    commercial_use_allowed: bool
    attribution_required: bool = False
    attribution_text: str | None = Field(default=None, max_length=1000)
    valid_until: str | None = Field(default=None, max_length=10)
    evidence_uri: str = Field(min_length=12, max_length=1024)

    @field_validator("music_object_uri", "evidence_uri")
    @classmethod
    def require_private_s3_uri(cls, value: str) -> str:
        if not value.startswith("s3://"):
            raise ValueError("Music and licence evidence must be stored in private S3/R2.")
        return value

    @field_validator("source_url", "licence_url")
    @classmethod
    def require_https_licence_urls(cls, value: HttpUrl) -> HttpUrl:
        if value.scheme != "https":
            raise ValueError("Music source and licence URLs must use HTTPS.")
        return value


class VoiceoverTask(BaseModel):
    job_id: str = Field(min_length=36, max_length=36)


class RenderTask(BaseModel):
    job_id: str = Field(min_length=36, max_length=36)


class RenderTask(BaseModel):
    job_id: str = Field(min_length=36, max_length=36)
    attempt: int = Field(default=1, ge=1, le=20)


class PublishTask(BaseModel):
    job_id: str = Field(min_length=36, max_length=36)
    attempt: int = Field(default=1, ge=1, le=20)
