# Google Cloud deployment — cloud-only staged rollout

All production services run in Google Cloud and Cloudflare R2. Cloud Build handles container builds in the cloud; Cloud Run, Cloud Tasks and Cloud Scheduler handle runtime work. No local workstation is part of the production pipeline.

The rollout has six steps. Each step is separately controlled so the first deployment cannot accidentally generate paid video or publish to social accounts.

## Prerequisites

- A GCP project with billing enabled and a low monthly budget alert.
- Cloud Shell or another approved cloud-hosted Terraform runner.
- Terraform 1.6 or later and Google Cloud Application Default Credentials.
- A private Neon PostgreSQL database.
- A private Cloudflare R2 bucket.
- The private GitHub repository connected to Cloud Build.
- Secret Manager secret IDs. Enter the secret values in Google Cloud Secret Manager, never in GitHub or Terraform files.

## Step 0 — create remote Terraform state

Create a dedicated private Cloud Storage bucket for Terraform state using Google Cloud Console. Enable object versioning and restrict access to the deployment administrators.

In Cloud Shell, initialize the GCS backend with that bucket:

    cd infra/gcp
    terraform init -backend-config="bucket=YOUR_TERRAFORM_STATE_BUCKET" -backend-config="prefix=influencer-os/gcp"

The backend configuration lives in backend.tf. The state bucket must exist before terraform init.

## Step 1 — bootstrap cloud resources only

Create a non-secret terraform.tfvars in Cloud Shell:

    project_id = "YOUR_GCP_PROJECT_ID"
    region = "asia-south1"
    deploy_service = false
    enable_live_automation = false
    enable_daily_scheduler = false
    enable_public_publishing = false

Then run:

    terraform fmt -check -recursive
    terraform validate
    terraform plan -out=tfplan
    terraform apply tfplan

This step enables Google APIs and creates Artifact Registry, Cloud Tasks queue and the runtime/task/scheduler service accounts. It does not deploy the API, activate the daily scheduler, generate content or publish anything.

## Step 2 — configure cloud container build

Create a Cloud Build trigger from the GitHub repository:
1. In Google Cloud Console, connect RibhavRS/influencer-os to Cloud Build.
2. Create a trigger for the main branch.
3. Set the build configuration file to cloudbuild.yaml in the repository root.
4. Grant the trigger's build service account roles/artifactregistry.writer on the project or the influencer-os Artifact Registry repository.
5. Run the trigger and confirm that the image is pushed successfully.

The output image URI has this form:

    asia-south1-docker.pkg.dev/YOUR_GCP_PROJECT_ID/influencer-os/influencer-os:COMMIT_SHA

Cloud Build runs in Google Cloud; a local Docker daemon is not needed.

## Step 3 — deploy the API in stub mode

Create these Secret Manager secrets and add versions:
- influencer-os-database-url: Neon PostgreSQL connection string.
- influencer-os-api-bearer-token: long random token of at least 32 characters.

Update terraform.tfvars with:

    deploy_service = true
    image_uri = "asia-south1-docker.pkg.dev/YOUR_GCP_PROJECT_ID/influencer-os/influencer-os:COMMIT_SHA"

    secret_env_bindings = {
      DATABASE_URL = "influencer-os-database-url"
      API_BEARER_TOKEN = "influencer-os-api-bearer-token"
    }

Keep enable_live_automation=false, enable_daily_scheduler=false and enable_public_publishing=false. Review the Terraform plan and apply it. The API deploys in staging mode with stub providers and no recurring schedule.

Save the output cloud_run_service_url.

## Step 4 — enable live generation and Cloud Tasks

Before enabling live automation:
- Upload Aanya's approved master portrait to private R2.
- Create Secret Manager secrets with versions for REPLICATE_API_TOKEN, OBJECT_STORAGE_ACCESS_KEY and OBJECT_STORAGE_SECRET_KEY.
- Set a provider-side hard spending limit for Replicate.
- Keep the generated-scene reserve at five seconds and 480p.

Update terraform.tfvars:

    service_base_url = "CLOUD_RUN_SERVICE_URL_FROM_STEP_3"
    enable_live_automation = true
    enable_daily_scheduler = false
    enable_public_publishing = false
    r2_endpoint = "https://YOUR_ACCOUNT_ID.r2.cloudflarestorage.com"
    r2_bucket = "influenceros"
    aanya_reference_object_uri = "s3://influenceros/aanya/references/aanya-master.jpg"

    secret_env_bindings = {
      DATABASE_URL = "influencer-os-database-url"
      API_BEARER_TOKEN = "influencer-os-api-bearer-token"
      REPLICATE_API_TOKEN = "influencer-os-replicate-token"
      OBJECT_STORAGE_ACCESS_KEY = "influencer-os-r2-access-key"
      OBJECT_STORAGE_SECRET_KEY = "influencer-os-r2-secret-key"
    }

Review the plan and apply it. This switches script/video/voiceover/render integrations to their configured providers and enables authenticated Cloud Tasks callbacks. The recurring scheduler and social publishing remain off. Run controlled cloud tests for idea/script creation, generation, voiceover, caption burn-in, music rights and QC.

## Step 5 — enable the daily production schedule

Only after the manual cloud pipeline passes end-to-end, set:

    enable_daily_scheduler = true

The scheduler starts the daily Aanya idea/script/video workflow at 9:00 AM Asia/Kolkata. The public-publishing flag remains false, so the system will create content but will not post it.

## Step 6 — enable automatic social publishing

Only after a controlled publishing test and confirmation of each platform's disclosure:
- Create Secret Manager secrets with versions for META_IG_USER_ID, META_ACCESS_TOKEN, YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET and YOUTUBE_REFRESH_TOKEN.
- Add their secret IDs to secret_env_bindings.
- Set enable_public_publishing=true.
- Keep youtube_privacy_status=unlisted for the initial controlled YouTube test. Change it to public only after verification.

The first Instagram publishing test will create a real Reel on the connected account; Instagram does not offer an unlisted Reels visibility mode through this API. Treat that first test as a live post and use a controlled test asset.

## Outputs

- cloud_run_service_url
- Artifact Registry repository ID
- Runtime, Cloud Tasks callback and Scheduler service account emails
- Cloud Tasks queue name
- Daily Scheduler job name (null until enable_daily_scheduler=true)

## Cost and safety

- Cloud Run scales to zero and the maximum instance count defaults to one.
- The current render API performs FFmpeg work in the API container. Move it to a dedicated Cloud Run Job/worker before increasing concurrency or throughput.
- Wan 2.2 I2V Fast is pinned to one five-second 480p generated scene per Short. Set provider-side spend caps and GCP billing alerts; application estimates are not a billing guarantee.
- The application uses original procedural music by default. Catalogue music requires a verified licence covering Instagram, YouTube and commercial use.
- Public publishing is a separate explicit switch and is false by default.
- Terraform does not delete Neon data, R2 objects or Secret Manager payloads when the stack is destroyed.
- Review IAM and billing before every apply.
