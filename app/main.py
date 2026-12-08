from datetime import datetime, timezone
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import Base, engine, get_db
from app.models import ContentJob, JobStatus
from app.providers import StubScriptProvider
from app.schemas import JobCreate, VideoGenerateRequest
from app.security import require_token
from app.video_providers import ReplicateVideoProvider

Base.metadata.create_all(bind=engine)
app = FastAPI(title="InfluencerOS API", version="0.2.0")
script_provider = StubScriptProvider()


def get_video_provider():
    if settings.video_provider != "replicate":
        return None
    if not settings.replicate_api_token:
        return None
    return ReplicateVideoProvider(
        api_token=settings.replicate_api_token,
        model=settings.replicate_model,
        resolution=settings.replicate_resolution,
    )


@app.get("/health")
def health():
    return {
        "status": "ok",
        "environment": settings.app_env,
        "video_provider": settings.video_provider,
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
    if job.script:
        return {"id": job.id, "status": job.status.value, "script": job.script, "duplicate": True}
    job.script = await script_provider.create_script(job.idea)
    job.status = JobStatus.SCRIPTED
    db.commit()
    return {"id": job.id, "status": job.status.value, "script": job.script}


@app.post("/v1/jobs/{job_id}/video", dependencies=[Depends(require_token)])
async def generate_video(job_id: str, payload: VideoGenerateRequest, db: Session = Depends(get_db)):
    job = db.get(ContentJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if not job.script:
        raise HTTPException(status_code=409, detail="Generate the script before generating video.")

    previous = (job.publish_receipts or {}).get("video_generation")
    if previous:
        # Never submit the same paid generation twice when a request is retried.
        return {"id": job.id, "status": job.status.value,
                "video_generation": previous, "duplicate": True}

    provider = get_video_provider()
    if provider is None:
        raise HTTPException(
            status_code=503,
            detail="Video provider is not configured. No paid generation request was submitted.",
        )

    try:
        prediction = await provider.submit(
            prompt=payload.prompt,
            reference_image_url=str(payload.reference_image_url),
            num_frames=payload.num_frames,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Video provider submission failed: {exc}") from exc

    receipts = dict(job.publish_receipts or {})
    receipts["video_generation"] = prediction
    job.publish_receipts = receipts
    job.status = JobStatus.GENERATING
    db.commit()
    return {"id": job.id, "status": job.status.value, "video_generation": prediction}


@app.post("/v1/jobs/{job_id}/video/poll", dependencies=[Depends(require_token)])
async def poll_video_generation(job_id: str, db: Session = Depends(get_db)):
    job = db.get(ContentJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    receipts = dict(job.publish_receipts or {})
    previous = receipts.get("video_generation")
    if not previous or not previous.get("poll_url"):
        raise HTTPException(status_code=409, detail="No video generation prediction exists for this job.")

    provider = get_video_provider()
    if provider is None:
        raise HTTPException(status_code=503, detail="Configured video provider is unavailable.")

    try:
        result = await provider.poll(previous["poll_url"])
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Video provider polling failed: {exc}") from exc

    updated = {**previous, **result}
    receipts["video_generation"] = updated
    job.publish_receipts = receipts

    if result["status"] == "succeeded":
        if not result.get("output_url"):
            job.status = JobStatus.FAILED
            job.error = "Video provider reported success without an output URL."
        else:
            # EDITING is intentionally not PUBLISHED: storage, captions, audio,
            # music licensing, and QC still need to run before any upload.
            job.status = JobStatus.EDITING
    elif result["status"] in {"failed", "canceled"}:
        job.status = JobStatus.FAILED
        job.error = str(result.get("error") or f"Video generation {result['status']}.")
    else:
        job.status = JobStatus.GENERATING

    db.commit()
    return {"id": job.id, "status": job.status.value, "video_generation": updated,
            "next": "render_and_qc" if job.status == JobStatus.EDITING else "poll_or_review"}


@app.get("/v1/jobs/{job_id}", dependencies=[Depends(require_token)])
def get_job(job_id: str, db: Session = Depends(get_db)):
    job = db.get(ContentJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "id": job.id,
        "idea": job.idea,
        "script": job.script,
        "status": job.status.value,
        "estimated_cost_inr": job.estimated_cost_inr,
        "final_video_uri": job.final_video_uri,
        "publish_receipts": job.publish_receipts,
        "error": job.error,
    }
