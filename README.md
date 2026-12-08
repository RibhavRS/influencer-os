# InfluencerOS — cloud-first creator automation

InfluencerOS is the cloud production system for Aanya Sharma, a fictional AI-generated lifestyle creator. Target flow: trend research → idea → script → reference-image video → voiceover → captions/licensed music → render/QC → Instagram + YouTube publishing → analytics.

## Current status

Phase 1 API foundation and its unit/integration tests are in the private repository. This is **not yet a live, fully automated publisher**.

### Implemented and tested
- FastAPI job API with bearer-token protection.
- PostgreSQL-compatible SQLAlchemy persistence and content-job state tracking.
- Idempotent job creation and a monthly generation-budget reservation. The initial policy reserves one five-second scene per job.
- Replicate Wan 2.2 I2V Fast adapter (480p, interpolation disabled), asynchronous submit/poll, reference-image validation and prediction receipts.
- Private S3-compatible object-storage adapter for copying temporary Replicate outputs into Cloudflare R2.
- Storage preflight before paid generation, duplicate-submit protection, and a STORAGE_PENDING recovery state if private storage is unavailable.
- FFmpeg rendering helper that burns SRT captions into pixels, mixes narration/music, and writes a hash-linked render receipt.
- FFprobe QC and cross-platform music-licence validation primitives.
- Docker container, cloud architecture/deployment docs, and GitHub Actions CI.

### Still required before daily unattended publishing
- Real trend research, idea scoring and LLM script/scene generation (the current script provider is a stub).
- TTS generation and voice selection.
- Transcription/SRT generation and a complete render-worker pipeline that connects stored clips, narration, music and captions.
- A curated music catalogue with documented rights for both Instagram and YouTube.
- Meta Instagram Reels and YouTube Shorts publisher adapters, AI-disclosure flags, idempotency, status polling and reconciliation.
- Cloud Scheduler/Cloud Tasks deployment and the Cloud Run services/jobs.
- End-to-end tests against real provider credentials and safe social destinations.

## Safety defaults
- PUBLISH_ENABLED=false
- DRY_RUN=true
- The n8n JSON is an inactive reference workflow; production scheduling is intended to use Cloud Scheduler + Cloud Tasks.
- No API keys or secrets are committed.
- The CI suite uses mocked provider responses and does not submit billable generation requests.

## Test
Install dependencies from requirements.txt and run PYTHONPATH=. pytest -q.

## Cloud deployment
See docs/INFRASTRUCTURE_DECISION.md, docs/CLOUD_DEPLOYMENT.md, docs/PRODUCTION_GATES.md and docs/CONTENT_PROFILE_AANYA.md.
