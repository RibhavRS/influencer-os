# InfluencerOS — cloud-first creator automation

InfluencerOS is the cloud production system for Aanya Sharma, a fictional AI-generated lifestyle creator. Target flow: trend research → idea → script → video generation → voiceover → captions/music/editing → QC → Instagram + YouTube publishing → analytics.

## Current status

Phase 1 foundation is committed. This is **not yet a production-ready autopublisher**.

Implemented:
- FastAPI API and protected job endpoints.
- PostgreSQL-compatible SQLAlchemy job persistence.
- Idempotent job creation and a monthly estimated-cost guard.
- Script-provider stub and a Replicate Wan 2.2 async image-to-video adapter (integration into job orchestration remains pending).
- FFmpeg rendering helper that burns captions into pixels and writes a hash-linked render receipt; FFprobe QC checks that receipt and media streams.
- Docker container definition.
- Cross-platform music-licence validation primitive and an inactive n8n workflow reference template.
- GitHub Actions CI and initial API tests.
- Cloud deployment, content profile and production-gate documentation.

Pending:
- Real daily idea research and LLM adapter.
- Wiring the Replicate adapter into persisted async job orchestration and private object storage.
- TTS adapter and voice configuration.
- Private cloud object-storage integration.
- Speech transcription/caption generation; renderer burn-in and receipt checks are implemented, but full media acceptance tests remain pending.
- Cross-platform music licence catalogue.
- Meta and YouTube publisher adapters, retries and reconciliation.
- Cloud resources, secrets and deployment.
- End-to-end tests against real providers and test social destinations.

## Safety defaults
- PUBLISH_ENABLED=false
- DRY_RUN=true
- The n8n workflow reference is inactive.
- No secrets are committed.
- No real paid provider calls are made by the stub providers.

## Test
Install dependencies from requirements.txt and run: PYTHONPATH=. pytest -q

## Deployment
See docs/INFRASTRUCTURE_DECISION.md, docs/CLOUD_DEPLOYMENT.md and docs/PRODUCTION_GATES.md.
