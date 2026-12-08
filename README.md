# InfluencerOS — Cloud-first creator automation

InfluencerOS is the content production system for Aanya Sharma, a fictional AI-generated lifestyle creator. The intended daily path is:

**Ideas → script → reference-image video scene → Zephyr voiceover → captions + original/licensed music → FFmpeg render → QC → Instagram + YouTube → analytics.**

All production services are designed to run in the cloud. No personal computer is required.

## Current status

The private repository contains the Phase 1 backend, provider adapters, cloud-task stages, publishing orchestration, and mocked CI. **The application is not deployed to a cloud project yet, and public auto-publishing remains disabled.**

### Implemented in code

- FastAPI service, bearer authentication, SQLAlchemy job persistence and lifecycle states.
- Daily content-planning endpoint with Asia/Kolkata date keys and monthly generation budget reservation.
- Cloud Scheduler OIDC entrypoint for daily plan/script/video creation.
- Structured Gemini/Vertex content provider and deterministic stub for CI.
- Validated script package with hook, voiceover segments, Instagram caption, YouTube title/description and hashtags.
- Replicate Wan 2.2 I2V Fast adapter pinned to 480p and one five-second generation per Short.
- Asynchronous video submission/status polling through Cloud Tasks, durable private R2 copy, bounded retries and reconciliation states.
- Vertex Gemini TTS using the Zephyr voice preference, phrase-level narration and timed SRT captions, stored privately.
- Procedural original instrumental music generator with a provenance receipt, plus an optional licensed music catalogue path.
- FFmpeg rendering of a 15-second vertical master: one generated video scene plus two motion treatments from extracted frames. Captions are burned into the video pixels, not merely attached as a sidecar.
- FFprobe QC checks output dimensions, duration, audio stream and caption-burn render receipt. Final MP4 and render manifest are stored in private R2. Jobs reach `QC_PASSED` only after those checks.
- Instagram Reels and YouTube Shorts publisher adapters with synthetic/AI disclosure fields.
- QC-gated Cloud Tasks publishing workflow, separate per-platform receipts, YouTube processing polling, Instagram container readiness/permalink lookup, idempotency, and manual reconciliation for ambiguous irreversible uploads.
- Docker image, production configuration guards, staged GCP Terraform/Cloud Build deployment blueprint, and GitHub Actions CI (Python tests + Terraform format/validate).

### Latest CI

The latest verified main-branch GitHub Actions run (#311) passed the 81-test Python suite and Terraform formatting, initialization and validation checks. See the [Actions history](https://github.com/RibhavRS/influencer-os/actions) for current runs. Tests use mocked providers and platform APIs; they do not make billable video/TTS calls or publish real posts.

### Not yet deployed or verified

- Google Cloud project resources: Cloud Run, Cloud Tasks, Cloud Scheduler, IAM/OIDC and Secret Manager.
- Managed PostgreSQL and private Cloudflare R2 bucket/credentials.
- Real provider smoke tests for Gemini/Vertex, Replicate Wan, Vertex TTS and R2.
- Aanya identity consistency evaluation across multiple generated scenes and days.
- Final rendering currently runs in the API process; move it to a dedicated ephemeral Cloud Run Job/worker before daily production load.
- Live trend-source integration. The planner currently does not claim to have fetched live trend data.
- Analytics ingestion and feedback loop.
- External-account end-to-end publishing test (Instagram test/business account and YouTube unlisted/private testing) and reconciliation verification.
- Production spend caps, billing alerts and monitoring.

## Budget and safety defaults

- `PUBLISH_ENABLED=false`
- `DRY_RUN=true`
- Example configuration uses stub LLM/TTS/video providers; no paid calls happen until explicitly configured.
- Wan 2.2 I2V Fast is locked to 480p and one five-second generated scene per Short. The application reserves approximately ₹6.25 per scene using an estimated ₹1.25/second rate. This is an estimate guard, not a billing guarantee. Configure hard provider-side spend limits too.
- Prefer Vertex AI through Cloud Run service identity rather than adding another API-key subscription.
- Cloud-native scheduling uses Cloud Scheduler and Cloud Tasks; n8n Cloud is not required.
- The default music generator synthesizes an original instrumental bed from oscillator functions without third-party audio samples/recordings. Its provenance is stored with the asset. Any externally sourced track still needs explicit licence evidence for both Instagram and YouTube, including commercial use.
- Platform AI/synthetic-content disclosures are enabled in the publisher adapters. Do not remove provenance marks or represent Aanya as a real person.
- No secrets, access tokens or service-account JSON belong in Git.

## State machine

`IDEA → SCRIPTED → GENERATING → STORAGE_PENDING → EDITING → QC_PASSED → PUBLISHING → PUBLISHED`

Ambiguous provider or social-platform outcomes are represented with reconciliation states. The system must not repeat a paid generation or irreversible upload just because a network response was lost.

## Tests

```bash
pip install -r requirements.txt
PYTHONPATH=. pytest -q
```

GitHub Actions runs the mocked test suite on pushes and pull requests.

## Cloud deployment

See:
- `docs/INFRASTRUCTURE_DECISION.md`
- `docs/CLOUD_DEPLOYMENT.md`
- `docs/PRODUCTION_GATES.md`
- `docs/CONTENT_PROFILE_AANYA.md`
- `docs/ORIGINAL_MUSIC_POLICY.md`
