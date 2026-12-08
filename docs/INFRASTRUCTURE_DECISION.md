# Infrastructure decision — Phase 1

Decision date: 2026-12-08  
Priority: cloud-only, low idle cost, INR 1,000/month target.

## Chosen baseline

| Responsibility | Service | Why |
|---|---|---|
| API + orchestration endpoints | Google Cloud Run | Container deployment, scale-to-zero, request-based billing |
| Daily trigger | Google Cloud Scheduler | External schedule; avoids relying on in-process cron when a service is scaled to zero |
| Async task dispatch | Cloud Tasks | Retryable, delayed callbacks and stage transitions |
| Database | Neon Postgres Free initially | Managed Postgres; free allowance is 100 CU-hours and 1 GB per project |
| Video/object storage | Cloudflare R2 Standard | 10 GB-month free storage allowance and no egress charge |
| Video generation | Replicate alibaba/wan-3 at 480p | Image-to-video with pay-per-output-second pricing |
| Rendering | Ephemeral Cloud Run worker/job | FFmpeg runs only when needed; no always-on GPU VM |
| Publishing | Meta Graph API + YouTube Data API | Direct platform publishing, idempotency and receipts stored in our DB |

## Important trade-offs

- Do not buy n8n Cloud at this stage. Its Starter plan is listed at EUR 20/month billed annually, already above the entire INR 1,000 target before generation or hosting.
- The n8n workflow JSON remains a development/reference artifact. Core scheduling should use Cloud Scheduler + Cloud Tasks so daily triggers still work when Cloud Run scales to zero.
- Cloud Run's published free usage includes request/CPU/memory allowances, but region and usage affect billing. Configure a budget alert and inspect billing after deployment.
- Cloud Scheduler currently includes the first three jobs per billing account at no charge.
- Neon Free currently lists 100 CU-hours and 1 GB storage per project. Monitor compute and storage; do not assume unlimited production capacity.
- R2 Standard currently includes 10 GB-month, 1 million Class A and 10 million Class B operations, with free egress. Use lifecycle expiry for intermediate assets.
- For Wan 3.0, Replicate lists 480p at USD 0.025 per output second. A 5-second generation every day for 30 days is approximately USD 3.75 before tax, FX and retries.
- Wan 2.7 R2V offers stronger reference-to-video identity conditioning but costs USD 0.10/output second; 5 seconds daily for 30 days would be approximately USD 15 before tax and FX. This exceeds our target, so reserve it for controlled identity-quality tests, not daily production.
- Wan 3.0 image-to-video animates one starting image. It is cheaper, but identity consistency across separate clips must be measured rather than assumed.

## Budget controls

1. Keep the platform target at INR 1,000/month.
2. Configure provider-side monthly spend limits wherever available.
3. Estimate each requested generation before submission and reject jobs that exceed the remaining budget.
4. Apply bounded retries; never retry a paid generation automatically without a retry budget.
5. Delete temporary render assets after successful publishing and retain final media according to a storage policy.
6. Alert on cost anomalies and stop generation on budget exhaustion.

## Deployment gate

No cloud resources are provisioned by this repository commit. Provisioning requires the account owner's Google Cloud, Neon and Cloudflare access, billing setup and secrets in their respective secret managers. Production publishing remains disabled until the production gates pass.
