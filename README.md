# InfluencerOS — cloud-first creator automation

InfluencerOS is the cloud production system for Aanya Sharma, a fictional AI-generated lifestyle creator. The target flow is: daily idea selection → script → reference-image video generation → Zephyr voiceover → timed captions + original music → render/QC → Instagram Reels + YouTube Shorts → analytics.

## Current state

The private repository contains the Phase 1 application and the tested publishing orchestration. **It is not deployed to a cloud account and cannot publish until infrastructure and provider credentials are configured.** All runtime components are designed for cloud execution; no local PC or local n8n process is required.

### Implemented in code

- FastAPI API, bearer authentication, SQLAlchemy content jobs and explicit lifecycle state tracking.
- Asia/Kolkata daily scheduler endpoint with idempotency keyed by local calendar date.
- AI idea and structured script generation through Gemini/Vertex adapters, with deterministic stubs for CI. The API explicitly reports that live trend research is not yet included.
- Replicate Wan 2.2 I2V Fast, pinned to 480p and a single five-second reference-image scene per daily video. Asynchronous submit/poll, prediction reconciliation and private R2 storage.
- Google Cloud Tasks with deterministic task IDs, OIDC callback verification, bounded retries and duplicate task handling.
- Vertex Gemini 3.8 Flash-Lite TTS using the Zephyr voice. Narration is synthesized phrase-by-phrase; WAV and SRT files are saved in private R2. SRT timing is calculated from actual audio-segment durations.
- FFmpeg render path creates a 15-second vertical three-shot master: one generated five-second clip plus two moving still shots from frames of that same clip. This respects the one-generated-video-scene budget.
- Subtitles are burned into the video pixels. A render receipt records subtitle-filter application, cue count and output SHA-256; FFprobe QC validates the receipt against the exact final MP4, dimensions, duration and audio stream.
- Original procedural ambient music is synthesized in code without third-party recordings or samples. The music WAV, SHA-256 provenance and project usage grant are saved to private R2. An optional external catalogue path separately validates cross-platform licence evidence.
- QC-passed masters automatically enqueue a separate publishing stage only when `PUBLISH_ENABLED=true` and `DRY_RUN=false`.
- Instagram Reels publisher creates/polls/publishes containers, obtains the permalink and includes the AI-generated content flag.
- YouTube Shorts publisher uploads the final MP4, declares synthetic media, polls YouTube processing status and stores the resulting URL.
- Per-platform publishing receipts, idempotent intent records, safe retries and manual-reconciliation states prevent blind duplicate uploads after ambiguous outcomes.
- Docker image, production configuration validation, Cloud Scheduler/Tasks OIDC guards and GitHub Actions CI.

### Verified

GitHub-hosted CI runs the full mocked test suite. The latest verified successful run is [workflow run #236](https://github.com/RibhavRS/influencer-os/actions/runs/48129832928). Tests mock provider/platform APIs: CI does not spend credits, contact Meta/YouTube, or upload real content.

### Still required before unattended daily production

1. Provision Google Cloud Run, Cloud Tasks, Cloud Scheduler, service accounts/IAM, Secret Manager and billing alerts.
2. Provision Neon PostgreSQL and a private Cloudflare R2 bucket; upload Aanya's approved master reference portrait to the configured object URI.
3. Configure Replicate, Vertex AI, R2, Meta Instagram and YouTube OAuth credentials in cloud secret/config storage. No secrets belong in Git or chat.
4. Deploy the API and configure Cloud Scheduler in `Asia/Kolkata`; enable daily scheduling only after a real low-cost generation and render test.
5. Run a private/unlisted or otherwise controlled end-to-end publish test with the real platform accounts, then verify both post URLs and disclosure labels before switching to public auto-publishing.
6. Add a live trend data source and analytics feedback loop. Current ideation does not claim to query a live trend feed.
7. Move FFmpeg rendering from the API request process into a dedicated ephemeral render worker as a scaling improvement; the current render callback performs the render in the Cloud Run service.

## Budget and safety defaults

- Monthly target: INR 1,000. This is a target, not a guarantee that all hosting, taxes, foreign exchange, storage and retries will fit.
- Wan 2.2 I2V Fast is pinned to 480p, one five-second scene per short. The API reserves INR 6.25 per planned generation; configure provider-side hard spend caps as well.
- `PUBLISH_ENABLED=false`
- `DRY_RUN=true`
- `LLM_PROVIDER=stub`, `TTS_PROVIDER=stub`, `VIDEO_PROVIDER=stub` in the example configuration.
- Daily automation requires non-stub providers, R2 and Cloud Tasks; production publishing additionally requires both social credential sets.
- Synthetic-content disclosure flags are set in the Instagram and YouTube publisher adapters.
- The procedural music track is original oscillator synthesis and carries a stored usage grant/provenance record. No automated rights system can be guaranteed never to produce a false-positive match; retain the provenance artefacts.

## Run tests

```bash
pip install -r requirements.txt
PYTHONPATH=. pytest -q
```

CI uses mocked providers and no paid or public publishing calls.

## Cloud deployment

See `docs/INFRASTRUCTURE_DECISION.md`, `docs/CLOUD_DEPLOYMENT.md`, `docs/PRODUCTION_GATES.md`, `docs/MUSIC_PROVENANCE.md` and `docs/CONTENT_PROFILE_AANYA.md`.
