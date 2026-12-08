# InfluencerOS — cloud-first creator automation

InfluencerOS is the cloud production system for Aanya Sharma, a fictional AI-generated lifestyle creator.

Target flow: daily content ideas → script → one reference-image video scene → Zephyr voiceover → timed captions + original/licensed music → FFmpeg render/QC → Instagram Reels + YouTube Shorts → analytics.

## Current status

The private repository contains a substantial Phase 1 implementation with mocked-provider CI. **It is not deployed to a cloud project and public auto-publishing is still disabled.** All runtime services are designed for cloud deployment; no user's PC is required.

### Implemented in code and covered by tests

- FastAPI API, bearer authentication, SQLAlchemy content jobs, durable status/receipt records and idempotency.
- Daily scheduler OIDC entrypoint: \`POST /internal/scheduler/daily-content\`, using Asia/Kolkata date keys and a monthly generation reserve.
- Structured Gemini/Vertex idea and script provider; deterministic stub for CI.
- Script validation and phrase-level narration segments, with exactly one budgeted five-second video generation scene per Short.
- Replicate Wan 2.2 I2V Fast adapter at 480p, asynchronous submit/poll, reference-image input, private R2 output storage, duplicate protection and storage recovery.
- Cloud Tasks polling with deterministic task IDs, OIDC identity checks, bounded retries and asynchronous voiceover/render/publish dispatch.
- Vertex Gemini TTS with Zephyr voice; phrase-level audio assembly and duration-aligned SRT captions stored privately in R2.
- FFmpeg render helper and \`/v1/jobs/{job_id}/render\` API create a 15-second three-shot vertical master from one generated video clip plus two extracted-frame motion shots. Captions are burned into video pixels, narration/music are mixed, and a hash-linked render receipt is written.
- Music stage defaults to original procedural oscillator-generated instrumental audio (no third-party samples/recordings); optional catalogue music is accepted only with explicit cross-platform and commercial-use licence evidence.
- Render/QC validates source video, voiceover, SRT, music and licence evidence; FFprobe checks dimensions/duration/audio and the render receipt confirms caption burn-in. Final MP4 and receipt are persisted to private R2; job advances to \`QC_PASSED\` only after passing QC.
- Instagram Reels and YouTube Shorts publisher adapters plus Cloud Tasks orchestration after QC. Instagram AI label and YouTube synthetic-media disclosure are included. Each destination has its own publication receipt and status polling.
- Publishing workflow guards against duplicate posts. Ambiguous irreversible upload outcomes are marked for reconciliation instead of blindly retrying. Processing still in progress on one platform can continue polling without re-uploading a completed/ambiguous upload on the other.
- Docker image, cloud configuration/security checks, production gates and GitHub Actions CI.

Latest verified CI on main: **79 tests passed** in GitHub Actions run [#236](https://github.com/RibhavRS/influencer-os/actions/runs/48129832928). These are mocked-provider tests; CI does not make billable model calls or publish to social accounts.

### Still required before unattended public daily publishing

- Provision Cloud Run services, Cloud Tasks queue, Cloud Scheduler job, managed PostgreSQL, private R2 bucket, IAM/service accounts and Secret Manager values.
- Deploy the API and move CPU-heavy FFmpeg rendering into a dedicated Cloud Run Job/worker (the current render endpoint runs the render in the API container; this is a functional integration stage, not the final scalable worker topology).
- Store Aanya's approved master reference image in private R2 and test identity consistency on real generated clips.
- Configure Gemini/Vertex, Replicate, R2, Meta and YouTube credentials in cloud secret management; no secrets belong in GitHub or chat.
- Run real end-to-end provider tests and safe-destination publishing tests, then verify platform disclosures and receipts.
- Connect a live trend source and analytics feedback loop. Current ideation states clearly that no live trend feed was queried.
- Add a selectable, curated music catalogue with durable evidence records if using tracks beyond the original procedural soundtrack.
- Configure provider-side spending caps and alerting.

## Budget and safety defaults

- \`PUBLISH_ENABLED=false\`
- \`DRY_RUN=true\`
- \`LLM_PROVIDER=stub\`, \`TTS_PROVIDER=stub\`, \`VIDEO_PROVIDER=stub\` in the example configuration. Real providers require explicit cloud configuration.
- Wan 2.2 I2V Fast is pinned to 480p with one 5-second generation per Short. The app reserves approximately INR 6.25 per generation using a configurable INR 1.25/second estimate. This is a budget guard estimate, not a billing guarantee; set provider-side caps too.
- Vertex AI is the recommended cloud LLM/TTS path and uses Cloud Run's service identity. Direct Gemini API-key mode is optional for development.
- Only public-facing fictional Aanya content should be sent to third-party models. Platform AI/synthetic-content labels are set by the publisher adapters where applicable.
- No API keys, tokens or service-account JSON belong in this repository.
- Music is not assumed to be copyright-free. Original procedural music is synthesized by project code; catalogue tracks require a verified licence for both platforms and commercial use.

## Test

\`\`\`bash
pip install -r requirements.txt
PYTHONPATH=. pytest -q
\`\`\`

CI uses mocked providers. It does not call paid generation, TTS, Meta or YouTube.

## Cloud deployment

See \`docs/INFRASTRUCTURE_DECISION.md\`, \`docs/CLOUD_DEPLOYMENT.md\`, \`docs/PRODUCTION_GATES.md\`, \`docs/CONTENT_PROFILE_AANYA.md\` and \`docs/ORIGINAL_MUSIC_POLICY.md\`.
