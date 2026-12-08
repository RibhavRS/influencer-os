import asyncio
import json
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import Base, engine, get_db
from app.models import ContentJob, JobStatus
from app.providers import ContentProviderError, get_content_provider
from app.schemas import IdeaRequest, JobCreate, VideoGenerateRequest
from app.security import require_token
from app.storage import ObjectStorage, ObjectStorageNotConfigured
from app.video_providers import ReplicateVideoProvider

Base.metadata.create_all(bind=engine)
app = FastAPI(title="InfluencerOS API", version="0.6.0")
content_provider = get_content_provider()


def get_video_provider():
    if settings.video_provider != "replicate" or not settings.replicate_api_token:
        return None
    return ReplicateVideoProvider(
        api_token=settings.replicate_api_token,
        model=settings.replicate_model,
        resolution=settings.replicate_resolution,
    )


def _script_package(raw_script: str) -> dict:
    try:
        value = json.loads(raw_script)
    except (TypeError, json.JSONDecodeError):
        return {"legacy_script": raw_script}
    return value if isinstance(value, dict) else {"legacy_script": raw_script}


def _script_text(package: dict) -> str:
    return (
        f"Hook: {package.get('hook', '')}\n"
        f"Voiceover: {package.get('voiceover', '')}"
    ).strip()


@app.get("/health")
def health():
    return {
        "status": "ok",
        "environment": settings.app_env,
        "video_provider": settings.video_provider,
        "llm_provider": settings.llm_provider,
        "publishing_enabled": settings.publish_enabled and not settings.dry_run,
    }


@app.post("/v1/planning/ideas", dependencies=[Depends(require_token)])
async def generate_daily_ideas(payload: IdeaRequest):
    """Generate candidate ideas. Live trend research is a separate future adapter."""
    try:
        ideas = await content_provider.generate_ideas(payload.context, payload.count)
    except ContentProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {
        "ideas": ideas,
        "count": len(ideas),
        "trend_research_included": False,
        "note": "Ideas are AI-generated from Aanya's content pillars and supplied context; no live trend feed was queried.",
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
            ContentJob.status != JobStatus.BLOCKED_BUDGET,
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
        package = _script_package(job.script)
        return {
            "id": job.id,
            "status": job.status.value,
            "script": _script_text(package),
            "script_package": package,
            "duplicate": True,
        }
    try:
        package = await content_provider.create_script(job.idea)
    except ContentProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    job.script = json.dumps(package, ensure_ascii=False)
    job.status = JobStatus.SCRIPTED
    db.commit()
    return {
        "id": job.id,
        "status": job.status.value,
        "script": _script_text(package),
        "script_package": package,
    }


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

    try:
        ObjectStorage()
    except ObjectStorageNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    num_frames = payload.duration_seconds * 16 + 1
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
    if not previous:
        raise HTTPException(
            status_code=409,
            detail="No video generation prediction exists for this job.",
        )

    if previous.get("status") == "succeeded" and previous.get("output_url"):
        result = previous
    else:
        if not previous.get("poll_url"):
            raise HTTPException(
                status_code=409,
                detail="Prediction ID is missing; reconciliation is required before retry.",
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
        if updated.get("stored_uri"):
            job.final_video_uri = updated["stored_uri"]
            job.status = JobStatus.EDITING
            job.error = None
        elif not updated.get("output_url"):
            job.status = JobStatus.FAILED
            job.error = "Video provider reported success without a usable output URL."
        else:
            try:
                storage = ObjectStorage()
                stored_uri = await asyncio.to_thread(
                    storage.copy_remote_video,
                    updated["output_url"],
                    f"jobs/{job.id}/scene-01.mp4",
                )
                updated["stored_uri"] = stored_uri
                updated["output_url"] = None
                receipts["video_generation"] = updated
                job.publish_receipts = receipts
                job.final_video_uri = stored_uri
                job.status = JobStatus.EDITING
                job.error = None
            except Exception as exc:
                job.status = JobStatus.STORAGE_PENDING
                job.error = f"Generated clip awaits private storage: {str(exc)[:500]}"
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
        "final_video_uri": job.final_video_uri,
        "video_generation": receipts["video_generation"],
        "error": job.error,
        "next": "render_and_qc" if job.status == JobStatus.EDITING else "poll_or_reconcile",
    }


@app.get("/v1/jobs/{job_id}", dependencies=[Depends(require_token)])
def get_job(job_id: str, db: Session = Depends(get_db)):
    job = db.get(ContentJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    package = _script_package(job.script) if job.script else None
    return {
        "id": job.id,
        "idea": job.idea,
        "script": _script_text(package) if package else None,
        "script_package": package,
        "status": job.status.value,
        "estimated_cost_inr": job.estimated_cost_inr,
        "final_video_uri": job.final_video_uri,
        "publish_receipts": job.publish_receipts,
        "error": job.error,
    }
