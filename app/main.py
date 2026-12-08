import asyncio
import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.audio_pipeline import assemble_phrase_voiceover
from app.gemini_tts import GeminiTTSProvider, GeminiTTSError
from app.cloud_tasks import CloudTaskDispatcher
from app.db import Base, engine, get_db
from app.models import ContentJob, JobStatus
from app.providers import ContentProviderError, get_content_provider
from app.licensing import MusicLicenseRecord, validate_cross_platform_music
from app.music_catalog import MusicCatalogueError, select_licensed_track
from app.music import generate_original_ambient_bed
from app.render import render_vertical_short_from_one_generated_scene
from app.qc import quality_check
from app.vertex_content_provider import VertexContentProvider
from app.schemas import IdeaRequest, JobCreate, VideoGenerateRequest, VideoPollTask, VoiceoverTask, RenderTask, RenderRequest, PublishTask
from app.publish_workflow import publish_qc_approved_job
from app.security import require_cloud_scheduler_identity, require_cloud_task_identity, require_token
from app.storage import ObjectStorage, ObjectStorageNotConfigured
from app.video_providers import ReplicateVideoProvider
from app.publish_api import router as publish_router

Base.metadata.create_all(bind=engine)
app = FastAPI(title="InfluencerOS API", version="0.7.0")
app.include_router(publish_router)
if settings.llm_provider == "vertex":
    content_provider = VertexContentProvider(
        project=settings.vertex_project,
        location=settings.vertex_location,
        model=settings.vertex_text_model,
        max_output_tokens=settings.llm_max_output_tokens,
    )
else:
    content_provider = get_content_provider()

def get_cloud_task_dispatcher():
    if not settings.cloud_tasks_enabled:
        return None
    return CloudTaskDispatcher()


def enqueue_video_poll(job_id: str, attempt: int, delay_seconds: int = 20):
    dispatcher = get_cloud_task_dispatcher()
    if dispatcher is None:
        return None
    return dispatcher.enqueue_video_poll(job_id, attempt, delay_seconds)


def enqueue_voiceover(job_id: str):
    dispatcher = get_cloud_task_dispatcher()
    if dispatcher is None:
        return None
    return dispatcher.enqueue_voiceover(job_id)


def enqueue_render(job_id: str):
    dispatcher = get_cloud_task_dispatcher()
    if dispatcher is None:
        return None
    return dispatcher.enqueue_render(job_id)


def get_tts_provider():
    if settings.tts_provider != "vertex" or not settings.vertex_project:
        return None
    return GeminiTTSProvider(
        project_id=settings.vertex_project,
        location=settings.vertex_location,
        model=settings.tts_model,
        voice=settings.tts_voice,
        style=settings.tts_style,
    )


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



ORIGINAL_MUSIC_SOURCE_URL = "https://github.com/RibhavRS/influencer-os/blob/main/app/music.py"
ORIGINAL_MUSIC_LICENCE_URL = "https://github.com/RibhavRS/influencer-os/blob/main/docs/MUSIC_PROVENANCE.md"
ORIGINAL_MUSIC_USAGE_GRANT = (
    "Original audio synthesized by InfluencerOS from oscillator functions; no third-party "
    "recordings, samples, soundfonts or referenced songs are used. The project owner grants "
    "the Aanya channel operator a worldwide, royalty-free, non-exclusive licence to synchronize, "
    "reproduce, publish, distribute, edit and monetize this generated track in content on "
    "Instagram, YouTube and other social/video platforms, without attribution. Keep this "
    "provenance record as evidence. This grant does not guarantee that automated rights systems "
    "will never produce a false-positive match."
)


async def ensure_original_music_track(job: ContentJob, db: Session, storage: ObjectStorage) -> MusicLicenseRecord:
    """Generate one original no-sample ambient bed per job and persist its provenance."""
    receipts = dict(job.publish_receipts or {})
    previous = receipts.get("music") or {}
    if previous.get("status") == "stored":
        record = MusicLicenseRecord(
            track_id=previous["track_id"],
            title=previous["title"],
            source_url=previous["source_url"],
            licence_url=previous["licence_url"],
            permitted_platforms=set(previous["permitted_platforms"]),
            commercial_use_allowed=previous["commercial_use_allowed"],
            attribution_required=previous["attribution_required"],
            attribution_text=previous.get("attribution_text"),
            evidence_uri=previous["evidence_uri"],
            object_uri=previous["object_uri"],
        )
        validate_cross_platform_music(record)
        return record

    wav_bytes, provenance = generate_original_ambient_bed(15)
    provenance["usage_grant"] = ORIGINAL_MUSIC_USAGE_GRANT
    provenance["source_url"] = ORIGINAL_MUSIC_SOURCE_URL
    provenance["licence_url"] = ORIGINAL_MUSIC_LICENCE_URL
    music_uri = await asyncio.to_thread(
        storage.put_bytes,
        f"jobs/{job.id}/original-ambient.wav",
        wav_bytes,
        "audio/wav",
    )
    provenance_uri = await asyncio.to_thread(
        storage.put_bytes,
        f"jobs/{job.id}/music-provenance.json",
        json.dumps(provenance, ensure_ascii=False, indent=2).encode("utf-8"),
        "application/json",
    )

    record = MusicLicenseRecord(
        track_id=provenance["track_id"],
        title=provenance["title"],
        source_url=ORIGINAL_MUSIC_SOURCE_URL,
        licence_url=ORIGINAL_MUSIC_LICENCE_URL,
        permitted_platforms=set(provenance["permitted_platforms"]),
        commercial_use_allowed=True,
        attribution_required=False,
        attribution_text=None,
        evidence_uri=provenance_uri,
        object_uri=music_uri,
    )
    validate_cross_platform_music(record)

    receipts["music"] = {
        "status": "stored",
        "track_id": record.track_id,
        "title": record.title,
        "source_url": record.source_url,
        "licence_url": record.licence_url,
        "permitted_platforms": sorted(record.permitted_platforms),
        "commercial_use_allowed": record.commercial_use_allowed,
        "attribution_required": record.attribution_required,
        "attribution_text": None,
        "object_uri": record.object_uri,
        "evidence_uri": record.evidence_uri,
        "sha256": provenance["sha256"],
        "duration_seconds": provenance["duration_seconds"],
        "origin": provenance["origin"],
        "third_party_recordings": False,
        "third_party_samples": False,
        "third_party_melody_or_soundfont": False,
        "usage_grant": ORIGINAL_MUSIC_USAGE_GRANT,
    }
    job.publish_receipts = receipts
    db.commit()
    return record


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


@app.post("/v1/daily/run", dependencies=[Depends(require_token)])
async def run_daily_content(db: Session = Depends(get_db)):
    """Idempotent India-time daily content run: reserve, ideate, script."""
    run_date = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    idempotency_key = f"aanya-daily-{run_date}"
    placeholder = f"PENDING_DAILY_IDEA:{run_date}"

    existing = db.scalar(
        select(ContentJob).where(ContentJob.idempotency_key == idempotency_key)
    )
    if existing and existing.script:
        package = _script_package(existing.script)
        return {
            "id": existing.id,
            "status": existing.status.value,
            "duplicate": True,
            "idea": existing.idea,
            "script_package": package,
            "trend_research_included": False,
            "next": "video_generation",
        }

    if existing:
        job = existing
    else:
        created = await create_job(
            JobCreate(
                idea=placeholder,
                idempotency_key=idempotency_key,
                estimated_generation_seconds=5,
            ),
            db,
        )
        job = db.get(ContentJob, created["id"])
        if job is None:
            raise HTTPException(status_code=500, detail="Daily content job was not persisted.")

    # A pending placeholder means ideation failed or has not yet run. Reuse the
    # same reserved job on retries rather than creating another daily reservation.
    if job.idea.startswith("PENDING_DAILY_IDEA:"):
        recent_rows = db.scalars(
            select(ContentJob.idea)
            .where(ContentJob.id != job.id)
            .order_by(ContentJob.created_at.desc())
            .limit(20)
        ).all()
        recent_titles = []
        for raw_idea in recent_rows:
            try:
                parsed = json.loads(raw_idea)
                recent_titles.append(parsed.get("title", raw_idea) if isinstance(parsed, dict) else raw_idea)
            except (TypeError, json.JSONDecodeError):
                recent_titles.append(raw_idea)
        context = (
            "Aanya's brand: warm, relatable lifestyle diary. "
            "Preferred pillars: cafes, everyday routines, fashion, low-key travel, personality-led mini-vlogs. "
            "Recent topics to avoid: " + "; ".join(recent_titles)
        )
        try:
            ideas = await content_provider.generate_ideas(context, count=5)
        except ContentProviderError as exc:
            job.error = f"Ideation failed: {str(exc)[:500]}"
            db.commit()
            raise HTTPException(status_code=502, detail=job.error) from exc
        if not ideas:
            job.error = "Ideation returned no usable ideas."
            db.commit()
            raise HTTPException(status_code=502, detail=job.error)

        selected = ideas[0]
        job.idea = json.dumps(selected, ensure_ascii=False)
        receipts = dict(job.publish_receipts or {})
        receipts["content_plan"] = {
            "run_date": run_date,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "candidate_ideas": ideas,
            "selected_idea": selected,
            "trend_research_included": False,
            "selection_policy": "first provider-ranked idea",
        }
        job.publish_receipts = receipts
        job.error = None
        db.commit()

    if not job.script:
        try:
            script_package = await content_provider.create_script(job.idea)
        except ContentProviderError as exc:
            job.error = f"Script generation failed: {str(exc)[:500]}"
            db.commit()
            raise HTTPException(status_code=502, detail=job.error) from exc
        job.script = json.dumps(script_package, ensure_ascii=False)
        job.status = JobStatus.SCRIPTED
        job.error = None
        db.commit()
    else:
        script_package = _script_package(job.script)

    return {
        "id": job.id,
        "status": job.status.value,
        "duplicate": False,
        "idea": job.idea,
        "script_package": script_package,
        "estimated_generation_reserve_inr": job.estimated_cost_inr,
        "trend_research_included": False,
        "next": "video_generation",
    }


@app.post(
    "/internal/scheduler/daily-content",
    dependencies=[Depends(require_cloud_scheduler_identity)],
)
async def run_scheduled_daily_content(db: Session = Depends(get_db)):
    """Cloud Scheduler entrypoint: ideate, script, then submit the single budgeted video scene."""
    plan = await run_daily_content(db)
    job = db.get(ContentJob, plan["id"])
    if job is None:
        raise HTTPException(status_code=500, detail="Daily job disappeared after planning.")

    receipts = dict(job.publish_receipts or {})
    existing_video = receipts.get("video_generation")
    if existing_video:
        return {
            "id": job.id,
            "status": job.status.value,
            "daily_plan": plan,
            "video_generation": existing_video,
            "duplicate": True,
            "next": "poll_or_continue_existing_generation",
        }

    if settings.video_provider != "replicate" or not settings.replicate_api_token:
        return {
            "id": job.id,
            "status": job.status.value,
            "daily_plan": plan,
            "next": "configure_video_provider",
            "message": "Daily idea and script are ready; video generation is not configured.",
        }
    if not settings.aanya_reference_object_uri:
        return {
            "id": job.id,
            "status": job.status.value,
            "daily_plan": plan,
            "next": "upload_aanya_reference",
            "message": "Upload Aanya's approved master reference image to private R2 and set AANYA_REFERENCE_OBJECT_URI.",
        }

    package = _script_package(job.script)
    scenes = package.get("scenes") if isinstance(package, dict) else None
    scene = next(
        (
            item for item in (scenes or [])
            if isinstance(item, dict) and item.get("scene_type") == "image_to_video"
        ),
        None,
    )
    if not scene:
        raise HTTPException(status_code=422, detail="Script has no image_to_video scene.")

    try:
        storage = ObjectStorage()
        reference_url = await asyncio.to_thread(
            storage.create_download_url,
            settings.aanya_reference_object_uri,
            900,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Could not create a short-lived Aanya reference URL: {str(exc)[:400]}",
        ) from exc

    prompt = scene.get("generation_prompt", "")
    if not isinstance(prompt, str) or len(prompt.strip()) < 12:
        raise HTTPException(status_code=422, detail="Generated scene prompt is missing or too short.")

    video_result = await generate_video(
        job.id,
        VideoGenerateRequest(
            prompt=prompt,
            reference_image_url=reference_url,
            duration_seconds=5,
        ),
        db,
    )
    return {
        "id": job.id,
        "status": video_result["status"],
        "daily_plan": plan,
        "video_generation": video_result.get("video_generation"),
        "next": "cloud_task_polling" if settings.cloud_tasks_enabled else "manual_video_poll",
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


@app.post("/v1/jobs/{job_id}/voiceover", dependencies=[Depends(require_token)])
async def generate_voiceover(job_id: str, db: Session = Depends(get_db)):
    """Generate phrase-level Zephyr audio and duration-aligned subtitles in private R2."""
    job = db.get(ContentJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if not job.script:
        raise HTTPException(status_code=409, detail="Generate the script before voiceover.")

    receipts = dict(job.publish_receipts or {})
    previous = receipts.get("voiceover")
    if previous and previous.get("status") == "stored":
        return {"id": job.id, "status": job.status.value, "voiceover": previous, "duplicate": True}
    if previous and previous.get("status") in {"synthesis_pending", "storage_pending", "reconciliation_required"}:
        raise HTTPException(
            status_code=409,
            detail="A voiceover attempt is already pending reconciliation. Do not synthesize it again automatically.",
        )

    package = _script_package(job.script)
    transcript = package.get("voiceover")
    if not isinstance(transcript, str) or not transcript.strip():
        raise HTTPException(status_code=422, detail="Script package has no valid voiceover transcript.")
    phrases = package.get("voiceover_segments")
    if not isinstance(phrases, list) or not phrases:
        # Legacy/test scripts can still be narrated as one continuous cue. New
        # scripts must supply phrase segments, which are validated by providers.py.
        phrases = [transcript.strip()]
    if not all(isinstance(phrase, str) and phrase.strip() for phrase in phrases):
        raise HTTPException(status_code=422, detail="Voiceover phrases must be non-empty strings.")
    normalized_transcript = " ".join(transcript.split())
    normalized_phrases = " ".join(" ".join(phrase.strip() for phrase in phrases).split())
    if normalized_transcript != normalized_phrases:
        raise HTTPException(
            status_code=422,
            detail="Phrase segments must reproduce the complete voiceover text verbatim and in order.",
        )

    provider = get_tts_provider()
    if provider is None:
        raise HTTPException(
            status_code=503,
            detail="Vertex Gemini TTS is not configured. No synthesis request was submitted.",
        )
    try:
        storage = ObjectStorage()
    except ObjectStorageNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    # Persist intent before any paid request. If a request outcome becomes
    # ambiguous, the next call must reconcile rather than synthesize duplicates.
    voiceover_receipt = {
        "status": "synthesis_pending",
        "provider": "vertex",
        "model": settings.tts_model,
        "voice": settings.tts_voice,
        "phrases": len(phrases),
        "audio_object_key": f"jobs/{job.id}/voiceover.wav",
        "captions_object_key": f"jobs/{job.id}/captions.srt",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    receipts["voiceover"] = voiceover_receipt
    job.publish_receipts = receipts
    db.commit()

    wav_segments = []
    try:
        for phrase in phrases:
            wav_segments.append(await provider.synthesize(phrase.strip()))
        voiceover_bytes, captions_srt, segment_durations = assemble_phrase_voiceover(
            phrases, wav_segments, gap_ms=80
        )
    except Exception as exc:
        voiceover_receipt["status"] = "reconciliation_required"
        voiceover_receipt["error"] = str(exc)[:800]
        receipts["voiceover"] = voiceover_receipt
        job.publish_receipts = receipts
        job.error = "Voiceover synthesis/assembly outcome is uncertain; do not retry automatically."
        db.commit()
        raise HTTPException(status_code=502, detail=job.error) from exc

    try:
        audio_uri = await asyncio.to_thread(
            storage.put_bytes,
            voiceover_receipt["audio_object_key"],
            voiceover_bytes,
            "audio/wav",
        )
        captions_uri = await asyncio.to_thread(
            storage.put_bytes,
            voiceover_receipt["captions_object_key"],
            captions_srt.encode("utf-8"),
            "application/x-subrip",
        )
    except Exception as first_error:
        # A repeated PUT to deterministic object keys is idempotent. Retry the
        # storage handoff with the exact same bytes; never resynthesize here.
        try:
            audio_uri = await asyncio.to_thread(
                storage.put_bytes,
                voiceover_receipt["audio_object_key"],
                voiceover_bytes,
                "audio/wav",
            )
            captions_uri = await asyncio.to_thread(
                storage.put_bytes,
                voiceover_receipt["captions_object_key"],
                captions_srt.encode("utf-8"),
                "application/x-subrip",
            )
        except Exception as second_error:
            voiceover_receipt["status"] = "storage_pending"
            voiceover_receipt["error"] = (
                f"Voiceover/captions generated but private R2 storage did not confirm: "
                f"{str(second_error)[:400]}"
            )
            receipts["voiceover"] = voiceover_receipt
            job.publish_receipts = receipts
            db.commit()
            raise HTTPException(status_code=503, detail=voiceover_receipt["error"]) from first_error

    durations = [round(value, 3) for value in segment_durations]
    voiceover_receipt.update({
        "status": "stored",
        "audio_uri": audio_uri,
        "captions_uri": captions_uri,
        "mime_type": "audio/wav",
        "captions_mime_type": "application/x-subrip",
        "size_bytes": len(voiceover_bytes),
        "captions_size_bytes": len(captions_srt.encode("utf-8")),
        "segment_durations_seconds": durations,
        "total_duration_seconds": round(sum(segment_durations) + 0.08 * (len(phrases) - 1), 3),
        "caption_cues": len(phrases),
    })
    receipts["voiceover"] = voiceover_receipt
    job.publish_receipts = receipts
    if job.final_video_uri:
        job.status = JobStatus.EDITING
    job.error = None
    db.commit()
    return {"id": job.id, "status": job.status.value, "voiceover": voiceover_receipt}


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

    # Cloud Tasks keeps polling alive even when Cloud Run scales to zero.
    if settings.cloud_tasks_enabled:
        try:
            task = enqueue_video_poll(job.id, attempt=1, delay_seconds=20)
        except Exception as exc:
            job.error = (
                "Video generation was submitted, but the first polling task "
                f"could not be enqueued: {str(exc)[:400]}"
            )
            db.commit()
            raise HTTPException(status_code=503, detail=job.error) from exc
        receipts["video_generation"]["poll_attempt"] = 1
        receipts["video_generation"]["poll_task"] = task
        job.publish_receipts = receipts
        db.commit()

    return {
        "id": job.id,
        "status": job.status.value,
        "video_generation": receipts["video_generation"],
    }


async def _process_video_poll(
    job_id: str,
    db: Session,
    task_attempt: int | None = None,
):
    job = db.get(ContentJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    if job.status in {JobStatus.EDITING, JobStatus.QC_PASSED, JobStatus.PUBLISHING, JobStatus.PUBLISHED}:
        return {
            "id": job.id,
            "status": job.status.value,
            "final_video_uri": job.final_video_uri,
            "duplicate": True,
            "next": "continue_render_pipeline" if job.status == JobStatus.EDITING else "already_advanced",
        }

    receipts = dict(job.publish_receipts or {})
    previous = receipts.get("video_generation")
    if not previous:
        raise HTTPException(
            status_code=409,
            detail="No video generation prediction exists for this job.",
        )

    current_attempt = task_attempt or int(previous.get("poll_attempt", 1))

    # A provider may have succeeded while the R2 copy failed. Reuse the stored
    # output URL on retry rather than polling or submitting another prediction.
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

    should_retry = False
    retry_delay = 20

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
                # Do not retain the time-limited Replicate output URL after a
                # durable private copy has been verified by the object store.
                updated["output_url"] = None
                receipts["video_generation"] = updated
                job.publish_receipts = receipts
                job.final_video_uri = stored_uri
                job.status = JobStatus.EDITING
                job.error = None
            except Exception as exc:
                # Keep the temporary URL for a bounded storage retry; never
                # submit another paid generation for this job.
                job.status = JobStatus.STORAGE_PENDING
                job.error = f"Generated clip awaits private storage: {str(exc)[:500]}"
                should_retry = True
                retry_delay = 45
    elif result["status"] in {"failed", "canceled"}:
        job.status = JobStatus.FAILED
        job.error = str(
            result.get("error") or f"Video generation {result['status']}."
        )
    else:
        job.status = JobStatus.GENERATING
        should_retry = True
        retry_delay = 20

    if should_retry and settings.cloud_tasks_enabled:
        next_attempt = current_attempt + 1
        if next_attempt > settings.cloud_tasks_max_video_poll_attempts:
            job.status = JobStatus.RECONCILIATION_REQUIRED
            job.error = (
                f"Video task retry limit ({settings.cloud_tasks_max_video_poll_attempts}) "
                "reached. Reconcile provider/storage state before resuming."
            )
        else:
            try:
                task = enqueue_video_poll(job.id, next_attempt, retry_delay)
            except Exception as exc:
                job.error = (
                    "The video stage remains pending, but the next Cloud Task "
                    f"could not be enqueued: {str(exc)[:400]}"
                )
                db.commit()
                raise HTTPException(status_code=503, detail=job.error) from exc
            updated["poll_attempt"] = next_attempt
            updated["poll_task"] = task
            receipts["video_generation"] = updated
            job.publish_receipts = receipts

    db.commit()

    # Once the generated clip has been durably copied into R2, continue the
    # pipeline via deterministic tasks. Each later stage is independently
    # idempotent and has its own Cloud Tasks execution record.
    next_stage = (
        "cloud_task_scheduled" if should_retry and settings.cloud_tasks_enabled
        else "poll_or_reconcile" if should_retry
        else "terminal"
    )
    stage_task = None
    if job.status == JobStatus.EDITING and settings.cloud_tasks_enabled:
        voiceover_receipt = (job.publish_receipts or {}).get("voiceover") or {}
        if voiceover_receipt.get("status") == "stored":
            try:
                stage_task = enqueue_render(job.id)
                next_stage = "render_task_scheduled"
            except Exception as exc:
                job.error = f"Could not enqueue render task: {str(exc)[:400]}"
                db.commit()
                raise HTTPException(status_code=503, detail=job.error) from exc
        else:
            try:
                stage_task = enqueue_voiceover(job.id)
                next_stage = "voiceover_task_scheduled"
            except Exception as exc:
                job.error = f"Could not enqueue voiceover task: {str(exc)[:400]}"
                db.commit()
                raise HTTPException(status_code=503, detail=job.error) from exc

    return {
        "id": job.id,
        "status": job.status.value,
        "final_video_uri": job.final_video_uri,
        "video_generation": receipts["video_generation"],
        "stage_task": stage_task,
        "error": job.error,
        "next": next_stage,
    }


@app.post("/v1/jobs/{job_id}/video/poll", dependencies=[Depends(require_token)])
async def poll_video_generation(job_id: str, db: Session = Depends(get_db)):
    return await _process_video_poll(job_id, db)


@app.post(
    "/internal/tasks/video-poll",
    dependencies=[Depends(require_cloud_task_identity)],
)
async def run_cloud_video_poll(payload: VideoPollTask, db: Session = Depends(get_db)):
    return await _process_video_poll(payload.job_id, db, payload.attempt)


@app.post(
    "/internal/tasks/voiceover",
    dependencies=[Depends(require_cloud_task_identity)],
)
async def run_cloud_voiceover(payload: VoiceoverTask, db: Session = Depends(get_db)):
    """Cloud Tasks callback: synthesize narration and schedule render after storage."""
    result = await generate_voiceover(payload.job_id, db)
    job = db.get(ContentJob, payload.job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    voiceover = (job.publish_receipts or {}).get("voiceover") or {}
    if voiceover.get("status") != "stored":
        raise HTTPException(status_code=503, detail="Voiceover is not durably stored yet.")
    try:
        task = enqueue_render(job.id)
    except Exception as exc:
        job.error = f"Voiceover is stored but render task could not be enqueued: {str(exc)[:400]}"
        db.commit()
        raise HTTPException(status_code=503, detail=job.error) from exc
    return {"id": job.id, "status": job.status.value, "voiceover": result, "render_task": task, "next": "render"}

@app.post(
    "/internal/tasks/render",
    dependencies=[Depends(require_cloud_task_identity)],
)
async def run_cloud_render(payload: RenderTask, db: Session = Depends(get_db)):
    """Render the master with original procedural music or a validated catalogue track."""
    if not settings.music_catalogue_uri.startswith("s3://"):
        job = db.get(ContentJob, payload.job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found.")
        storage = ObjectStorage()
        record = await ensure_original_music_track(job, db, storage)
    else:
        job = db.get(ContentJob, payload.job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found.")
        storage = ObjectStorage()
        try:
            _music_bytes, record = await asyncio.to_thread(
                select_licensed_track, storage, settings.music_catalogue_uri, job.id
            )
        except MusicCatalogueError as exc:
            job.error = f"Render is waiting for a valid cross-platform music licence: {str(exc)[:500]}"
            db.commit()
            raise HTTPException(status_code=503, detail=job.error) from exc
    if not record.object_uri or not record.evidence_uri:
        raise HTTPException(status_code=422, detail="Music record is missing its private asset or evidence URI.")

    from app.schemas import RenderRequest as RenderPayload
    request = RenderPayload(
        music_object_uri=record.object_uri,
        track_id=record.track_id,
        track_title=record.title,
        source_url=record.source_url,
        licence_url=record.licence_url,
        permitted_platforms=sorted(record.permitted_platforms),
        commercial_use_allowed=record.commercial_use_allowed,
        attribution_required=record.attribution_required,
        attribution_text=record.attribution_text,
        valid_until=record.valid_until.isoformat() if record.valid_until else None,
        evidence_uri=record.evidence_uri,
    )
    result = await render_content_job(job.id, request, db)
    if result.get("status") == JobStatus.QC_PASSED.value:
        if settings.publish_enabled and not settings.dry_run:
            try:
                task = CloudTaskDispatcher().enqueue_publish(
                    job.id,
                    attempt=1,
                    delay_seconds=15,
                )
            except Exception as exc:
                job.error = f"Video passed QC but publish task could not be enqueued: {str(exc)[:500]}"
                db.commit()
                raise HTTPException(status_code=503, detail=job.error) from exc
            result["publish_task"] = task
            result["next"] = "publish_task_scheduled"
        else:
            result["next"] = "publish_disabled_or_dry_run"
    return result


@app.post(
    "/internal/tasks/publish",
    dependencies=[Depends(require_cloud_task_identity)],
)
async def run_cloud_publish(payload: PublishTask, db: Session = Depends(get_db)):
    """Cloud Tasks callback for the two-platform publishing stage."""
    if not settings.publish_enabled or settings.dry_run:
        raise HTTPException(status_code=409, detail="Production publishing is disabled.")
    return await publish_qc_approved_job(payload.job_id, payload.attempt, db)


@app.post("/v1/jobs/{job_id}/render", dependencies=[Depends(require_token)])
async def render_content_job(
    job_id: str,
    payload: RenderRequest,
    db: Session = Depends(get_db),
):
    """Render the 15-second master; publishing remains a separate, gated stage."""
    job = db.get(ContentJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    receipts = dict(job.publish_receipts or {})
    previous = receipts.get("render")
    if previous and previous.get("status") == "qc_passed":
        return {
            "id": job.id,
            "status": job.status.value,
            "render": previous,
            "duplicate": True,
        }

    voiceover = receipts.get("voiceover") or {}
    if voiceover.get("status") != "stored":
        raise HTTPException(
            status_code=409,
            detail="A stored voiceover and timed captions are required before rendering.",
        )
    source_uri = job.final_video_uri
    if not source_uri:
        generation = receipts.get("video_generation") or {}
        source_uri = generation.get("stored_uri")
    if not source_uri:
        raise HTTPException(status_code=409, detail="A generated scene must be stored in R2 before rendering.")

    from datetime import date

    try:
        record = MusicLicenseRecord(
            track_id=payload.track_id,
            title=payload.track_title,
            source_url=str(payload.source_url),
            licence_url=str(payload.licence_url),
            permitted_platforms={platform.lower() for platform in payload.permitted_platforms},
            commercial_use_allowed=payload.commercial_use_allowed,
            attribution_required=payload.attribution_required,
            attribution_text=payload.attribution_text,
            valid_until=date.fromisoformat(payload.valid_until) if payload.valid_until else None,
            evidence_uri=payload.evidence_uri,
        )
        validate_cross_platform_music(record)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=f"Music licence rejected: {exc}") from exc

    try:
        storage = ObjectStorage()
        source_video = await asyncio.to_thread(storage.get_bytes, source_uri, 300 * 1024 * 1024)
        voiceover_bytes = await asyncio.to_thread(
            storage.get_bytes, voiceover["audio_uri"], 20 * 1024 * 1024
        )
        captions_bytes = await asyncio.to_thread(
            storage.get_bytes, voiceover["captions_uri"], 2 * 1024 * 1024
        )
        music_bytes = await asyncio.to_thread(
            storage.get_bytes, payload.music_object_uri, 20 * 1024 * 1024
        )
        # The saved licence evidence itself must exist in private storage.
        await asyncio.to_thread(storage.get_bytes, payload.evidence_uri, 5 * 1024 * 1024)
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Private R2 asset retrieval failed: {str(exc)[:500]}",
        ) from exc

    receipts["render"] = {
        "status": "rendering",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "target_duration_seconds": 15,
        "scene_strategy": "one generated scene plus two still-motion shots from extracted frames",
        "music_track_id": record.track_id,
    }
    job.publish_receipts = receipts
    db.commit()

    import tempfile
    from pathlib import Path

    try:
        with tempfile.TemporaryDirectory(prefix="influenceros-job-") as workspace:
            work = Path(workspace)
            source_path = work / "generated-scene.mp4"
            voice_path = work / "voiceover.wav"
            captions_path = work / "captions.srt"
            music_path = work / "licensed-music.bin"
            output_path = work / "aanya-final.mp4"

            source_path.write_bytes(source_video)
            voice_path.write_bytes(voiceover_bytes)
            captions_path.write_bytes(captions_bytes)
            music_path.write_bytes(music_bytes)

            manifest_path = await asyncio.to_thread(
                render_vertical_short_from_one_generated_scene,
                str(source_path),
                str(voice_path),
                str(music_path),
                str(captions_path),
                str(output_path),
                15,
                0.12,
            )
            qc = await asyncio.to_thread(
                quality_check,
                str(output_path),
                14.5,
                15.5,
                manifest_path,
            )
            if not qc.get("passed"):
                raise RuntimeError(f"Final video failed quality checks: {qc.get('reason')}")

            final_bytes = output_path.read_bytes()
            manifest_bytes = Path(manifest_path).read_bytes()

        final_uri = await asyncio.to_thread(
            storage.put_bytes,
            f"jobs/{job.id}/final-short.mp4",
            final_bytes,
            "video/mp4",
        )
        manifest_uri = await asyncio.to_thread(
            storage.put_bytes,
            f"jobs/{job.id}/render-receipt.json",
            manifest_bytes,
            "application/json",
        )
    except Exception as exc:
        receipts["render"] = {
            **receipts["render"],
            "status": "failed",
            "error": str(exc)[:1000],
            "failed_at": datetime.now(timezone.utc).isoformat(),
        }
        job.publish_receipts = receipts
        job.error = f"Render/QC failed: {str(exc)[:500]}"
        db.commit()
        raise HTTPException(status_code=422, detail=job.error) from exc

    license_receipt = {
        "track_id": record.track_id,
        "title": record.title,
        "source_url": record.source_url,
        "licence_url": record.licence_url,
        "permitted_platforms": sorted(record.permitted_platforms),
        "commercial_use_allowed": record.commercial_use_allowed,
        "attribution_required": record.attribution_required,
        "attribution_text": record.attribution_text,
        "valid_until": record.valid_until.isoformat() if record.valid_until else None,
        "evidence_uri": record.evidence_uri,
        "music_object_uri": payload.music_object_uri,
    }
    receipts["music_license"] = license_receipt
    receipts["render"] = {
        "status": "qc_passed",
        "final_video_uri": final_uri,
        "manifest_uri": manifest_uri,
        "duration_seconds": qc["duration"],
        "width": qc["width"],
        "height": qc["height"],
        "captions_burned_in": qc["captions"]["burned_in_render_receipt"],
        "caption_cue_count": qc["captions"]["cue_count"],
        "music_track_id": record.track_id,
        "music_licence_validated": True,
        "completed_at": datetime.now(timezone.utc).isoformat(),
    }
    job.publish_receipts = receipts
    job.status = JobStatus.QC_PASSED
    job.error = None
    db.commit()
    publish_task = None
    next_stage = "platform_publishing_not_enabled"
    if settings.publish_enabled and not settings.dry_run:
        try:
            publish_task = CloudTaskDispatcher().enqueue_publish(job.id, attempt=1, delay_seconds=15)
            next_stage = "platform_publish_task_scheduled"
        except Exception as exc:
            # The master remains QC-passed. A failed dispatch never re-renders
            # the master; operators can enqueue only the publishing stage.
            job.error = f"QC passed but the publishing task could not be enqueued: {str(exc)[:500]}"
            db.commit()
            raise HTTPException(status_code=503, detail=job.error) from exc

    return {
        "id": job.id,
        "status": job.status.value,
        "render": receipts["render"],
        "music_license": license_receipt,
        "publish_task": publish_task,
        "next": next_stage,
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
