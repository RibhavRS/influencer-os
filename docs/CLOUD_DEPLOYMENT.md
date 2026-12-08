# Cloud deployment plan

Cloud-only is a project requirement. No component may depend on the owner's PC being online.

## Target services
- API: containerized FastAPI service on a low-cost cloud web/container platform.
- Database: managed PostgreSQL with backups.
- Orchestration: cloud-hosted n8n. Use self-hosted cloud containers only if operating cost fits the cap.
- Media storage: private object storage with expiring signed URLs and lifecycle cleanup.
- Rendering: ephemeral CPU worker containers; no always-on GPU VM.
- Video generation: asynchronous API provider, only after pricing and identity-reference tests.

## Deployment sequence
1. Provision managed PostgreSQL and store DATABASE_URL in the host secret manager.
2. Deploy the API container with a high-entropy API_BEARER_TOKEN.
3. Keep PUBLISH_ENABLED=false and DRY_RUN=true.
4. Deploy cloud n8n and configure INFLUENCEROS_API_URL and INFLUENCEROS_API_TOKEN in its credential store.
5. Import n8n/influenceros_daily_workflow.json and keep it inactive until real provider adapters are ready.
6. Configure provider credentials in secret storage, never in Git.
7. Test a low-cost generation, render, storage handoff and media QC cycle.
8. Test platform publishing in private/unlisted mode where supported.
9. Enable production publishing only after every item in docs/PRODUCTION_GATES.md passes.

## Budget policy
The application estimate gate is not a billing guarantee. Set hard monthly spend limits at each provider. INR 1,000/month is a ceiling; stop generation rather than exceed it.
