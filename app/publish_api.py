"""Idempotent two-platform publishing workflow.

Irreversible operations are protected by persisted publish-intent receipts.
If an API call fails after the request may have reached the platform, the job
is marked RECONCILIATION_REQUIRED; the workflow never blindly repeats it.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.cloud_tasks import CloudTaskDispatcher
from app.db import get_db
from app.instagram_publisher import InstagramReelsPublisher, InstagramPublishError
from app.models import ContentJob, JobStatus
from app.schemas import PublishTask
from app.security import require_cloud_task_identity, require_token
from app.storage import ObjectStorage, ObjectStorageNotConfigured
from app.youtube_publisher import YouTubeShortsPublisher, YouTubePublishError

router = APIRouter()


def _script_package(raw_script: str | None) -> dict[str, Any]:
    if not raw_script:
        return {}
    try:
        parsed = json.loads(raw_script)
    except (TypeError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _persist(job: ContentJob, receipt: dict[str, Any], db: Session) -> None:
    receipts = dict(job.publish_receipts or {})
    receipts["publishing"] = receipt
    job.publish_receipts = receipts
    db.commit()


def _instagram_publisher() -> InstagramReelsPublisher:
    return InstagramReelsPublisher(
        ig_user_id=settings.meta_ig_user_id,
        access_token=settings.meta_access_token,
        graph_version=settings.meta_graph_api_version,
    )


def _youtube_publisher() -> YouTubeShortsPublisher:
    return YouTubeShortsPublisher(
        client_id=settings.youtube_client_id,
        client_secret=settings.youtube_client_secret,
        refresh_token=settings.youtube_refresh_token,
    )


def _youtube_metadata(package: dict[str, Any], idea: str) -> tuple[str, str, list[str]]:
    title = str(package.get("youtube_title") or package.get("title") or idea or "Aanya's Lifestyle Diary")
    title = title[:100]
    description = str(package.get("youtube_description") or package.get("instagram_caption") or "")
    hashtags = package.get("hashtags") or ["AanyaSharma", "Lifestyle", "Shorts"]
    if not isinstance(hashtags, list):
        hashtags = ["AanyaSharma", "Lifestyle", "Shorts"]
    tags = [str(tag).strip().lstrip("#") for tag in hashtags if str(tag).strip()]
    if "Shorts" not in {t.lower() for t in tags}:
        tags.append("Shorts")
    if "#Shorts" not in description:
        description = f"{description.strip()}\n\n#Shorts".strip()
    return title, description[:5000], tags[:20]


def _schedule_next_publish(job: ContentJob, attempt: int, db: Session) -> dict[str, Any] | None:
    if not settings.cloud_tasks_enabled:
        return None
    next_attempt = attempt + 1
    if next_attempt > 20:
        job.status = JobStatus.RECONCILIATION_REQUIRED
        job.error = "Publishing poll retry limit reached; reconcile platform state."
        db.commit()
        return None
    try:
        task = CloudTaskDispatcher().enqueue_publish(
            job.id,
            attempt=next_attempt,
            delay_seconds=30,
        )
    except Exception as exc:
        job.error = f"Publishing is pending but next Cloud Task could not be enqueued: {str(exc)[:500]}"
        db.commit()
        raise HTTPException(status_code=503, detail=job.error) from exc
    receipt = dict(job.publish_receipts or {}).get("publishing", {})
    receipt["next_attempt"] = next_attempt
    receipt["next_task"] = task
    receipt["last_scheduled_at"] = datetime.now(timezone.utc).isoformat()
    _persist(job, receipt, db)
    return task


async def _process_publish(job_id: str, attempt: int, db: Session) -> dict[str, Any]:
    if not settings.publish_enabled or settings.dry_run:
        return {
            "job_id": job_id,
            "status": "publishing_disabled",
            "message": "PUBLISH_ENABLED=false or DRY_RUN=true; no platform action was attempted.",
        }

    job = db.get(ContentJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Content job not found.")
    if job.status == JobStatus.PUBLISHED:
        return {
            "job_id": job.id,
            "status": job.status.value,
            "publishing": (job.publish_receipts or {}).get("publishing", {}),
            "duplicate": True,
        }
    if job.status != JobStatus.QC_PASSED and job.status != JobStatus.PUBLISHING and job.status != JobStatus.RECONCILIATION_REQUIRED:
        raise HTTPException(
            status_code=409,
            detail=f"Publishing requires QC_PASSED; current status is {job.status.value}.",
        )

    render_receipt = (job.publish_receipts or {}).get("render") or {}
    final_uri = render_receipt.get("final_video_uri") or job.final_video_uri
    if render_receipt.get("status") != "qc_passed" or not final_uri:
        raise HTTPException(status_code=409, detail="A final QC-passed video in private storage is required.")

    if not all((
        settings.meta_ig_user_id,
        settings.meta_access_token,
        settings.youtube_client_id,
        settings.youtube_client_secret,
        settings.youtube_refresh_token,
    )):
        raise HTTPException(status_code=503, detail="Instagram and YouTube publishing credentials are not configured.")

    try:
        storage = ObjectStorage()
    except ObjectStorageNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    package = _script_package(job.script)
    instagram_caption = str(
        package.get("instagram_caption")
        or package.get("caption")
        or "A little moment from Aanya's lifestyle diary. ☕✨"
    )[:2200]
    title, description, tags = _youtube_metadata(package, job.idea)

    receipts = dict(job.publish_receipts or {})
    publishing = dict(receipts.get("publishing") or {})
    publishing.setdefault("instagram", {"status": "not_started"})
    publishing.setdefault("youtube", {"status": "not_started"})
    publishing.setdefault("started_at", datetime.now(timezone.utc).isoformat())
    publishing.setdefault("attempts", 0)
    publishing["attempts"] = max(int(publishing.get("attempts", 0)), attempt)
    publishing["ai_disclosure"] = {
        "instagram_is_ai_generated": True,
        "youtube_contains_synthetic_media": True,
    }
    receipts["publishing"] = publishing
    job.publish_receipts = receipts
    job.status = JobStatus.PUBLISHING
    job.error = None
    db.commit()

    pending = False
    reconciliation_required = False

    # ---------------- Instagram Reels ----------------
    ig_state = dict(publishing.get("instagram") or {"status": "not_started"})
    ig_status = ig_state.get("status")
    ig_publisher = _instagram_publisher()

    if ig_status == "not_started":
        # Persist intent before container creation. If the call outcome becomes
        # uncertain, do not create another media container automatically.
        ig_state = {
            "status": "container_creation_intent",
            "requested_at": datetime.now(timezone.utc).isoformat(),
        }
        publishing["instagram"] = ig_state
        _persist(job, publishing, db)
        try:
            video_url = await asyncio.to_thread(storage.create_download_url, final_uri, 3600)
            created = await ig_publisher.create_reel_container(
                video_url,
                instagram_caption,
                is_ai_generated=True,
                share_to_feed=True,
            )
        except Exception as exc:
            ig_state.update({
                "status": "reconciliation_required",
                "error": str(exc)[:1000],
                "reconciled_at": datetime.now(timezone.utc).isoformat(),
            })
            publishing["instagram"] = ig_state
            publishing["reconciliation_required"] = True
            _persist(job, publishing, db)
            reconciliation_required = True
        else:
            ig_state = {
                **created,
                "status": "container_created",
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            publishing["instagram"] = ig_state
            _persist(job, publishing, db)
            ig_status = "container_created"

    elif ig_status == "container_creation_intent":
        # A previous execution died around the external call; safe automatic
        # recovery is impossible without risking duplicate containers.
        ig_state["status"] = "reconciliation_required"
        ig_state["error"] = "Container creation outcome is unknown; do not submit a second container."
        publishing["instagram"] = ig_state
        publishing["reconciliation_required"] = True
        _persist(job, publishing, db)
        reconciliation_required = True

    if ig_state.get("status") in {"container_created", "container_processing"}:
        try:
            container_status = await ig_publisher.get_container_status(ig_state["container_id"])
        except Exception as exc:
            ig_state["status"] = "reconciliation_required"
            ig_state["error"] = str(exc)[:1000]
            publishing["instagram"] = ig_state
            publishing["reconciliation_required"] = True
            _persist(job, publishing, db)
            reconciliation_required = True
        else:
            ig_state["container_status"] = container_status["status"]
            if container_status["status"] == "IN_PROGRESS":
                ig_state["status"] = "container_processing"
                ig_state["last_checked_at"] = datetime.now(timezone.utc).isoformat()
                pending = True
            elif container_status["status"] == "FINISHED":
                # Persist publish intent before the irreversible media_publish call.
                ig_state["status"] = "publish_intent"
                ig_state["publish_intent_at"] = datetime.now(timezone.utc).isoformat()
                publishing["instagram"] = ig_state
                _persist(job, publishing, db)
                try:
                    published = await ig_publisher.publish_reel(ig_state["container_id"])
                except Exception as exc:
                    ig_state["status"] = "reconciliation_required"
                    ig_state["error"] = str(exc)[:1000]
                    publishing["instagram"] = ig_state
                    publishing["reconciliation_required"] = True
                    _persist(job, publishing, db)
                    reconciliation_required = True
                else:
                    ig_state.update({
                        "status": "published_pending_permalink",
                        "media_id": published["media_id"],
                        "published_at": datetime.now(timezone.utc).isoformat(),
                    })
                    publishing["instagram"] = ig_state
                    _persist(job, publishing, db)
            elif container_status["status"] in {"ERROR", "EXPIRED"}:
                ig_state["status"] = "failed"
                ig_state["error"] = container_status.get("status_message") or container_status["status"]
                publishing["instagram"] = ig_state
                _persist(job, publishing, db)
            else:
                ig_state["status"] = "reconciliation_required"
                ig_state["error"] = f"Unexpected container state: {container_status['status']}"
                publishing["instagram"] = ig_state
                publishing["reconciliation_required"] = True
                _persist(job, publishing, db)
                reconciliation_required = True

    elif ig_status == "publish_intent":
        # The publish request may have succeeded despite a lost response.
        ig_state["status"] = "reconciliation_required"
        ig_state["error"] = "Instagram publish outcome is unknown; do not repeat media_publish."
        publishing["instagram"] = ig_state
        publishing["reconciliation_required"] = True
        _persist(job, publishing, db)
        reconciliation_required = True

    if ig_state.get("status") == "published_pending_permalink":
        try:
            link = await ig_publisher.get_permalink(ig_state["media_id"])
        except Exception as exc:
            # This is a read-only call and can safely be retried.
            ig_state["last_permalink_error"] = str(exc)[:800]
            pending = True
        else:
            ig_state.update({
                "status": "completed",
                "permalink": link["permalink"],
                "media_type": link.get("media_type"),
                "completed_at": datetime.now(timezone.utc).isoformat(),
            })
        publishing["instagram"] = ig_state
        _persist(job, publishing, db)

    # ---------------- YouTube Shorts ----------------
    yt_state = dict(publishing.get("youtube") or {"status": "not_started"})
    yt_status = yt_state.get("status")
    yt_publisher = _youtube_publisher()

    if yt_status == "not_started":
        yt_state = {
            "status": "upload_intent",
            "upload_intent_at": datetime.now(timezone.utc).isoformat(),
            "title": title,
        }
        publishing["youtube"] = yt_state
        _persist(job, publishing, db)
        try:
            video_bytes = await asyncio.to_thread(
                storage.get_bytes,
                final_uri,
                300 * 1024 * 1024,
            )
            uploaded = await asyncio.to_thread(
                yt_publisher.upload_short,
                video_bytes,
                title=title,
                description=description,
                tags=tags,
                privacy_status="public",
                category_id="22",
                made_for_kids=False,
                contains_synthetic_media=True,
            )
        except Exception as exc:
            yt_state.update({
                "status": "reconciliation_required",
                "error": str(exc)[:1200],
                "reconciled_at": datetime.now(timezone.utc).isoformat(),
            })
            publishing["youtube"] = yt_state
            publishing["reconciliation_required"] = True
            _persist(job, publishing, db)
            reconciliation_required = True
        else:
            yt_state.update({
                "status": "uploaded_processing",
                "video_id": uploaded["video_id"],
                "url": uploaded["url"],
                "contains_synthetic_media": True,
                "uploaded_at": datetime.now(timezone.utc).isoformat(),
            })
            publishing["youtube"] = yt_state
            _persist(job, publishing, db)

    elif yt_status == "upload_intent":
        yt_state["status"] = "reconciliation_required"
        yt_state["error"] = "YouTube upload outcome is unknown; do not upload the file again."
        publishing["youtube"] = yt_state
        publishing["reconciliation_required"] = True
        _persist(job, publishing, db)
        reconciliation_required = True

    if yt_state.get("status") == "uploaded_processing":
        try:
            yt_processing = await asyncio.to_thread(
                yt_publisher.get_processing_status,
                yt_state["video_id"],
            )
        except Exception as exc:
            # This is read-only; safe to poll again.
            yt_state["last_processing_error"] = str(exc)[:800]
            pending = True
        else:
            processing = yt_processing["processing_status"]
            upload_status = yt_processing["upload_status"]
            yt_state["processing_status"] = processing
            yt_state["upload_status"] = upload_status
            yt_state["last_checked_at"] = datetime.now(timezone.utc).isoformat()
            if processing in {"succeeded", "processed"} or upload_status == "processed":
                yt_state["status"] = "completed"
                yt_state["completed_at"] = datetime.now(timezone.utc).isoformat()
            elif processing == "failed" or upload_status == "failed":
                yt_state["status"] = "failed"
                yt_state["error"] = "YouTube reported that video processing failed."
            else:
                pending = True
        publishing["youtube"] = yt_state
        _persist(job, publishing, db)

    platforms = [publishing.get("instagram", {}), publishing.get("youtube", {})]
    statuses = [platform.get("status") for platform in platforms]
    if all(status == "completed" for status in statuses):
        publishing["status"] = "completed"
        publishing["completed_at"] = datetime.now(timezone.utc).isoformat()
        job.status = JobStatus.PUBLISHED
        job.error = None
    elif reconciliation_required or "reconciliation_required" in statuses:
        publishing["status"] = "reconciliation_required"
        job.status = JobStatus.RECONCILIATION_REQUIRED
        job.error = "One or more platform actions have uncertain outcomes; reconcile before any new publish attempt."
    elif all(status in {"completed", "failed"} for status in statuses):
        # A partial failure is terminal only after the other destination has
        # also completed or failed; keep polling a still-processing platform.
        publishing["status"] = "partial_failure"
        job.status = JobStatus.FAILED
        job.error = "At least one platform rejected the content; successful platform receipts have been retained."
    else:
        publishing["status"] = "in_progress"
        job.status = JobStatus.PUBLISHING
        pending = True

    task = None
    if pending and not reconciliation_required and job.status == JobStatus.PUBLISHING:
        task = _schedule_next_publish(job, attempt, db)

    receipts = dict(job.publish_receipts or {})
    receipts["publishing"] = publishing
    job.publish_receipts = receipts
    db.commit()
    return {
        "job_id": job.id,
        "status": job.status.value,
        "publishing": publishing,
        "next_task": task,
        "next": "completed" if job.status == JobStatus.PUBLISHED else "reconcile" if job.status == JobStatus.RECONCILIATION_REQUIRED else "poll",
    }


@router.post(
    "/internal/tasks/publish",
    dependencies=[Depends(require_cloud_task_identity)],
)
async def run_cloud_publish(payload: PublishTask, db: Session = Depends(get_db)):
    return await _process_publish(payload.job_id, payload.attempt, db)


@router.post("/v1/jobs/{job_id}/publish", dependencies=[Depends(require_token)])
async def publish_job_now(job_id: str, db: Session = Depends(get_db)):
    """Manual endpoint for an explicitly enabled production publishing test."""
    return await _process_publish(job_id, 1, db)


def _youtube_publisher() -> YouTubeShortsPublisher:
    return YouTubeShortsPublisher(
        client_id=settings.youtube_client_id,
        client_secret=settings.youtube_client_secret,
        refresh_token=settings.youtube_refresh_token,
    )
