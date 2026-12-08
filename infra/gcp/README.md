# Google Cloud deployment — cloud-only staged rollout

This Terraform module provisions Google Cloud resources for InfluencerOS. Use Google Cloud Shell or another cloud-hosted Terraform runner. Do not build images, render media or run production orchestration on your personal PC.

The rollout has five controlled stages. Public publishing and the recurring daily schedule are separate opt-ins.

## Prerequisites

- Google Cloud project with billing enabled and a budget alert.
- Cloud Shell with Terraform >= 1.9 and Application Default Credentials.
- Private Neon PostgreSQL and Cloudflare R2 accounts.
- Secret Manager secret IDs (secret payloads are entered in Google Cloud Secret Manager, never committed to Git or copied into chat).
- Aanya's approved master portrait in private R2.
- Private GitHub repository connected to Cloud Build.

## Stage 0 — remote state and cloud foundation

Open Google Cloud Shell from the browser. Create a private, versioned GCS bucket for Terraform state:

```bash
export PROJECT_ID="YOUR_GCP_PROJECT_ID"
export REGION="asia-south1"
export TF_STATE_BUCKET="influencer-os-tfstate-${PROJECT_ID}"

gcloud config set project "$PROJECT_ID"
gcloud storage buckets create "gs://$TF_STATE_BUCKET" \
  --project="$PROJECT_ID" \
  --location="$REGION" \
  --uniform-bucket-level-access
gcloud storage buckets update "gs://$TF_STATE_BUCKET" --versioning
```

Create an untracked `infra/gcp/terraform.tfvars`:

```hcl
project_id               = "YOUR_GCP_PROJECT_ID"
region                   = "asia-south1"
deploy_service           = false
enable_live_automation   = false
enable_daily_scheduler   = false
enable_public_publishing = false
```

Then initialize the GCS backend and apply the foundation:

```bash
cd infra/gcp
terraform init \
  -backend-config="bucket=$TF_STATE_BUCKET" \
  -backend-config="prefix=influencer-os/prod"
terraform fmt -recursive
terraform validate
terraform plan -out=tfplan
terraform apply tfplan
```

This enables required Google APIs and creates Artifact Registry, the Cloud Tasks queue and runtime/task/scheduler service accounts. It does not deploy Cloud Run or create the recurring Scheduler job.

## Build the container in Cloud Build

Connect private repository `RibhavRS/influencer-os` to Cloud Build in Google Cloud Console. Create a trigger for branch `main` using the repository-root `cloudbuild.yaml`.

Grant the trigger's build service account `roles/artifactregistry.writer` on the `influencer-os` Artifact Registry repository. Run the trigger. Cloud Build builds the Docker image and pushes a commit-tagged image:

```text
asia-south1-docker.pkg.dev/YOUR_GCP_PROJECT_ID/influencer-os/influencer-os:COMMIT_SHA
```

No local Docker daemon is required.

## Stage 1 — deploy the API in stub mode

Create Secret Manager secrets and versions for:

- `DATABASE_URL`: Neon PostgreSQL connection string.
- `API_BEARER_TOKEN`: a unique random secret of at least 32 characters.

Update the untracked `terraform.tfvars`:

```hcl
deploy_service = true
image_uri = "asia-south1-docker.pkg.dev/YOUR_GCP_PROJECT_ID/influencer-os/influencer-os:COMMIT_SHA"

# Optional: allow only your Google identity to invoke the private API for smoke tests.
# Leave blank to keep the service private to Cloud Tasks and Scheduler identities.
api_invoker_member = "user:YOUR_GOOGLE_ACCOUNT_EMAIL"

secret_env_bindings = {
  DATABASE_URL     = "influencer-os-database-url"
  API_BEARER_TOKEN = "influencer-os-api-bearer-token"
}
```

Keep `enable_live_automation=false`, `enable_daily_scheduler=false` and `enable_public_publishing=false`. Review the plan and apply. The service deploys with stub providers, dry-run publishing and no recurring content generation.

Save the Terraform output `cloud_run_service_url`.

## Stage 2 — enable live generation and Cloud Tasks, not the daily schedule

Before this stage, upload Aanya's approved portrait to private R2, create Secret Manager versions for the Replicate token and R2 access/secret keys, and set a provider-side Replicate spending cap.

Update `terraform.tfvars`:

```hcl
service_base_url         = "CLOUD_RUN_SERVICE_URL_FROM_STAGE_1"
enable_live_automation   = true
enable_daily_scheduler   = false
enable_public_publishing = false
scheduler_test_impersonator_member = "user:YOUR_GOOGLE_ACCOUNT_EMAIL"

r2_endpoint = "https://YOUR_ACCOUNT_ID.r2.cloudflarestorage.com"
r2_bucket = "influenceros"
aanya_reference_object_uri = "s3://influenceros/aanya/references/aanya-master.jpg"

secret_env_bindings = {
  DATABASE_URL              = "influencer-os-database-url"
  API_BEARER_TOKEN          = "influencer-os-api-bearer-token"
  REPLICATE_API_TOKEN       = "influencer-os-replicate-token"
  OBJECT_STORAGE_ACCESS_KEY = "influencer-os-r2-access-key"
  OBJECT_STORAGE_SECRET_KEY = "influencer-os-r2-secret-key"
}
```

Review the plan and apply. Vertex/Replicate and Cloud Tasks become active, but the Scheduler remains off and no platform publishing is allowed.

For a one-off end-to-end smoke test, temporarily allow your Google identity to impersonate the dedicated Scheduler service account by setting this variable in `terraform.tfvars`:

```hcl
scheduler_test_impersonator_member = "user:YOUR_GOOGLE_ACCOUNT_EMAIL"
```

Apply the change, then from Cloud Shell run:

```bash
SCHEDULER_SA="$(terraform output -raw scheduler_service_account_email)"
SERVICE_URL="$(terraform output -raw cloud_run_service_url)"
TOKEN="$(gcloud auth print-identity-token \
  --impersonate-service-account="$SCHEDULER_SA" \
  --audiences="$SERVICE_URL")"

curl --fail-with-body -X POST \
  "$SERVICE_URL/internal/scheduler/daily-content" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json"
```

This triggers one daily job through the same OIDC identity check used by Cloud Scheduler, without creating a recurring schedule. It can incur one five-second Replicate generation charge plus small Vertex/TTS usage. Verify the private R2 handoff, Zephyr narration, timed captions, original procedural music, FFmpeg render receipt and QC result. After the smoke test, remove `scheduler_test_impersonator_member` from `terraform.tfvars`, plan and apply to revoke the temporary impersonation grant.

## Stage 3 — one controlled publishing test

Do not enable this until the final MP4 passes QC, its receipt proves captions were burned in, and the music provenance/licence covers both destinations.

Create Secret Manager secrets and versions for:

- `META_IG_USER_ID`
- `META_ACCESS_TOKEN`
- `YOUTUBE_CLIENT_ID`
- `YOUTUBE_CLIENT_SECRET`
- `YOUTUBE_REFRESH_TOKEN`

Add those names to `secret_env_bindings`, then set:

```hcl
enable_public_publishing = true
enable_daily_scheduler  = false
youtube_privacy_status  = "unlisted"
```

This turns on automatic publishing for QC-passed jobs, but does not create a daily trigger. Instagram's API publication may be visible on the connected test account; use an appropriate test account for this controlled check. YouTube remains unlisted. Verify both URLs, AI disclosures, processing completion and duplicate-safe retry behaviour.

## Stage 4 — enable daily publishing

After the controlled test succeeds on both platforms, set:

```hcl
enable_public_publishing = true
enable_daily_scheduler  = true
youtube_privacy_status  = "public"
```

Review the plan and apply. This creates the 9 AM `Asia/Kolkata` Cloud Scheduler job and enables automatic publishing of QC-passed videos to both platforms.

## Outputs

- `cloud_run_service_url` (null until `deploy_service=true`)
- Artifact Registry repository
- Runtime, Cloud Tasks callback and Scheduler service-account emails
- Cloud Tasks queue name
- Daily Scheduler job name (null until `enable_daily_scheduler=true`)

## Safety and operating limits

- Cloud Run scales to zero and defaults to one maximum instance. FFmpeg currently runs in the Cloud Run task handler; move it to a dedicated worker before increasing concurrency.
- One five-second Wan 2.2 480p generated scene is budget-reserved per Short. Configure provider spend caps and GCP budget alerts.
- Terraform maps environment names to existing Secret Manager secret IDs; it does not create secret payloads.
- Cloud Run remains private. The optional `api_invoker_member` grants one Google principal access; do not grant `allUsers`.
- Keep `terraform.tfvars`, state, plan files and credentials out of Git. GCS state bucket should remain private and versioned.
- Destroying this stack does not delete Neon data, R2 objects, GCS state or Secret Manager secret payloads.
- INR 1,000/month is a target, not a guarantee for all live workloads, retry patterns or hosting fees.
