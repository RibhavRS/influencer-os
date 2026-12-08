# Infrastructure decision — Phase 1

Decision date: 2026-12-08  
Priority: cloud-only, low idle cost, INR 1,000/month target.

## Chosen baseline

| Responsibility | Service | Why |
|---|---|---|
| API + orchestration endpoints | Google Cloud Run | Container deployment, scale-to-zero, request-based billing |
| Daily trigger | Google Cloud Scheduler | External schedule; avoids relying on in-process cron when a service is scaled to zero |
| Async task dispatch | Cloud Tasks | Retryable, delayed callbacks and stage transitions |
| Database | Neon Postgres Free initially | Managed Postgres; free allowance is finite and should be monitored |
| Video/object storage | Cloudflare R2 Standard | Free storage allowance and no egress charge within the published terms |
| Video generation | Replicate wan-video/wan-2.2-i2v-fast at 480p | Image-to-video; fixed price per output video |
| Rendering | Ephemeral Cloud Run worker/job | FFmpeg runs only when needed; no always-on GPU VM |
| Publishing | Meta Graph API + YouTube Data API | Direct platform publishing, idempotency and receipts stored in our DB |

## Important trade-offs

- Do not buy n8n Cloud at this stage. Its Starter plan is listed at EUR 20/month billed annually, already above the entire INR 1,000 target before generation or hosting.
- The n8n workflow JSON remains a development/reference artifact. Core scheduling should use Cloud Scheduler + Cloud Tasks so daily triggers still work when Cloud Run scales to zero.
- GitHub Actions provides 2,000 minutes/month on the Free plan for private repositories. We can use it for CI and deployment automation, but not as the production content scheduler or media worker; platform quotas, job timeouts and asset persistence are not a durable workflow engine.
- Cloud Run has published free-usage allowances, but region and consumption affect billing. Configure a budget alert before deployment.
- Cloud Scheduler includes a limited free job allowance; confirm account eligibility and region before provisioning.
- Neon and Cloudflare R2 free allowances are finite. Monitor compute, storage and operation usage; configure lifecycle expiry for intermediates.
- Replicate lists Wan 2.2 I2V Fast 480p at USD 0.05 per base output video, with interpolation priced separately at USD 0.065. At one base clip per day for 30 days, that is about USD 1.50 before taxes, FX and retries.
- The selected endpoint accepts a starting image. It does not guarantee that Aanya's identity remains exact across scenes; test multiple generations before enabling unattended daily content.
- Wan 3.0 is not selected for routine production: its current 480p price is USD 0.05 per output second, making five-second daily clips materially more expensive.
- More expensive reference-to-video modes may preserve identity better, but should be used only for controlled comparison tests, not recurring production under this budget.

## Budget controls

1. Keep the platform target at INR 1,000/month.
2. Configure provider-side monthly spending limits wherever available.
3. Reserve estimated generation cost before submitting a paid prediction.
4. Apply bounded retries; never retry an ambiguous paid generation without provider reconciliation.
5. Delete temporary render assets after successful publishing and retain final media according to a storage policy.
6. Alert on cost anomalies and stop generation on budget exhaustion.

## Deployment gate

No cloud resources are provisioned by this repository commit. Provisioning requires the account owner's Google Cloud, Neon and Cloudflare access, billing setup and secrets in their respective secret managers. Production publishing remains disabled until the production gates pass.
