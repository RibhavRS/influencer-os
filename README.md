# InfluencerOS — cloud-first creator automation

InfluencerOS is the cloud production system for Aanya Sharma, a fictional AI-generated lifestyle creator. Target flow: trend research → idea → script → video generation → voiceover → captions/music/editing → QC → Instagram + YouTube publishing → analytics.

## Current status

Phase 1 foundation is committed. This is **not yet a production-ready autopublisher**.

Implemented:
- FastAPI API and protected job endpoints.
- PostgreSQL-compatible SQLAlchemy job persistence.
- Idempotent job creation and a monthly estimated-cost guard.
- Script-provider stub.
- Replicate Wan 3.0 async prediction adapter and tests.
- FFprobe media inspection, FFmpeg caption burn-in and render receipt.
- Cross-platform music licence validation helper.
- Docker container definition.
- Inactive n8n workflow reference template.
- GitHub Actions CI and cloud deployment / production gate documentation.

Pending:
- Real daily idea research and LLM adapter.
- Connect the Replicate adapter to persisted content-job orchestration and durable media storage.
- TTS adapter and voice configuration.
- Caption generation from the approved script/audio.
- Cloud deployment and secret configuration.
- Meta and YouTube publisher adapters, retries and reconciliation.
- End-to-end tests against real providers and test social destinations.

## Safety defaults
- PUBLISH_ENABLED=false
- DRY_RUN=true
- No secrets are committed.
- Provider API calls are not started by the CI tests.
- Public publishing remains blocked until docs/PRODUCTION_GATES.md passes.

## Test
Install dependencies from requirements.txt and run pytest -q.

## Deployment
See docs/INFRASTRUCTURE_DECISION.md, docs/CLOUD_DEPLOYMENT.md and docs/PRODUCTION_GATES.md.
