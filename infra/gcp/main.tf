locals {
  required_apis = toset([
    "run.googleapis.com",
    "cloudtasks.googleapis.com",
    "cloudscheduler.googleapis.com",
    "artifactregistry.googleapis.com",
    "cloudbuild.googleapis.com",
    "secretmanager.googleapis.com",
    "aiplatform.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
  ])

  base_secret_names = toset([
    "DATABASE_URL",
    "API_BEARER_TOKEN",
  ])

  live_secret_names = toset([
    "REPLICATE_API_TOKEN",
    "OBJECT_STORAGE_ACCESS_KEY",
    "OBJECT_STORAGE_SECRET_KEY",
  ])

  publishing_secret_names = toset([
    "META_IG_USER_ID",
    "META_ACCESS_TOKEN",
    "YOUTUBE_CLIENT_ID",
    "YOUTUBE_CLIENT_SECRET",
    "YOUTUBE_REFRESH_TOKEN",
  ])
}

resource "google_project_service" "apis" {
  for_each           = local.required_apis
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

data "google_project" "current" {
  project_id = var.project_id
}

resource "google_service_account" "runtime" {
  account_id   = "influencer-os-runtime"
  display_name = "InfluencerOS Cloud Run runtime"
  depends_on   = [google_project_service.apis]
}

resource "google_service_account" "task_callback" {
  account_id   = "influencer-os-task"
  display_name = "InfluencerOS Cloud Tasks callback identity"
  depends_on   = [google_project_service.apis]
}

resource "google_service_account" "scheduler" {
  account_id   = "influencer-os-scheduler"
  display_name = "InfluencerOS Cloud Scheduler identity"
  depends_on   = [google_project_service.apis]
}

resource "google_artifact_registry_repository" "app" {
  location      = var.region
  repository_id = "influencer-os"
  description   = "InfluencerOS API container images"
  format        = "DOCKER"
  depends_on    = [google_project_service.apis]
}

resource "google_cloud_tasks_queue" "pipeline" {
  name     = "influencer-os-pipeline"
  location = var.region

  rate_limits {
    max_concurrent_dispatches = 2
    max_dispatches_per_second = 0.2
  }

  retry_config {
    max_attempts       = 20
    min_backoff        = "10s"
    max_backoff        = "300s"
    max_doublings      = 4
    max_retry_duration = "3600s"
  }

  depends_on = [google_project_service.apis]
}

data "google_secret_manager_secret" "runtime" {
  for_each  = var.secret_env_bindings
  project   = var.project_id
  secret_id = each.value
}

resource "google_secret_manager_secret_iam_member" "runtime_accessor" {
  for_each  = data.google_secret_manager_secret.runtime
  project   = var.project_id
  secret_id = each.value.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.runtime.email}"
}

resource "google_project_iam_member" "runtime_vertex" {
  count   = var.enable_live_automation ? 1 : 0
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.runtime.email}"
}

resource "google_project_iam_member" "runtime_tasks" {
  count   = var.enable_live_automation ? 1 : 0
  project = var.project_id
  role    = "roles/cloudtasks.enqueuer"
  member  = "serviceAccount:${google_service_account.runtime.email}"
}

resource "google_service_account_iam_member" "runtime_can_sign_task" {
  count              = var.enable_live_automation ? 1 : 0
  service_account_id = google_service_account.task_callback.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.runtime.email}"
}

resource "google_service_account_iam_member" "tasks_agent_can_sign" {
  count              = var.enable_live_automation ? 1 : 0
  service_account_id = google_service_account.task_callback.name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = "serviceAccount:service-${data.google_project.current.number}@gcp-sa-cloudtasks.iam.gserviceaccount.com"
}

resource "google_service_account_iam_member" "scheduler_agent_can_sign" {
  count              = var.enable_live_automation ? 1 : 0
  service_account_id = google_service_account.scheduler.name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = "serviceAccount:service-${data.google_project.current.number}@gcp-sa-cloudscheduler.iam.gserviceaccount.com"
}

resource "google_cloud_run_v2_service" "api" {
  count    = var.deploy_api ? 1 : 0
  name     = var.service_name
  location = var.region
  ingress  = "INGRESS_TRAFFIC_ALL"

  template {
    service_account                  = google_service_account.runtime.email
    timeout                          = "900s"
    max_instance_request_concurrency = 1

    scaling {
      min_instance_count = 0
      max_instance_count = var.cloud_run_max_instances
    }

    containers {
      image = var.image_uri

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = var.cloud_run_cpu
          memory = var.cloud_run_memory
        }
      }

      env {
        name  = "APP_ENV"
        value = "production"
      }
      env {
        name  = "PORT"
        value = "8080"
      }
      env {
        name  = "MONTHLY_BUDGET_INR"
        value = "1000"
      }
      env {
        name  = "ESTIMATED_INR_PER_GENERATED_SECOND"
        value = "1.25"
      }
      env {
        name  = "PUBLISH_ENABLED"
        value = tostring(var.enable_public_publishing)
      }
      env {
        name  = "DRY_RUN"
        value = tostring(!var.enable_public_publishing)
      }
      env {
        name  = "YOUTUBE_PRIVACY_STATUS"
        value = var.youtube_privacy_status
      }

      env {
        name  = "LLM_PROVIDER"
        value = var.enable_live_automation ? "vertex" : "stub"
      }
      env {
        name  = "VERTEX_PROJECT"
        value = var.project_id
      }
      env {
        name  = "VERTEX_LOCATION"
        value = "global"
      }
      env {
        name  = "VERTEX_TEXT_MODEL"
        value = "gemini-3.8-flash"
      }
      env {
        name  = "TTS_PROVIDER"
        value = var.enable_live_automation ? "vertex" : "stub"
      }
      env {
        name  = "TTS_MODEL"
        value = "gemini-3.8-flash-lite-tts"
      }
      env {
        name  = "TTS_VOICE"
        value = "Zephyr"
      }

      env {
        name  = "VIDEO_PROVIDER"
        value = var.enable_live_automation ? "replicate" : "stub"
      }
      env {
        name  = "REPLICATE_MODEL"
        value = "wan-video/wan-2.2-i2v-fast"
      }
      env {
        name  = "REPLICATE_RESOLUTION"
        value = "480p"
      }

      env {
        name  = "OBJECT_STORAGE_ENDPOINT"
        value = var.r2_endpoint
      }
      env {
        name  = "OBJECT_STORAGE_BUCKET"
        value = var.r2_bucket
      }
      env {
        name  = "OBJECT_STORAGE_PREFIX"
        value = "aanya"
      }
      env {
        name  = "OBJECT_STORAGE_REGION"
        value = "auto"
      }
      env {
        name  = "AANYA_REFERENCE_OBJECT_URI"
        value = var.aanya_reference_object_uri
      }

      env {
        name  = "CLOUD_TASKS_ENABLED"
        value = tostring(var.enable_live_automation)
      }
      env {
        name  = "CLOUD_TASKS_PROJECT"
        value = var.project_id
      }
      env {
        name  = "CLOUD_TASKS_LOCATION"
        value = var.region
      }
      env {
        name  = "CLOUD_TASKS_QUEUE"
        value = google_cloud_tasks_queue.pipeline.name
      }
      env {
        name  = "CLOUD_TASKS_BASE_URL"
        value = var.service_base_url
      }
      env {
        name  = "CLOUD_TASKS_AUDIENCE"
        value = var.service_base_url
      }
      env {
        name  = "CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL"
        value = google_service_account.task_callback.email
      }

      env {
        name  = "CLOUD_SCHEDULER_ENABLED"
        value = tostring(var.enable_live_automation)
      }
      env {
        name  = "CLOUD_SCHEDULER_SERVICE_ACCOUNT_EMAIL"
        value = google_service_account.scheduler.email
      }
      env {
        name  = "CLOUD_SCHEDULER_AUDIENCE"
        value = var.service_base_url
      }

      env {
        name  = "META_GRAPH_API_VERSION"
        value = "v27.0"
      }

      dynamic "env" {
        for_each = var.secret_env_bindings
        content {
          name = env.key

          value_source {
            secret_key_ref {
              secret  = env.value
              version = "latest"
            }
          }
        }
      }
    }
  }

  lifecycle {
    precondition {
      condition = (
        length(trimspace(var.image_uri)) > 0 &&
        contains(keys(var.secret_env_bindings), "API_BEARER_TOKEN") &&
        contains(keys(var.secret_env_bindings), "DATABASE_URL")
      )
      error_message = "API deployment requires a pushed image plus API_BEARER_TOKEN and DATABASE_URL Secret Manager bindings."
    }

    precondition {
      condition = (
        !var.enable_live_automation || (
          length(trimspace(var.service_base_url)) > 0 &&
          startswith(var.aanya_reference_object_uri, "s3://") &&
          length(trimspace(var.r2_endpoint)) > 0 &&
          alltrue([for key in local.live_secret_names : contains(keys(var.secret_env_bindings), key)])
        )
      )
      error_message = "Live automation requires the Cloud Run URL, Aanya R2 reference URI, R2 endpoint, Replicate token and R2 access/secret keys."
    }

    precondition {
      condition = (
        !var.enable_public_publishing || (
          var.enable_live_automation &&
          !var.enable_public_publishing == false &&
          alltrue([for key in local.publishing_secret_names : contains(keys(var.secret_env_bindings), key)])
        )
      )
      error_message = "Public publishing requires live automation and Meta + YouTube publisher credentials in Secret Manager."
    }
  }

  depends_on = [
    google_project_service.apis,
    google_secret_manager_secret_iam_member.runtime_accessor,
    google_project_iam_member.runtime_vertex,
    google_project_iam_member.runtime_tasks,
    google_service_account_iam_member.runtime_can_sign_task,
    google_service_account_iam_member.tasks_agent_can_sign,
    google_service_account_iam_member.scheduler_agent_can_sign,
  ]
}

resource "google_cloud_run_v2_service_iam_member" "task_invoker" {
  count    = var.deploy_api ? 1 : 0
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.api[0].name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.task_callback.email}"
}

resource "google_cloud_run_v2_service_iam_member" "scheduler_invoker" {
  count    = var.enable_live_automation ? 1 : 0
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.api[0].name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.scheduler.email}"
}

resource "google_cloud_scheduler_job" "daily" {
  count            = var.enable_live_automation ? 1 : 0
  name             = "influencer-os-daily-content"
  description      = "Start Aanya's daily idea, script and video generation pipeline."
  region           = var.region
  schedule         = var.scheduler_cron
  time_zone        = "Asia/Kolkata"
  attempt_deadline = "600s"

  http_target {
    http_method = "POST"
    uri         = "${google_cloud_run_v2_service.api[0].uri}/internal/scheduler/daily-content"

    oidc_token {
      service_account_email = google_service_account.scheduler.email
      audience              = var.service_base_url
    }
  }

  depends_on = [google_cloud_run_v2_service_iam_member.scheduler_invoker]
}
