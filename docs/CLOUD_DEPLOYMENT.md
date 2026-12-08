# Cloud deployment plan

InfluencerOS is cloud-only. No production task may depend on the owner's PC being online.

## Low-cost target architecture

- API: FastAPI container on Google Cloud Run.
- Daily scheduler: Google Cloud Scheduler calls an authenticated daily-production endpoint (not yet implemented).
- Async processing: Google Cloud Tasks dispatches provider polling, media processing and later publishing transitions with bounded retries. The Replicate video-poll callback and OIDC verification are implemented; live queue configuration remains pending.
- Database: managed Neon Postgres.
- Media storage: private Cloudflare R2 bucket with signed URLs and lifecycle cleanup.
- Rendering: ephemeral Cloud Run worker/job running FFmpeg. No always-on GPU VM.
- Video generation: asynchronous Replicate API adapter, Wan 2.2 I2V Fast at 480p; one 5-second scene per Short.
- Publishing: Meta Instagram Reels and YouTube Shorts API adapters (not yet implemented).

## Provisioning sequence

1. Create/select a Google Cloud project and attach billing. Set a budget alert before deploying.
2. Enable Cloud Run, Cloud Tasks, Cloud Scheduler, Artifact Registry, Secret Manager and IAM Credentials APIs.
3. Provision Neon Postgres. Store its connection string in Google Secret Manager.
4. Create a private Cloudflare R2 bucket. Store R2 credentials in Google Secret Manager.
5. Create a Cloud Run runtime service account. Grant it `roles/cloudtasks.enqueuer` on the project.
6. Create a separate Cloud Tasks callback service account in the same project as the queue. Grant it `roles/run.invoker` on the Cloud Run API service. Grant the Cloud Run runtime service account permission to act as this callback service account (`roles/iam.serviceAccountUser` at service-account scope). Cloud Tasks uses this callback identity to mint OIDC tokens.
7. Create a Cloud Tasks queue in `asia-south1`, using bounded dispatch rate, retry count and max backoff. Configure `CLOUD_TASKS_PROJECT`, `CLOUD_TASKS_LOCATION`, `CLOUD_TASKS_QUEUE`, `CLOUD_TASKS_BASE_URL`, `CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL`, and optional `CLOUD_TASKS_AUDIENCE`.
8. Deploy the FastAPI Docker image to Cloud Run with a strong API_BEARER_TOKEN, DATABASE_URL, R2 settings, Replicate token, and Cloud Tasks settings. Keep the service reachable over HTTPS; the internal callback route validates the Google OIDC token and expected service-account email.
9. Deploy rendering as a separate Cloud Run job or worker service. Keep concurrency and memory bounded.
10. Configure a Cloud Scheduler job only after the daily-production endpoint is implemented and tested. Use the Asia/Kolkata timezone.
11. Keep `PUBLISH_ENABLED=false` and `DRY_RUN=true`.
12. Run cloud integration tests using generated test assets and safe/unlisted platform destinations where supported. Enable public publishing only after all release gates pass.

## Cloud Tasks behavior

- After a paid video-generation request returns a prediction ID, the API schedules the first poll task.
- Each processing response schedules a deterministic next task ID; duplicate task creation is treated as idempotent.
- If the provider succeeds but R2 is temporarily unavailable, the same result URL is retried for private storage; a second paid generation is not submitted.
- The queue callback verifies a Google-signed OIDC ID token and checks the configured service-account email.
- The task retry limit is bounded. Exhaustion moves the job to `RECONCILIATION_REQUIRED`, not a blind new generation.
- The queue service account must have Cloud Run Invoker. The Cloud Run runtime service account needs Cloud Tasks Enqueuer and permission to act as the OIDC callback service account.

## Credentials

Never commit credentials, API tokens, service-account JSON or production .env files. Use the cloud secret manager. Rotate any credential accidentally exposed.

## Important billing notes

Cloud Run, Cloud Tasks and Cloud Scheduler have usage-based pricing and eligible free allowances; quotas and charges depend on region, account and consumption. Neon and Cloudflare R2 allowances are finite. Configure hard provider-side limits and billing alerts. INR 1,000/month is a target ceiling, not a promise that the whole production stack will be free.
