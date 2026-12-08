"""Idempotent, disclosure-aware publishing workflow for QC-approved masters.

This module never retries an ambiguous irreversible upload. The caller must run
it only from a Cloud Task with PUBLISH_ENABLED=true and DRY_RUN=false.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.cloud_tasks import CloudTaskDispatcher
from app.config import settings
from app.models import ContentJob, JobStatus
from app.storage import ObjectStorage
from app.instagram_publisher import InstagramReelsPublisher, InstagramPublishError
from app.youtube_publisher import YouTubeShortsPublisher, YouTubePublishError


class PublishingConfigurationError(RuntimeError):
    pass


def _package(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else {}
    except (TypeError, json.JSONDecodeError):
        return {}


def _instagram_caption(package: dict[str, Any]) -> str:
    caption = str(package.get("instagram_caption") or "").strip()
    hashtags = package.get("hashtags") or []
    if hashtags:
        suffix = " ".join(
            "#" + str(tag).strip().lstrip("#")
            for tag in hashtags
            if str(tag).strip()
        )
        caption = f"{caption}\n\n{suffix}" if caption else suffix
    return caption[:2200]


def _youtube_tags(package: dict[str, Any]) -> list[str]:
    values = package.get("hashtags") or []
    return [str(item).strip().lstrip("#") for item in values if str(item).strip()][:20]


def _configuration_ready() -> None:
    if not settings.publish_enabled or settings.dry_run:
        raise PublishingConfigurationError("Publishing is disabled (PUBLISH_ENABLED=false or DRY_RUN=true).")
    if not all((settings.meta_ig_user_id, settings.meta_access_token)):
        raise PublishingConfigurationError("Instagram publisher credentials are missing.")
    if not all((settings.youtube_client_id, settings.youtube_client_secret, settings.youtube_refresh_token)):
        raise PublishingConfigurationError("YouTube publisher OAuth credentials are missing.")


def _schedule_retry(job_id: str, attempt: int, delay_seconds: int = 30) -> dict[str, Any] | None:
    if attempt >= 20:
        return None
    dispatcher = CloudTaskDispatcher()
    return dispatcher.enqueue_publish(job_id, attempt + 1, delay_seconds)


async def publish_qc_approved_job(
    job_id: str,
    attempt: int,
    db: Session,
) -> dict[str, Any]:
    """Upload an immutable QC-passed MP4 to Instagram and YouTube exactly once."""
    _configuration_ready()
    job = db.get(ContentJob, job_id)
    if job is None:
        raise LookupError("Content job not found.")
    if job.status == JobStatus.PUBLISHED:
        return {"id": job.id, "status": job.status.value, "duplicate": True}
    if job.status not in {JobStatus.QC_PASSED, JobStatus.PUBLISHING, JobStatus.RECONCILIATION_REQUIRED}:
        raise ValueError(f"Job cannot publish from state {job.status.value}.")
    receipts = dict(job.publish_receipts or {})
    if job.status == JobStatus.RECONCILIATION_REQUIRED:
        prior = receipts.get("publishing") or {}
        prior_ig = receipts.get("instagram") or {}
        prior_yt = receipts.get("youtube") or {}
        safe_ig_poll = prior_ig.get("status") in {"container_created", "awaiting_processing", "permalink_pending"}
        safe_yt_poll = prior_yt.get("status") in {"uploaded", "processing"}
        if not (safe_ig_poll or safe_yt_poll):
            return {
                "id": job.id,
                "status": job.status.value,
                "next": "manual_reconciliation_required",
                "duplicate": True,
            }
    render = receipts.get("render") or {}
    if render.get("status") != "qc_passed" or not render.get("final_video_uri"):
        raise ValueError("Publishing requires a QC-passed final master stored in private R2.")
    if render.get("captions_burned_in") is not True:
        raise ValueError("Publishing blocked: the QC receipt does not prove captions are burned into the final video.")
    if int(render.get("caption_cue_count") or 0) < 1:
        raise ValueError("Publishing blocked: the final video has no verified caption cues.")
    if render.get("music_licence_validated") is not True:
        raise ValueError("Publishing blocked: the render receipt does not confirm music licence validation.")

    music = receipts.get("music_license") or {}
    permitted = {str(value).lower() for value in (music.get("permitted_platforms") or [])}
    required_platforms = {"instagram", "youtube"}
    if not required_platforms.issubset(permitted):
        raise ValueError("Publishing blocked: the music licence does not explicitly cover Instagram and YouTube.")
    if music.get("commercial_use_allowed") is not True:
        raise ValueError("Publishing blocked: the music licence does not explicitly permit commercial use.")
    if not str(music.get("evidence_uri") or "").startswith("s3://"):
        raise ValueError("Publishing blocked: private music licence evidence is missing.")
    package = _package(job.script)
    if not package:
        raise ValueError("The job has no structured script package.")

    storage = ObjectStorage()
    ig = receipts.get("instagram") or {}
    yt = receipts.get("youtube") or {}
    waiting_for_instagram = False
    waiting_for_youtube = False
    reconciliation_error: str | None = None

    # YouTube: persist upload intent before the irreversible resumable upload.
    if yt.get("status") not in {"uploaded", "processing", "published", "failed", "reconciliation_required"}:
        if yt.get("status") in {"upload_intent", "reconciliation_required"}:
            reconciliation_error = "YouTube upload outcome is ambiguous; reconcile in YouTube Studio before retry."
            yt["status"] = "reconciliation_required"
        else:
            yt = {
                "status": "upload_intent",
                "intent_at": datetime.now(timezone.utc).isoformat(),
                "contains_synthetic_media": True,
                "privacy_status": settings.youtube_privacy_status,
            }
            receipts["youtube"] = yt
            receipts["publishing_attempt"] = attempt
            job.publish_receipts = receipts
            job.status = JobStatus.PUBLISHING
            db.commit()

            try:
                video_bytes = await asyncio.to_thread(
                    storage.get_bytes,
                    render["final_video_uri"],
                    300 * 1024 * 1024,
                )
                publisher = YouTubeShortsPublisher(
                    client_id=settings.youtube_client_id,
                    client_secret=settings.youtube_client_secret,
                    refresh_token=settings.youtube_refresh_token,
                )
                result = await asyncio.to_thread(
                    publisher.upload_short,
                    video_bytes,
                    title=str(package.get("youtube_title") or "Aanya's Lifestyle Diary")[:100],
                    description=str(package.get("youtube_description") or "")[:5000],
                    tags=_youtube_tags(package),
                    privacy_status=settings.youtube_privacy_status,
                    category_id="22",
                    made_for_kids=False,
                    contains_synthetic_media=True,
                )
                yt.update({
                    "status": "uploaded",
                    "video_id": result["video_id"],
                    "url": result["url"],
                    "contains_synthetic_media": True,
                    "uploaded_at": datetime.now(timezone.utc).isoformat(),
                })
            except Exception as exc:
                yt.update({
                    "status": "reconciliation_required",
                    "error": f"Upload may have reached YouTube; do not retry automatically: {str(exc)[:800]}",
                })
                reconciliation_error = yt["error"]
            receipts["youtube"] = yt
            job.publish_receipts = receipts
            db.commit()

    # YouTube processing: videos.insert can return before the platform has
    # finished processing the file. Poll the read-only state on every retry;
    # never upload again once a video ID has been persisted.
    if yt.get("status") in {"uploaded", "processing"}:
        publisher = YouTubeShortsPublisher(
            client_id=settings.youtube_client_id,
            client_secret=settings.youtube_client_secret,
            refresh_token=settings.youtube_refresh_token,
        )
        try:
            state = await asyncio.to_thread(
                publisher.get_processing_status,
                yt["video_id"],
            )
        except Exception as exc:
            yt["status"] = "processing"
            yt["processing_error"] = str(exc)[:800]
            waiting_for_youtube = True
        else:
            yt["processing_status"] = state["processing_status"]
            yt["upload_status"] = state["upload_status"]
            yt["last_processing_check"] = datetime.now(timezone.utc).isoformat()
            if state["processing_status"] in {"succeeded", "processed"} or state["upload_status"] == "processed":
                yt["status"] = "published"
                yt["processed_at"] = datetime.now(timezone.utc).isoformat()
            elif state["processing_status"] == "failed" or state["upload_status"] == "failed":
                yt["status"] = "failed"
                yt["error"] = "YouTube reported a failed processing state."
            else:
                yt["status"] = "processing"
                waiting_for_youtube = True
        receipts["youtube"] = yt
        job.publish_receipts = receipts
        db.commit()

    # Instagram: creating a container is safe to query but may be ambiguous on
    # timeout. Once media_publish has been attempted, never call it again blindly.
    ig_publisher = InstagramReelsPublisher(
        settings.meta_ig_user_id,
        settings.meta_access_token,
        graph_version=settings.meta_graph_api_version,
    )

    if ig.get("status") not in {"published", "permalink_pending", "awaiting_processing", "failed", "reconciliation_required"}:
        if ig.get("status") in {"container_creation_pending", "publish_intent", "reconciliation_required"}:
            ig["status"] = "reconciliation_required"
            ig["error"] = "Instagram operation outcome is ambiguous; reconcile the container/media in Meta before retry."
            reconciliation_error = ig["error"]
        else:
            ig = {
                "status": "container_creation_pending",
                "intent_at": datetime.now(timezone.utc).isoformat(),
                "is_ai_generated": True,
            }
            receipts["instagram"] = ig
            receipts["publishing_attempt"] = attempt
            job.publish_receipts = receipts
            job.status = JobStatus.PUBLISHING
            db.commit()
            try:
                video_url = await asyncio.to_thread(
                    storage.create_download_url,
                    render["final_video_uri"],
                    86400,
                )
                created = await ig_publisher.create_reel_container(
                    video_url,
                    _instagram_caption(package),
                    is_ai_generated=True,
                )
                ig.update({
                    "status": "container_created",
                    "container_id": created["container_id"],
                    "container_created_at": datetime.now(timezone.utc).isoformat(),
                })
            except Exception as exc:
                ig.update({
                    "status": "reconciliation_required",
                    "error": f"Instagram container creation outcome is ambiguous: {str(exc)[:800]}",
                })
                reconciliation_error = ig["error"]
            receipts["instagram"] = ig
            job.publish_receipts = receipts
            db.commit()

    if ig.get("status") in {"container_created", "awaiting_processing"}:
        try:
            state = await ig_publisher.get_container_status(ig["container_id"])
        except Exception as exc:
            ig.update({
                "status": "reconciliation_required",
                "error": f"Could not safely confirm Instagram container state: {str(exc)[:800]}",
            })
            reconciliation_error = ig["error"]
        else:
            ig["container_status"] = state["status"]
            if state["status"] == "IN_PROGRESS":
                ig["status"] = "awaiting_processing"
                waiting_for_instagram = True
            elif state["status"] == "FINISHED":
                # Store an irreversible publish intent before issuing the
                # media_publish call; ambiguous responses are never retried.
                ig["status"] = "publish_intent"
                ig["publish_intent_at"] = datetime.now(timezone.utc).isoformat()
                receipts["instagram"] = ig
                job.publish_receipts = receipts
                db.commit()
                try:
                    result = await ig_publisher.publish_reel(ig["container_id"])
                    ig.update({
                        "status": "permalink_pending",
                        "media_id": result["media_id"],
                        "published_at": datetime.now(timezone.utc).isoformat(),
                    })
                except Exception as exc:
                    ig.update({
                        "status": "reconciliation_required",
                        "error": f"Instagram publish may have completed; do not retry: {str(exc)[:800]}",
                    })
                    reconciliation_error = ig["error"]
            else:
                ig.update({
                    "status": "reconciliation_required",
                    "error": f"Unexpected terminal Instagram container state: {state['status']}",
                })
                reconciliation_error = ig["error"]

    if ig.get("status") == "permalink_pending":
        try:
            permalink = await ig_publisher.get_permalink(ig["media_id"])
            ig.update({
                "status": "published",
                "permalink": permalink["permalink"],
                "media_type": permalink["media_type"],
                "published_at": permalink["timestamp"] or ig.get("published_at"),
                "is_ai_generated": True,
            })
        except Exception as exc:
            # Reading the permalink is safe to retry; do not repeat media_publish.
            ig["error"] = f"Reel published; permalink lookup pending: {str(exc)[:500]}"
            waiting_for_instagram = True

    receipts["instagram"] = ig
    receipts["youtube"] = yt
    receipts["publishing_attempt"] = attempt
    job.publish_receipts = receipts

    unresolved = reconciliation_error or any(
        value.get("status") == "reconciliation_required"
        for value in (ig, yt)
    )
    pending_safe_poll = waiting_for_instagram or waiting_for_youtube

    if ig.get("status") == "published" and yt.get("status") == "published":
        job.status = JobStatus.PUBLISHED
        job.error = None
        db.commit()
        return {
            "id": job.id,
            "status": job.status.value,
            "instagram": ig,
            "youtube": yt,
            "next": "complete",
        }

    task = None
    if pending_safe_poll and attempt < 20:
        task = await asyncio.to_thread(_schedule_retry, job.id, attempt, 30)

    if unresolved:
        job.status = JobStatus.RECONCILIATION_REQUIRED
        job.error = reconciliation_error or "A platform upload requires manual reconciliation."
        if pending_safe_poll and task:
            job.error += " Safe polling of the other destination will continue."
        db.commit()
        return {
            "id": job.id,
            "status": job.status.value,
            "instagram": ig,
            "youtube": yt,
            "next_task": task,
            "next": "manual_reconciliation_required" if not pending_safe_poll else "reconcile_and_continue_polling",
        }

    if "failed" in {ig.get("status"), yt.get("status")}:
        if pending_safe_poll and task:
            job.status = JobStatus.PUBLISHING
            job.error = "One destination failed; the other destination remains in safe processing."
        else:
            job.status = JobStatus.FAILED
            job.error = "At least one platform failed; successful platform receipts have been retained."
    else:
        job.status = JobStatus.PUBLISHING
        job.error = None
        if pending_safe_poll and attempt >= 20:
            job.status = JobStatus.RECONCILIATION_REQUIRED
            job.error = "Platform processing did not reach a final state within 20 attempts."

    db.commit()
    return {
        "id": job.id,
        "status": job.status.value,
        "instagram": ig,
        "youtube": yt,
        "next_task": task,
        "next": "poll_or_reconcile",
    }
