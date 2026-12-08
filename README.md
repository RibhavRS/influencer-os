# InfluencerOS — cloud-first creator automation

InfluencerOS is the cloud production system for Aanya Sharma, a fictional AI-generated lifestyle creator. Target flow: content ideation → script → reference-image video → voiceover → captions/licensed music → render/QC → Instagram + YouTube publishing → analytics.

## Current status

Phase 1 API foundation and its unit/integration tests are in the private repository. This is **not yet a live, fully automated publisher**.

### Implemented and tested
- FastAPI job API with bearer-token protection.
- PostgreSQL-compatible SQLAlchemy persistence and content-job state tracking.
- Idempotent job creation and a monthly generation-budget reservation. The initial policy reserves one five-second generated scene per job.
- Gemini API adapter for structured idea candidates and validated script packages; deterministic stub mode remains available for CI and cloud smoke tests.
- Script package contains a hook, voiceover, exactly three planned scenes (one paid image-to-video scene, two still-motion scenes), timed caption segments, platform metadata, hashtags and a music-mood brief.
- Replicate Wan 2.2 I2V Fast adapter (480p, interpolation disabled), asynchronous submit/poll, reference-image validation and prediction receipts.
- Private S3-compatible object-storage adapter for copying temporary Replicate outputs into Cloudflare R2.
- Storage preflight before paid generation, duplicate-submit protection, and a STORAGE_PENDING recovery state if private storage is unavailable.
- FFmpeg rendering helper that burns SRT captions into pixels, mixes narration/music, and writes a hash-linked render receipt.
- FFprobe QC and cross-platform music-licence validation primitives.
- Docker container, cloud architecture/deployment docs, and GitHub Actions CI.

### Still required before daily unattended publishing
- Live trend research and a performance-feedback loop. The current ideation endpoint uses Aanya's content pillars and supplied context; it does not claim to know live trends.
- Cloud Scheduler/Cloud Tasks daily orchestration and automatic selection of one idea.
- Google Cloud Text-to-Speech (or another configured TTS) and Aanya's voice choice.
- Transcription/SRT generation and a complete render-worker pipeline that connects stored clips, narration, music and captions.
- A curated music catalogue with documented rights for both Instagram and YouTube.
- Meta Instagram Reels and YouTube Shorts publisher adapters, AI-disclosure flags, idempotency, status polling and reconciliation.
- Cloud Run services/jobs, managed database and R2 bucket deployment.
- End-to-end tests against real provider credentials and safe social destinations.

## Safety and budget defaults
- PUBLISH_ENABLED=false
- DRY_RUN=true
- Video generation uses Wan 2.2 I2V Fast at 480p and one 5-second scene per Short.
- The Gemini free tier may use prompts to improve Google's products; only public-facing, non-sensitive fictional creator content should be sent on that tier. A paid tier has a different data-use policy but adds cost.
- The n8n JSON is an inactive reference workflow; production scheduling is intended to use Cloud Scheduler + Cloud Tasks.
- No API keys or secrets are committed.
- CI uses mocked provider responses and does not submit billable generation requests.

## Test
Install dependencies from requirements.txt and run PYTHONPATH=. pytest -q.

## Cloud deployment
See docs/INFRASTRUCTURE_DECISION.md, docs/CLOUD_DEPLOYMENT.md, docs/PRODUCTION_GATES.md and docs/CONTENT_PROFILE_AANYA.md.
