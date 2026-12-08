from datetime import datetime, timezone
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import Base, engine, get_db
from app.models import ContentJob, JobStatus
from app.providers import StubScriptProvider
from app.schemas import JobCreate
from app.security import require_token

Base.metadata.create_all(bind=engine)
app = FastAPI(title="InfluencerOS API", version="0.1.0")
script_provider = StubScriptProvider()


@app.get("/health")
def health():
    return {
        "status": "ok",
        "environment": settings.app_env,
        "publishing_enabled": settings.publish_enabled and not settings.dry_run,
    }


@app.post("/v1/jobs", dependencies=[Depends(require_token)])
async def create_job(payload: JobCreate, db: Session = Depends(get_db)):
    existing = db.scalar(
        select(ContentJob).where(ContentJob.idempotency_key == payload.idempotency_key)
    )
    if existing:
        return {"id": existing.id, "status": existing.status.value, "duplicate": True}

    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    monthly_spend = db.scalar(
        select(func.coalesce(func.sum(ContentJob.estimated_cost_inr), 0)).where(
            ContentJob.created_at >= month_start,
            ContentJob.status.notin_([JobStatus.FAILED, JobStatus.BLOCKED_BUDGET]),
        )
    ) or 0
    estimated = payload.estimated_generation_seconds * settings.estimated_inr_per_generated_second

    if float(monthly_spend) + estimated > settings.monthly_budget_inr:
        job = ContentJob(
            id=str(uuid4()),
            idempotency_key=payload.idempotency_key,
            idea=payload.idea,
            status=JobStatus.BLOCKED_BUDGET,
            estimated_cost_inr=0,
            error="Monthly budget cap would be exceeded.",
        )
        db.add(job)
        db.commit()
        raise HTTPException(status_code=402, detail={"job_id": job.id, "reason": job.error})

    job = ContentJob(
        id=str(uuid4()),
        idempotency_key=payload.idempotency_key,
        idea=payload.idea,
        status=JobStatus.IDEA,
        estimated_cost_inr=estimated,
    )
    db.add(job)
    db.commit()
    return {
        "id": job.id,
        "status": job.status.value,
        "estimated_cost_inr": estimated,
        "next": "script_generation",
    }


@app.post("/v1/jobs/{job_id}/script", dependencies=[Depends(require_token)])
async def generate_script(job_id: str, db: Session = Depends(get_db)):
    job = db.get(ContentJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    job.script = await script_provider.create_script(job.idea)
    job.status = JobStatus.SCRIPTED
    db.commit()
    return {"id": job.id, "status": job.status.value, "script": job.script}


@app.get("/v1/jobs/{job_id}", dependencies=[Depends(require_token)])
def get_job(job_id: str, db: Session = Depends(get_db)):
    job = db.get(ContentJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "id": job.id,
        "idea": job.idea,
        "status": job.status.value,
        "estimated_cost_inr": job.estimated_cost_inr,
        "final_video_uri": job.final_video_uri,
        "publish_receipts": job.publish_receipts,
        "error": job.error,
    }
