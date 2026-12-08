"""End-to-end cloud media assembly for one content job.

Requires:
- private Replicate scene MP4 in R2;
- private voiceover WAV and phrase-aligned SRT in R2;
- a music catalogue track whose saved licence explicitly covers Instagram + YouTube.

This function is designed to run in a short-lived Cloud Run worker/container.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from app.licensing import MusicLicenseRecord
from app.music_catalog import select_licensed_track
from app.qc import quality_check
from app.render import render_vertical_with_burned_captions
from app.render_pipeline import build_three_scene_vertical_base
from app.storage import ObjectStorage


def _write_bytes(path: Path, data: bytes) -> None:
    if not data:
        raise ValueError(f"Refusing to write an empty media input: {path.name}")
    path.write_bytes(data)


def render_content_job(
    storage: ObjectStorage,
    job_id: str,
    scene_video_uri: str,
    voiceover_uri: str,
    captions_uri: str,
    music_catalogue_uri: str,
) -> dict[str, Any]:
    """Create final MP4, validate it and upload final MP4/manifest to private R2."""
    if not all((job_id, scene_video_uri, voiceover_uri, captions_uri, music_catalogue_uri)):
        raise ValueError("Job ID, source video, voiceover, captions and music catalogue are required.")

    scene_bytes = storage.get_bytes(scene_video_uri, max_bytes=300 * 1024 * 1024)
    voiceover_bytes = storage.get_bytes(voiceover_uri, max_bytes=20 * 1024 * 1024)
    captions_bytes = storage.get_bytes(captions_uri, max_bytes=2 * 1024 * 1024)
    music_bytes, licence_record = select_licensed_track(
        storage, music_catalogue_uri, deterministic_key=job_id
    )

    with tempfile.TemporaryDirectory(prefix=f"influenceros-{job_id[:8]}-") as temp:
        work = Path(temp)
        scene_path = work / "generated-scene.mp4"
        voice_path = work / "voiceover.wav"
        captions_path = work / "captions.srt"
        music_path = work / "licensed-music.mp3"
        base_path = work / "base-sequence.mp4"
        final_path = work / "final.mp4"

        _write_bytes(scene_path, scene_bytes)
        _write_bytes(voice_path, voiceover_bytes)
        _write_bytes(captions_path, captions_bytes)
        _write_bytes(music_path, music_bytes)

        build_three_scene_vertical_base(
            str(scene_path), str(base_path),
            clip_duration_seconds=5, width=1080, height=1920, fps=24,
        )
        local_manifest = render_vertical_with_burned_captions(
            str(base_path),
            str(voice_path),
            str(music_path),
            str(captions_path),
            str(final_path),
            music_volume=0.10,
        )

        qc = quality_check(str(final_path), min_seconds=5, max_seconds=35, render_manifest_path=local_manifest)
        if qc.get("passed") is not True:
            raise RuntimeError(f"Final render failed quality checks: {qc.get('reason', 'unknown QC failure')}")

        manifest_path = Path(local_manifest)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["music_licence"] = {
            "track_id": licence_record.track_id,
            "title": licence_record.title,
            "source_url": licence_record.source_url,
            "licence_url": licence_record.licence_url,
            "permitted_platforms": sorted(licence_record.permitted_platforms),
            "commercial_use_allowed": licence_record.commercial_use_allowed,
            "attribution_required": licence_record.attribution_required,
            "attribution_text": licence_record.attribution_text,
            "evidence_uri": licence_record.evidence_uri,
            "valid_until": licence_record.valid_until.isoformat() if licence_record.valid_until else None,
        }
        manifest["music_licence_validated_for"] = ["instagram", "youtube"]
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        # Hash changes only to the manifest, not the video. The original renderer's
        # output hash remains linked to the final MP4 and is checked by QC above.
        output_uri = storage.put_bytes(
            f"jobs/{job_id}/final.mp4", final_path.read_bytes(), "video/mp4"
        )
        manifest_uri = storage.put_bytes(
            f"jobs/{job_id}/final.render.json",
            manifest_path.read_bytes(),
            "application/json",
        )

        return {
            "status": "QC_PASSED",
            "final_video_uri": output_uri,
            "render_manifest_uri": manifest_uri,
            "quality_check": qc,
            "music_licence": manifest["music_licence"],
            "video_sha256": manifest["output_sha256"],
            "captions_burned_in": True,
        }
