from datetime import datetime, timezone
from uuid import uuid4
import asyncio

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
from app.storage import ObjectStorage

Base.metadata.create_all(bind=engine)
app = FastAPI(title="InfluencerOS API", version="0.4.0")
script_provider = StubScriptProvider()


def get_video_provider():
    if settings.video_provider != "replicate" or not settings.replicate_api_token:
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
    estimated = (
        payload.estimated_generation_seconds
        * settings.estimated_inr_per_generated_second
    )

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
        raise HTTPException(
            status_code=402,
            detail={"job_id": job.id, "reason": job.error},
        )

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
        return {
            "id": job.id,
            "status": job.status.value,
            "script": job.script,
            "duplicate": True,
        }
    job.script = await script_provider.create_script(job.idea)
    job.status = JobStatus.SCRIPTED
    db.commit()
    return {"id": job.id, "status": job.status.value, "script": job.script}


@app.post("/v1/jobs/{job_id}/video", dependencies=[Depends(require_token)])
async def generate_video(
    job_id: str,
    payload: VideoGenerateRequest,
    db: Session = Depends(get_db),
):
    job = db.get(ContentJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if not job.script:
        raise HTTPException(
            status_code=409,
            detail="Generate the script before generating video.",
        )

    receipts = dict(job.publish_receipts or {})
    previous = receipts.get("video_generation")
    if previous:
        # Never repeat a billable submit if the API caller retries.
        return {
            "id": job.id,
            "status": job.status.value,
            "video_generation": previous,
            "duplicate": True,
        }

    provider = get_video_provider()
    if provider is None:
        raise HTTPException(
            status_code=503,
            detail="Video provider is not configured. No paid generation request was submitted.",
        )

    num_frames = payload.duration_seconds * 16 + 1
    # Save intent before the paid provider call. A timeout is ambiguous; it
    # must be reconciled before any retry can submit another paid prediction.
    receipts["video_generation"] = {
        "status": "submission_pending",
        "provider": "replicate",
        "model": settings.replicate_model,
        "duration_seconds": payload.duration_seconds,
        "num_frames": num_frames,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "reconciliation_required_on_timeout": True,
    }
    job.publish_receipts = receipts
    job.status = JobStatus.GENERATING
    db.commit()

    try:
        prediction = await provider.submit(
            prompt=payload.prompt,
            reference_image_url=str(payload.reference_image_url),
            num_frames=num_frames,
        )
    except Exception as exc:
        receipts["video_generation"] = {
            **receipts["video_generation"],
            "status": "submission_uncertain",
            "error": str(exc)[:1000],
        }
        job.publish_receipts = receipts
        job.error = "Video submission outcome is uncertain; reconcile before any retry."
        db.commit()
        raise HTTPException(status_code=502, detail=job.error) from exc

    receipts["video_generation"] = {
        **receipts["video_generation"],
        **prediction,
    }
    job.publish_receipts = receipts
    db.commit()
    return {
        "id": job.id,
        "status": job.status.value,
        "video_generation": receipts["video_generation"],
    }


@app.post("/v1/jobs/{job_id}/video/poll", dependencies=[Depends(require_token)])
async def poll_video_generation(job_id: str, db: Session = Depends(get_db)):
    job = db.get(ContentJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    receipts = dict(job.publish_receipts or {})
    previous = receipts.get("video_generation")
    if not previous or not previous.get("poll_url"):
        raise HTTPException(
            status_code=409,
            detail="No video generation prediction exists for this job.",
        )

    provider = get_video_provider()
    if provider is None:
        raise HTTPException(
            status_code=503,
            detail="Configured video provider is unavailable.",
        )

    try:
        result = await provider.poll(previous["poll_url"])
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Video provider polling failed: {exc}",
        ) from exc

    updated = {**previous, **result}
    receipts["video_generation"] = updated
    job.publish_receipts = receipts

    if result["status"] == "succeeded":
        if not result.get("output_url"):
            job.status = JobStatus.FAILED
            job.error = "Video provider reported success without a usable output URL."
        else:
            # Replicate output links are temporary. Copy into private R2 storage
            # before moving out of GENERATING; use a deterministic key so a retry
            # cannot create duplicate objects.
            try:
                storage = ObjectStorage()
                object_uri = await asyncio.to_thread(
                    storage.copy_remote_video,
                    result["output_url"],
                    f"jobs/{job.id}/generated-scene.mp4",
                )
            except Exception as exc:
                job.status = JobStatus.GENERATING
                job.error = f"Generated clip awaits private storage copy: {str(exc)[:500]}"
                updated["storage_status"] = "pending"
            else:
                updated["storage_uri"] = object_uri
                job.final_video_uri = object_uri
                job.status = JobStatus.EDITING
                job.error = None
            receipts["video_generation"] = updated
            job.publish_receipts = receipts
    elif result["status"] in {"failed", "canceled"}:
        job.status = JobStatus.FAILED
        job.error = str(
            result.get("error") or f"Video generation {result['status']}."
        )
    else:
        job.status = JobStatus.GENERATING

    db.commit()
    return {
        "id": job.id,
        "status": job.status.value,
        "video_generation": updated,
        "next": "store_render_and_qc"
        if job.status == JobStatus.EDITING
        else "poll_or_reconcile",
    }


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
