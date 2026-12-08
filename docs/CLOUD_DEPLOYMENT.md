# Cloud deployment plan

InfluencerOS is cloud-only. No production task may depend on the owner's PC being online.

## Target architecture

- **API:** FastAPI container on Google Cloud Run.
- **Daily trigger:** Cloud Scheduler calls the authenticated `POST /internal/scheduler/daily-content` endpoint. The endpoint exists; the actual Scheduler job is not provisioned yet.
- **Async video polling:** Google Cloud Tasks dispatches `POST /internal/tasks/video-poll` with OIDC. Poll callback and identity verification are implemented; live queue configuration remains to be provisioned.
- **Database:** managed Neon PostgreSQL.
- **Media storage:** private Cloudflare R2 bucket with signed URLs and lifecycle cleanup.
- **Generation:** asynchronous Replicate Wan 2.2 I2V Fast, pinned to 480p and a five-second scene.
- **Voiceover:** Vertex Gemini TTS using Cloud Run service identity and Zephyr voice.
- **Rendering:** FFmpeg helper and QC are implemented; the separate Cloud Run render worker and orchestration from generated voiceover to final MP4 still need to be completed.
- **Publishing:** Meta Instagram Reels and YouTube Shorts adapters are not yet implemented.

## Required cloud resources

1. Google Cloud project with billing budget alerts.
2. Cloud Run API service and runtime service account.
3. Cloud Tasks queue and callback service account.
4. Cloud Scheduler job and scheduler service account.
5. Secret Manager for Replicate and R2 secrets.
6. Neon PostgreSQL database.
7. Private Cloudflare R2 bucket.
8. Replicate API token.
9. Vertex AI enabled in the project and the Cloud Run runtime service account granted the required Vertex AI invocation role.
10. Aanya's approved master portrait uploaded to private R2.

## Provisioning sequence

1. Create/select a Google Cloud project and attach billing. Set alerts for unexpected spend before deployment.
2. Enable Cloud Run, Cloud Tasks, Cloud Scheduler, Artifact Registry, Secret Manager, IAM Credentials and Vertex AI APIs.
3. Provision Neon PostgreSQL and put its connection URL in Secret Manager.
4. Create a private R2 bucket. Store R2 endpoint, bucket, access key and secret in Secret Manager.
5. Upload Aanya's approved master portrait to R2, e.g. `s3://influenceros/aanya/references/aanya-master.jpg`. Set `AANYA_REFERENCE_OBJECT_URI` to the actual object URI.
6. Create the Cloud Run runtime service account. Grant the least-privilege roles needed for Vertex AI invocation, Cloud Tasks enqueueing and use of the Cloud Tasks callback service account.
7. Create a separate Cloud Tasks callback service account. Grant it `roles/run.invoker` on the Cloud Run API service. Grant the runtime service account permission to act as this callback service account (`roles/iam.serviceAccountUser` at service-account scope).
8. Create a Cloud Tasks queue in `asia-south1` with bounded dispatch rate, retry count and max backoff. Configure `CLOUD_TASKS_PROJECT`, `CLOUD_TASKS_LOCATION`, `CLOUD_TASKS_QUEUE`, `CLOUD_TASKS_BASE_URL`, `CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL` and the expected audience.
9. Deploy the API Docker image to Cloud Run with PostgreSQL, R2, Vertex, Replicate and Cloud Tasks configuration. Keep the service reachable over HTTPS; internal task callbacks verify Google OIDC tokens and the expected service account.
10. Set `LLM_PROVIDER=vertex`, `TTS_PROVIDER=vertex`, `VIDEO_PROVIDER=replicate` only after service identity, billing caps and required resource settings are in place. Set `VERTEX_PROJECT`, `VERTEX_TEXT_MODEL`, `TTS_MODEL`, `TTS_VOICE=Zephyr`, `REPLICATE_API_TOKEN` and model settings in the deployment secret/config store.
11. Create a Cloud Scheduler job in timezone `Asia/Kolkata` that POSTs to `/internal/scheduler/daily-content` with OIDC using `CLOUD_SCHEDULER_SERVICE_ACCOUNT_EMAIL` and the configured audience. Set `CLOUD_SCHEDULER_ENABLED=true`.
12. Deploy a separate ephemeral Cloud Run render worker/job after the R2 media/caption/music handoff and QC integration are complete. Do not keep an always-on GPU VM.
13. Keep `PUBLISH_ENABLED=false` and `DRY_RUN=true` until every production gate is verified.

## Cloud Tasks behavior

- After a paid Replicate request returns a prediction ID, the API schedules the first poll task.
- Each processing response schedules a deterministic next task ID; duplicate task creation is treated as idempotent.
- If Replicate succeeds but R2 is temporarily unavailable, the same result URL is retried for private storage; a second paid generation is not submitted.
- The queue callback verifies the Google-signed OIDC token and checks the configured service-account email.
- Retry exhaustion moves the job to reconciliation rather than blindly starting another generation.

## Cloud Scheduler behavior

- The internal route uses a separate OIDC identity check from the public bearer-token API.
- Daily idempotency key is based on the Asia/Kolkata date. Repeated scheduler deliveries on the same date return the existing job rather than create a second one.
- The route selects a single AI-ranked idea and creates a structured script. It then submits one five-second generated scene only when Replicate and Aanya's private reference image are configured.
- It currently does not query a live trend feed and does not publish to Instagram or YouTube.

## Credentials and safety

Never commit API keys, access tokens, service-account JSON or production `.env` files. Use Google Secret Manager and Cloud Run's service identity. Rotate any credential accidentally exposed.

## Billing notes

Cloud Run, Cloud Tasks and Cloud Scheduler have usage-based pricing and eligible free allowances; quotas and charges depend on region, account and consumption. Neon and R2 allowances are finite. Configure hard provider-side limits and billing alerts. INR 1,000/month is a target ceiling, not a guarantee that every production component will fit under it.
