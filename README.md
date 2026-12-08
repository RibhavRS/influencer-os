# InfluencerOS — cloud-first creator automation

InfluencerOS is the cloud production system for Aanya Sharma, a fictional AI-generated lifestyle creator. Target flow: daily ideas → script → one reference-image video scene → Zephyr voiceover → captions/licensed music → render/QC → Instagram + YouTube publishing → analytics.

## Current status

The private repository contains a working Phase 1 API foundation with mocked-provider CI. **It is not deployed and is not yet a fully automated publisher.** All runtime services are designed for cloud deployment; no user's PC is required.

### Implemented in code and covered by tests

- FastAPI API, bearer authentication, SQLAlchemy jobs and state tracking.
- Idempotent daily content endpoint using Asia/Kolkata date keys and a monthly generation reserve.
- Cloud Scheduler OIDC entrypoint: `POST /internal/scheduler/daily-content`. It creates the daily idea/script and submits the single generated scene when required configuration and the private Aanya reference image are present.
- Structured Gemini idea/script provider, Vertex AI service-identity adapter, and deterministic stub for CI.
- Script validation and phrase-level narration segments; one paid five-second scene per Short.
- Replicate Wan 2.2 I2V Fast adapter at 480p, asynchronous submit/poll, output storage in private R2, duplicate protection and storage recovery.
- Cloud Tasks polling with deterministic task IDs, OIDC identity checks and bounded retries.
- Vertex Gemini TTS with Zephyr voice, phrase-level audio assembly and duration-aligned SRT caption generation; WAV and SRT assets are stored privately in R2.
- FFmpeg render helper and `/v1/jobs/{job_id}/render` API create a 15-second three-shot master from one generated video clip plus two extracted-frame motion shots, burn SRT captions into pixels and write a hash-linked render receipt.
- Render API fetches source video, Zephyr WAV, SRT, music and licence evidence from private R2; checks cross-platform Instagram + YouTube rights and commercial use before rendering.
- FFprobe QC rejects missing/mismatched caption receipts, wrong dimensions, invalid duration or missing audio. Final MP4 and render receipt are persisted to private R2; job advances to `QC_PASSED` only after QC.
- Docker image, cloud configuration/security checks, and GitHub Actions CI.

Latest verified CI on main: **60 tests passed** (mocked API responses only; no billable generation or social publishing is performed by CI).

### Still required before public daily publishing

- Live trend-source integration and analytics feedback. Current ideation explicitly reports that it did not query a live trend feed.
- Move CPU-heavy final rendering from the synchronous API request into a dedicated Cloud Run Job/Cloud Tasks worker with bounded retries and reconciliation. The current render endpoint runs inside the API container and is a functional integration stage, not yet the final scalable worker topology.
- A curated, selectable music catalogue with pre-verified licence/evidence records for both Instagram and YouTube. The render API currently accepts a per-job track and its licence record; it blocks a track that lacks these rights.
- Meta Instagram Reels and YouTube Shorts publisher adapters, AI-disclosure metadata, per-platform idempotency, upload-status reconciliation and analytics ingestion.
- Cloud Run, Cloud Tasks and Cloud Scheduler provisioning, managed PostgreSQL, R2 bucket, secrets and IAM.
- End-to-end validation with the actual cloud project and external provider credentials.

## Budget and safety defaults

- `PUBLISH_ENABLED=false`
- `DRY_RUN=true`
- `LLM_PROVIDER=stub`, `TTS_PROVIDER=stub`, `VIDEO_PROVIDER=stub` in the example configuration. No paid provider call occurs until the provider is explicitly configured.
- Wan 2.2 I2V Fast is pinned to 480p with one 5-second generation per Short. The app reserves approximately INR 6.25 per generation using the configured INR 1.25/second estimate. This is a budget guard estimate, not a billing guarantee; also set provider-side caps.
- Vertex AI is the recommended cloud LLM/TTS path and uses Cloud Run's service identity. Direct Gemini API-key mode is optional for development.
- Only public-facing fictional Aanya content should be sent to third-party models. Platform AI/synthetic-content labels must be set where required.
- No API keys, tokens or service-account JSON belong in the repository.
- Music assets are not assumed to be copyright-free: each track must carry a validated licence record for both platforms.

## Test

```bash
pip install -r requirements.txt
PYTHONPATH=. pytest -q
```

CI uses mocked providers. It does not call paid generation, TTS, Meta or YouTube.

## Cloud deployment

See `docs/INFRASTRUCTURE_DECISION.md`, `docs/CLOUD_DEPLOYMENT.md`, `docs/PRODUCTION_GATES.md` and `docs/CONTENT_PROFILE_AANYA.md`.
