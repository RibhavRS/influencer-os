"""Private, idempotent voiceover endpoint for a content job.

The Vertex Gemini TTS call is synchronous. Its intent is persisted before the
provider call. An ambiguous result is never resubmitted automatically. If R2
temporarily fails after synthesis, the bounded WAV buffer is stored with the
job receipt so a retry uploads the same audio rather than synthesizing again.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import ContentJob
from app.security import require_token
from app.storage import ObjectStorage, ObjectStorageNotConfigured
from app.vertex_provider import VertexGeminiProvider, VertexProviderError

router = APIRouter()
MAX_RECOVERY_AUDIO_BYTES = 5 * 1024 * 1024


def get_tts_provider():
    if settings.tts_provider != "vertex" or not settings.vertex_project:
        return None
    return VertexGeminiProvider(
        project_id=settings.vertex_project,
        location=settings.vertex_location,
        tts_model=settings.tts_model,
        voice=settings.tts_voice,
        style=settings.tts_style,
    )


def _voiceover_text(script: str | None) -> str:
    import json

    if not script:
        return ""
    try:
        package = json.loads(script)
    except (TypeError, json.JSONDecodeError):
        return ""
    if not isinstance(package, dict):
        return ""
    direct = package.get("voiceover")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    segments = package.get("voiceover_segments")
    if isinstance(segments, list) and all(isinstance(x, str) for x in segments):
        return " ".join(x.strip() for x in segments if x.strip())
    return ""


async def _store_voiceover(storage: ObjectStorage, job: ContentJob, audio: bytes) -> str:
    return await asyncio.to_thread(
        storage.put_bytes,
        f"jobs/{job.id}/voiceover.wav",
        audio,
        "audio/wav",
    )


@router.post("/v1/jobs/{job_id}/voiceover", dependencies=[Depends(require_token)])
async def generate_voiceover(job_id: str, db: Session = Depends(get_db)):
    try:
        UUID(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid job ID.") from exc

    job = db.get(ContentJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")

    receipts = dict(job.publish_receipts or {})
    previous = receipts.get("voiceover")

    if previous and previous.get("status") == "succeeded" and previous.get("object_uri"):
        return {
            "job_id": job.id,
            "status": "succeeded",
            "voiceover_uri": previous["object_uri"],
            "duplicate": True,
        }

    provider = get_tts_provider()
    if provider is None:
        raise HTTPException(
            status_code=503,
            detail="Vertex Gemini TTS is not configured; no synthesis request was sent.",
        )

    try:
        storage = ObjectStorage()
    except ObjectStorageNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    # Recover the exact audio bytes after an R2 outage; do not call the paid
    # provider a second time.
    if previous and previous.get("status") == "storage_pending":
        encoded = previous.get("recovery_audio_base64")
        if not encoded:
            raise HTTPException(
                status_code=409,
                detail="Voiceover storage is pending but no recovery buffer exists; reconcile manually.",
            )
        try:
            audio = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=409, detail="Voiceover recovery buffer is invalid.") from exc
        try:
            object_uri = await _store_voiceover(storage, job, audio)
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail=f"Private voiceover storage is still unavailable: {str(exc)[:400]}",
            ) from exc

        previous.update({
            "status": "succeeded",
            "object_uri": object_uri,
            "sha256": hashlib.sha256(audio).hexdigest(),
            "bytes": len(audio),
            "mime_type": "audio/wav",
            "stored_at": datetime.now(timezone.utc).isoformat(),
        })
        previous.pop("recovery_audio_base64", None)
        receipts["voiceover"] = previous
        job.publish_receipts = receipts
        db.commit()
        return {
            "job_id": job.id,
            "status": "succeeded",
            "voiceover_uri": object_uri,
            "recovered_without_resynthesis": True,
        }

    if previous:
        # Includes submission_pending and submission_uncertain. A retry here
        # could duplicate paid TTS usage, so require state reconciliation.
        raise HTTPException(
            status_code=409,
            detail="A voiceover request was already submitted or has an uncertain result; do not synthesize again.",
        )

    text = _voiceover_text(job.script)
    if not text:
        raise HTTPException(
            status_code=409,
            detail="Generate a structured script with voiceover text before requesting TTS.",
        )

    receipts["voiceover"] = {
        "status": "submission_pending",
        "provider": "vertex-ai",
        "model": settings.tts_model,
        "voice": settings.tts_voice,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    job.publish_receipts = receipts
    db.commit()

    try:
        audio, mime_type = await provider.generate_voiceover(text)
    except Exception as exc:
        receipts["voiceover"] = {
            **receipts["voiceover"],
            "status": "submission_uncertain",
            "error": str(exc)[:800],
        }
        job.publish_receipts = receipts
        job.error = "Voiceover synthesis outcome is uncertain; reconcile before retry."
        db.commit()
        raise HTTPException(status_code=502, detail=job.error) from exc

    if mime_type not in {"audio/wav", "audio/x-wav"} or not audio:
        receipts["voiceover"] = {
            **receipts["voiceover"],
            "status": "submission_uncertain",
            "error": "Vertex TTS returned an unexpected audio format.",
        }
        job.publish_receipts = receipts
        db.commit()
        raise HTTPException(status_code=502, detail="TTS returned an unexpected audio format.")

    if len(audio) > MAX_RECOVERY_AUDIO_BYTES:
        receipts["voiceover"] = {
            **receipts["voiceover"],
            "status": "storage_pending",
            "error": "Voiceover is too large for the bounded recovery buffer.",
        }
        job.publish_receipts = receipts
        db.commit()
        raise HTTPException(
            status_code=413,
            detail="Voiceover exceeded the storage-recovery limit; manual reconciliation is required.",
        )

    try:
        object_uri = await _store_voiceover(storage, job, audio)
    except Exception as exc:
        receipts["voiceover"] = {
            **receipts["voiceover"],
            "status": "storage_pending",
            "error": str(exc)[:800],
            "recovery_audio_base64": base64.b64encode(audio).decode("ascii"),
        }
        job.publish_receipts = receipts
        db.commit()
        raise HTTPException(
            status_code=503,
            detail="Voiceover was synthesized but private storage failed; retry will upload the saved audio without resynthesizing.",
        ) from exc

    receipts["voiceover"] = {
        **receipts["voiceover"],
        "status": "succeeded",
        "object_uri": object_uri,
        "sha256": hashlib.sha256(audio).hexdigest(),
        "bytes": len(audio),
        "mime_type": "audio/wav",
        "stored_at": datetime.now(timezone.utc).isoformat(),
    }
    job.publish_receipts = receipts
    job.error = None
    db.commit()

    return {
        "job_id": job.id,
        "status": "succeeded",
        "voiceover_uri": object_uri,
        "bytes": len(audio),
        "sha256": receipts["voiceover"]["sha256"],
        "next": "render_captions_and_video",
    }
