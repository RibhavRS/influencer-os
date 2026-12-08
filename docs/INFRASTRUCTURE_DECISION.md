# Infrastructure decision — Phase 1

Decision date: 2026-12-08  
Priority: cloud-only, low idle cost, INR 1,000/month target.

## Chosen baseline

| Responsibility | Service | Why |
|---|---|---|
| API + async job endpoints | Google Cloud Run | Container deployment and scale-to-zero |
| Daily trigger | Google Cloud Scheduler | Runs independently of API instance lifetime |
| Async stage dispatch | Cloud Tasks | Retryable polling/render/publish tasks |
| Database | Neon Postgres Free initially | Managed PostgreSQL; monitor free-tier compute/storage quota |
| Video/object storage | Cloudflare R2 Standard | S3-compatible private media storage; lifecycle expiry for intermediates |
| Video generation | Replicate Wan 2.2 I2V Fast, 480p | Image-to-video at a fixed per-output-video price |
| Rendering | Ephemeral Cloud Run worker/job | FFmpeg runs only when required; no always-on GPU server |
| Publishing | Meta Graph API + YouTube Data API | Direct platform publishing with per-platform receipts |

## Model and generation budget

The Phase 1 default is `wan-video/wan-2.2-i2v-fast` at 480p, with interpolation disabled.

Replicate's current model schema lists:
- One required starting image and a text prompt.
- 81–121 frames, with 81 frames as the default.
- 16 FPS as the default frame rate.
- A 480p base price of USD 0.05 per output video; interpolation is a more expensive option.
- Commercial use is permitted by the model listing, and the model listing states inputs/outputs are not retained or used for training.

At USD 0.05 per generated video, 30 five-second clips per month are approximately USD 1.50, or roughly INR 140 at an indicative USD/INR rate of about 92.7. This is before taxes, foreign-exchange fees, retries and other service costs. The application reserves INR 6.25 per planned five-second generation (INR 1.25 per second), giving some room above the base model price.

Wan 3.0 is not the default because Replicate currently lists 480p at USD 0.05 per output second. A five-second clip every day for 30 days would be USD 7.50 (approximately INR 695 at the same indicative exchange rate), before taxes and fees. That consumes materially more of the monthly budget.

The Wan 2.2 model uses the supplied starting image. It does not guarantee identity consistency across different scenes. The first acceptance test must compare Aanya's face, hair, clothing and overall character consistency against the approved reference image before generating a content calendar at scale.

## Cloud cost controls

- Do not purchase n8n Cloud at this stage. Its Starter plan would consume most or all of the monthly target before generation and storage.
- Keep the n8n JSON as a development/reference artifact. Production scheduling should use Cloud Scheduler + Cloud Tasks.
- Cloud Run has usage-based pricing and a free allowance, but region and workload affect billing. Configure a GCP budget alert and inspect actual billing.
- Cloud Scheduler includes a limited free allowance; keep the schedule to the minimum number of jobs.
- Neon Free and R2 free allowances have quotas; monitor use and set expiry on temporary assets.
- Provider-side hard spending caps are mandatory; the application estimate gate is not a guarantee of provider billing.
- The first release is limited to one Wan 2.2 480p scene per daily video. Use the Aanya master still and approved non-AI visual assets for other shots until analytics and budget permit more generation.
- Bounded retries only. A timeout after a paid generation submit must be reconciled by prediction ID before any retry.
- Delete temporary render/intermediate assets after successful publication; retain the final MP4, script, music licence evidence and platform receipts according to retention policy.

## Deployment gate

No cloud resources are provisioned by this repository. Provisioning requires the account owner's Google Cloud, Neon and Cloudflare accounts, billing setup and secrets in each service's secret manager. Production video generation remains disabled until Replicate and private R2 credentials are configured. Public publishing remains disabled until the production gates pass.
