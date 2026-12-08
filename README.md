# InfluencerOS — Cloud-first creator automation

InfluencerOS is the cloud production system for Aanya Sharma, a fictional AI-generated lifestyle creator. Target pipeline: trend research → idea → script → video generation → voiceover → captions/music/editing → QC → Instagram + YouTube publishing → analytics.

## Status
This repository is the Phase 1 foundation. It is **not yet a production-ready autopublisher**.

Implemented: FastAPI application and job endpoints; PostgreSQL-compatible SQLAlchemy persistence; idempotent job creation; estimated monthly budget gate; stub script provider and explicit unconfigured video-provider failure; FFprobe media inspection utility; Dockerfile and n8n daily workflow template; initial pytest tests and GitHub Actions CI.

Pending: real trend/LLM adapter; async image-reference video provider; TTS; cloud object storage; caption generation and burned-in caption verification; music catalogue with cross-platform licence metadata; Meta Instagram Graph API and YouTube Data API publisher adapters; publication reconciliation and analytics ingestion; cloud deployment; full end-to-end provider/platform tests.

## Safety defaults
- `PUBLISH_ENABLED=false`
- `DRY_RUN=true`
- n8n workflow template is inactive
- No secrets are committed
- Current provider implementations do not invoke paid generation or publishing APIs

## Run tests
```bash
pip install -r requirements.txt
pytest -q
```

See `docs/CLOUD_DEPLOYMENT.md` and `docs/PRODUCTION_GATES.md`.