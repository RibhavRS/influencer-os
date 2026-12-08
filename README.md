# InfluencerOS — cloud-first creator automation

InfluencerOS is the cloud production system for Aanya Sharma, a fictional AI-generated lifestyle creator. Target flow: trend research → idea → script → video generation → voiceover → captions/music/editing → QC → Instagram + YouTube publishing → analytics.

## Phase 1 status

The API foundation and the first paid-video integration path are implemented and covered by cloud CI. This is **not yet a production-ready daily autopublisher**.

### Implemented in the repository
- FastAPI API with bearer-token protected job endpoints.
- PostgreSQL-compatible SQLAlchemy persistence and job status tracking.
- Idempotent job creation and a monthly estimated-cost reservation. Reservations for failed/ambiguous generations remain counted until reconciled.
- Replicate Wan 2.2 I2V Fast adapter locked to the 480p base output mode; 5-second portrait scene input.
- Async video submit/poll orchestration. The API persists a submission intent before the paid request and prevents blind duplicate submissions after retries/timeouts.
- Private S3-compatible storage adapter for Cloudflare R2. Generated output is copied from the temporary provider URL into private storage before the job moves to editing.
- FFmpeg helper that mixes voiceover/music and burns supplied SRT subtitles into the actual video pixels; it writes a hash-linked render receipt.
- FFprobe QC utility that checks duration, portrait format, audio stream and receipt evidence that captions were burned in.
- Cross-platform music-licence validation primitive requiring explicit Instagram and YouTube permissions, commercial use, source/licence URLs and saved evidence.
- Docker image, GitHub Actions CI, API/provider/storage tests and cloud deployment documentation.

### Still required before a complete daily pipeline
- Real trend research and AI-powered idea generation (current script provider is a stub).
- Production script generation and structured scene plans.
- TTS provider integration (Zephyr-style voice selection is not wired yet).
- Automatic transcription/SRT generation and orchestration of the renderer from stored generated media.
- A maintained music catalogue and automatic licensed-track selection; the current module validates licence records but does not discover or purchase tracks.
- A complete multi-scene editing pipeline (the low-cost provider currently generates one short AI scene per planned video).
- Meta Graph API and YouTube Data API publishing adapters, disclosure metadata, publication reconciliation and analytics ingestion.
- Cloud provisioning for Cloud Run, Cloud Scheduler, Cloud Tasks, Neon Postgres, R2, secrets and alerts.
- Real provider tests for Replicate/R2 and private/unlisted platform tests, followed by a controlled production release.

## Safety defaults
- `PUBLISH_ENABLED=false`
- `DRY_RUN=true`
- `VIDEO_PROVIDER=stub` until the Replicate key and private R2 credentials are configured.
- n8n workflow JSON is a reference template and is inactive.
- No credentials or service-account JSON are committed.

## Cloud CI
The latest main-branch GitHub Actions run completed successfully. It runs the automated test suite against SQLite; this does not certify real provider credentials, R2 access or social publishing.

## Test
Install dependencies from `requirements.txt` and run:
```bash
PYTHONPATH=. python -m pytest -q
```

## Deployment
See:
- `docs/INFRASTRUCTURE_DECISION.md`
- `docs/CLOUD_DEPLOYMENT.md`
- `docs/PRODUCTION_GATES.md`

No external cloud resources are provisioned by a GitHub commit. Cloud account creation, billing setup and secrets must be provisioned separately.
