# Google Cloud infrastructure bootstrap

This is a two-stage Terraform deployment. It does **not** run automatically and it does not publish content by itself. Review the plan and costs before each apply.

## Prerequisites

- Google Cloud project with billing enabled and budget alerts configured.
- Terraform >= 1.6.
- Authenticated Google Cloud CLI / Application Default Credentials with permission to enable APIs, create IAM/service accounts, Artifact Registry, Cloud Run, Cloud Tasks and Cloud Scheduler resources.
- A Docker image already built and pushed to Artifact Registry (or a separate bootstrap process to push the first image).
- Neon PostgreSQL database and private Cloudflare R2 bucket created separately.
- Existing Secret Manager secrets for database URL, API bearer token, R2 credentials and provider credentials.

Do not commit `.tfvars`, state files or secret values.

## Stage 1 — deploy the API without live scheduling

Create a local, untracked `terraform.tfvars` with:

```hcl
project_id                 = "YOUR_GCP_PROJECT_ID"
region                     = "asia-south1"
image_uri                  = "asia-south1-docker.pkg.dev/YOUR_GCP_PROJECT_ID/influencer-os/influencer-os-api:VERSION"
r2_endpoint                = "https://YOUR_ACCOUNT_ID.r2.cloudflarestorage.com"
r2_bucket                  = "influenceros"
aanya_reference_object_uri = "s3://influenceros/aanya/references/aanya-master.jpg"
enable_live_automation     = false

secret_env_bindings = {
  DATABASE_URL          = "influencer-os-database-url"
  API_BEARER_TOKEN      = "influencer-os-api-bearer-token"
  REPLICATE_API_TOKEN   = "influencer-os-replicate-token"
  OBJECT_STORAGE_ACCESS_KEY = "influencer-os-r2-access-key"
  OBJECT_STORAGE_SECRET_KEY = "influencer-os-r2-secret-key"
}
```

The secret IDs in the example must already exist in Secret Manager. Add the exact environment-name to secret-ID bindings required by your deployment. Do not place secret payloads in Terraform variables or source control.

Run:

```bash
terraform init
terraform fmt -check -recursive
terraform validate
terraform plan -out=tfplan
terraform apply tfplan
```

Stage 1 deploys the API with `PUBLISH_ENABLED=false`, `DRY_RUN=true`, and orchestration disabled. It also creates the Cloud Tasks queue and service accounts. Save the output `cloud_run_service_url`.

## Stage 2 — enable the authenticated daily workflow

Update the same untracked `terraform.tfvars`:

```hcl
service_base_url       = "THE_CLOUD_RUN_SERVICE_URL_FROM_STAGE_1"
enable_live_automation = true
```

Ensure the secret map contains every required value for `APP_ENV=production`, including Vertex project if you override it, Replicate token, R2 access, database URL and API bearer token. The runtime service account uses ADC for Vertex; do not create or upload service-account JSON keys.

Review the diff carefully:

```bash
terraform plan -out=tfplan
terraform apply tfplan
```

This stage enables Cloud Tasks and creates the Cloud Scheduler job in `Asia/Kolkata`. **Production publishing remains disabled**; the Terraform module deliberately hard-codes `PUBLISH_ENABLED=false` and `DRY_RUN=true`. Do not edit those defaults until the end-to-end test gates in `docs/PRODUCTION_GATES.md` pass.

## Outputs

- `cloud_run_service_url`
- `artifact_registry_repository`
- Runtime, callback and scheduler service account emails
- Cloud Tasks queue name
- Daily Scheduler job name (null in Stage 1)

## Cost and safety

- Cloud resources may incur charges. Set a Google Cloud billing budget and provider-side Replicate limits first.
- Cloud Tasks queue and service accounts are created even during Stage 1, but no recurring job runs until Stage 2.
- Cloud Run scales to zero and is limited to the configured maximum instance count.
- The API's generation estimate is a second guardrail, not a substitute for provider billing limits.
- Destroying this stack does not delete Neon data, R2 objects or Secret Manager secret payloads.
