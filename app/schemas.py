from pydantic import BaseModel, Field
from typing import Optional

class JobCreate(BaseModel):
    idea: str = Field(min_length=8, max_length=1000)
    duration_seconds: int = Field(default=15, ge=5, le=30)
    idempotency_key: str = Field(min_length=8, max_length=160)
    estimated_generation_seconds: int = Field(default=5, ge=0, le=30)
