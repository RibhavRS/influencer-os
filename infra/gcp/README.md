# Google Cloud deployment — cloud-only, staged rollout

This Terraform module provisions the Google Cloud side of InfluencerOS. All recurring work runs in Cloud Run, Cloud Tasks and Cloud Scheduler. Do not use a local PC for builds, rendering, tests or production orchestration.

The deployment has four controlled stages. Do not skip the validation between them.

## Prerequisites

- GCP project with billing enabled and a low monthly budget alert.
- Cloud Shell (or another approved cloud-hosted Terraform runner) with Terraform >= 1.6 and Application Default Credentials.
- A private Neon PostgreSQL database.
- A private Cloudflare R2 bucket.
- Secret Manager secret IDs (secret payloads are entered in Google Cloud Secret Manager, never in GitHub or Terraform files).
- Aanya's approved master portrait stored in private R2.
- GitHub repository connected to Cloud Build.

## Stage 0 — bootstrap cloud resources

Create a non-secret \`terraform.tfvars\` in Cloud Shell:

\`\`\`hcl
project_id = "YOUR_GCP_PROJECT_ID"
region = "asia-south1"
deploy_service = false
enable_live_automation = false
enable_public_publishing = false
r2_endpoint = "https://YOUR_ACCOUNT_ID.r2.cloudflarestorage.com"
r2_bucket = "influenceros"
\`\`\`

Then run from Cloud Shell:

\`\`\`bash
cd infra/gcp
terraform init
terraform fmt -check -recursive
terraform validate
terraform plan -out=tfplan
terraform apply tfplan
\`\`\`

This stage enables the required Google APIs and creates Artifact Registry, the Cloud Tasks queue, and the runtime/task/scheduler service accounts. It does not deploy the API or create the daily Scheduler job.

## Build the container in the cloud

Create a Cloud Build trigger from the GitHub repository:
1. In Google Cloud Console, connect the private \`RibhavRS/influencer-os\` repository to Cloud Build.
2. Create a trigger for branch \`main\`.
3. Set the build configuration file to \`cloudbuild.yaml\` at the repository root.
4. Grant that trigger's build service account \`roles/artifactregistry.writer\` on the project or the \`influencer-os\` Artifact Registry repository.
5. Run the trigger. Cloud Build builds the Docker image and pushes a commit-tagged image into Artifact Registry.

The image URI format is:

\`\`\`text
asia-south1-docker.pkg.dev/YOUR_GCP_PROJECT_ID/influencer-os/influencer-os:COMMIT_SHA
\`\`\`

This is a cloud build; no Docker daemon on your PC is required.

## Stage 1 — deploy the API in stub mode

Create these Secret Manager secrets and add versions:
- \`influencer-os-database-url\` — Neon PostgreSQL connection string.
- \`influencer-os-api-bearer-token\` — long random token (at least 32 characters).

Update Cloud Shell's untracked \`terraform.tfvars\`:

\`\`\`hcl
deploy_service = true
image_uri = "asia-south1-docker.pkg.dev/YOUR_GCP_PROJECT_ID/influencer-os/influencer-os:COMMIT_SHA"

secret_env_bindings = {
  DATABASE_URL     = "influencer-os-database-url"
  API_BEARER_TOKEN = "influencer-os-api-bearer-token"
}
\`\`\`

Keep \`enable_live_automation=false\` and \`enable_public_publishing=false\`. Run plan, inspect the diff, then apply. The API deploys with stub providers and no daily schedule.

Save the Terraform output \`cloud_run_service_url\`.

## Stage 2 — enable live generation and daily orchestration

Before this stage:
- Upload Aanya's approved portrait to private R2.
- Create Secret Manager secrets with versions for the Replicate API token, R2 access key and R2 secret key.
- Set a Replicate provider-side spending cap. The app's budget guard is an estimate, not a billing guarantee.

Update \`terraform.tfvars\`:

\`\`\`hcl
service_base_url = "CLOUD_RUN_SERVICE_URL_FROM_STAGE_1"
enable_live_automation = true
aanya_reference_object_uri = "s3://influenceros/aanya/references/aanya-master.jpg"

secret_env_bindings = {
  DATABASE_URL              = "influencer-os-database-url"
  API_BEARER_TOKEN          = "influencer-os-api-bearer-token"
  REPLICATE_API_TOKEN       = "influencer-os-replicate-token"
  OBJECT_STORAGE_ACCESS_KEY = "influencer-os-r2-access-key"
  OBJECT_STORAGE_SECRET_KEY = "influencer-os-r2-secret-key"
}
\`\`\`

Run Terraform plan, review the change, then apply. This stage switches from stubs to Vertex/Replicate, enables Cloud Tasks and creates the 9 AM Asia/Kolkata Cloud Scheduler job. Publishing remains disabled.

## Stage 3 — enable social publishing after a controlled test

Do not enable this until:
- A real generated clip is stored in R2.
- Vertex Zephyr voiceover and SRT captions are stored.
- A valid cross-platform music licence record passes the render gate.
- Final MP4 has visible burned-in captions and passes FFprobe QC.
- Instagram test Reel and YouTube test Short succeed with their AI/synthetic-media disclosures.
- You have verified both platform post URLs and the retry/reconciliation behaviour.

Create Secret Manager secrets with versions for:
- \`META_IG_USER_ID\`
- \`META_ACCESS_TOKEN\`
- \`YOUTUBE_CLIENT_ID\`
- \`YOUTUBE_CLIENT_SECRET\`
- \`YOUTUBE_REFRESH_TOKEN\`

Then set \`enable_public_publishing=true\` in \`terraform.tfvars\`. The default YouTube privacy remains \`unlisted\` for controlled tests. Change it to \`public\` only after you have verified the controlled flow.

## Outputs

- \`cloud_run_service_url\`
- Artifact Registry repository
- Runtime, Cloud Tasks callback and Scheduler service account emails
- Cloud Tasks queue name
- Daily Scheduler job name (null until Stage 2)

## Safety and operating limits

- Cloud Run scales to zero and max instances default to 1. The render API currently performs FFmpeg work inside the API container; move this to a dedicated worker before increasing concurrency.
- One five-second Wan 2.2 480p scene is reserved per Short. Provider-side hard caps and budget alerts are required.
- Terraform references Secret Manager secret IDs; it does not create secret payloads.
- Destroying this stack does not delete Neon data, R2 objects or Secret Manager secrets.
- Public publishing remains false by default and is a separate, explicit Terraform variable.
- Review GCP IAM and billing before every apply.
