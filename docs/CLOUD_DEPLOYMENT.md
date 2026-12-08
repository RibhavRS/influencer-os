# Cloud deployment plan

InfluencerOS is cloud-only. No production task may depend on the owner's PC being online.

## Low-cost target architecture

- API: FastAPI container on Google Cloud Run.
- Daily scheduling: Google Cloud Scheduler calls an authenticated API endpoint. Do not rely on an in-process cron while Cloud Run scales to zero.
- Async processing: Cloud Tasks dispatches later stages, polling and callbacks with bounded retries.
- Database: managed Neon Postgres.
- Media storage: private Cloudflare R2 bucket with signed URLs and lifecycle cleanup.
- Rendering: ephemeral Cloud Run worker/job running FFmpeg. No always-on GPU VM.
- Video generation: asynchronous Replicate API adapter. Initial model candidate: wan-video/wan-2.2-i2v-fast at 480p, vertical 9:16, with 5–7 second clips, using Aanya's approved vertical reference image as the first frame.
- Publishing: Meta Graph API and YouTube Data API adapters, with publication receipts and idempotency stored in Postgres.
- n8n: optional, not required for the first deployment. Avoid n8n Cloud because its Starter plan is above the current monthly target.

## Provisioning sequence

1. Create/select a Google Cloud project and attach billing. Set a budget alert before deploying.
2. Provision Neon Postgres. Store its connection string in Google Secret Manager.
3. Create a private Cloudflare R2 bucket. Store access keys in Google Secret Manager.
4. Deploy the FastAPI Docker image to Cloud Run with a strong API_BEARER_TOKEN and DATABASE_URL.
5. Deploy rendering as a separate Cloud Run job or worker service. Keep concurrency and memory bounded.
6. Create one Cloud Scheduler job using the Asia/Kolkata timezone to call the daily planning endpoint.
7. Configure Cloud Tasks for delayed provider polling and publishing transitions.
8. Add Replicate, LLM and TTS credentials only after provider pricing and spend limits are verified.
9. Keep PUBLISH_ENABLED=false and DRY_RUN=true.
10. Run cloud integration tests using generated test assets and private/unlisted platform destinations where supported.
11. Enable production publishing only after every item in docs/PRODUCTION_GATES.md passes.

## Credentials

Never commit credentials, API tokens, service-account JSON or production .env files. Use the cloud secret manager. Rotate any credential accidentally exposed.

## Important billing notes

Cloud Run and Cloud Scheduler publish free usage allowances, but these are subject to region, account and consumption limits. Neon and Cloudflare R2 free allowances are also finite. Configure hard provider-side limits and billing alerts. INR 1,000/month is a ceiling, not a promise that the whole production stack will be free.
