variable "project_id" {
  description = "Existing Google Cloud project ID. Billing must already be enabled."
  type        = string
}

variable "region" {
  description = "Region for Cloud Run, Cloud Tasks, Cloud Scheduler and Artifact Registry."
  type        = string
  default     = "asia-south1"
}

variable "service_name" {
  type    = string
  default = "influencer-os-api"
}

variable "image_uri" {
  description = "Immutable Artifact Registry image URI. Required when deploy_service=true."
  type        = string
  default     = ""
  validation {
    condition     = !var.deploy_service || can(regex("^.+-docker\\.pkg\\.dev/.+/.+:.+$", var.image_uri))
    error_message = "When deploy_service=true, image_uri must be an Artifact Registry Docker image URI with a tag."
  }
}

variable "deploy_service" {
  description = "Create/update the Cloud Run API after the container image has been built and pushed."
  type        = bool
  default     = false
}

variable "service_base_url" {
  description = "Cloud Run service URL from the previous apply. Required when enabling live automation."
  type        = string
  default     = ""
}

variable "api_invoker_member" {
  description = "Optional Cloud Run invoker principal for manual smoke tests, e.g. user:you@example.com. Leave blank to keep the API private to service identities."
  type        = string
  default     = ""
}

variable "scheduler_test_impersonator_member" {
  description = "Optional principal allowed to impersonate the Scheduler service account for a one-off cloud smoke test, e.g. user:you@example.com. Remove after testing."
  type        = string
  default     = ""
}

variable "enable_live_automation" {
  description = "Enable Replicate/Vertex providers, Cloud Tasks and the authenticated Scheduler callback. The recurring daily job is controlled separately."
  type        = bool
  default     = false
  validation {
    condition     = !var.enable_live_automation || var.deploy_service
    error_message = "deploy_service must be true before enabling live automation."
  }
}

variable "enable_daily_scheduler" {
  description = "Create the recurring Asia/Kolkata Cloud Scheduler job after live provider tests pass."
  type        = bool
  default     = false
}

variable "enable_public_publishing" {
  description = "Enable automatic Instagram and YouTube publishing only after all external E2E gates pass."
  type        = bool
  default     = false
  validation {
    condition     = !var.enable_public_publishing || var.enable_live_automation
    error_message = "Live automation must be enabled before public publishing."
  }
}

variable "youtube_privacy_status" {
  description = "YouTube privacy for automated Shorts. Use unlisted for controlled publishing tests."
  type        = string
  default     = "unlisted"
  validation {
    condition     = contains(["public", "unlisted", "private"], var.youtube_privacy_status)
    error_message = "youtube_privacy_status must be public, unlisted or private."
  }
}

variable "r2_endpoint" {
  description = "Cloudflare R2 S3-compatible endpoint."
  type        = string
  default     = ""
}

variable "r2_bucket" {
  type    = string
  default = "influenceros"
}

variable "aanya_reference_object_uri" {
  description = "Private R2 URI of Aanya's approved reference portrait."
  type        = string
  default     = ""
}

variable "secret_env_bindings" {
  description = "Map of Cloud Run environment variable names to existing Secret Manager secret IDs."
  type        = map(string)
  default     = {}

  validation {
    condition = !var.deploy_service || alltrue([
      contains(keys(var.secret_env_bindings), "DATABASE_URL"),
      contains(keys(var.secret_env_bindings), "API_BEARER_TOKEN"),
    ])
    error_message = "When deploy_service=true, secret_env_bindings must include DATABASE_URL and API_BEARER_TOKEN."
  }

  validation {
    condition = !var.enable_live_automation || alltrue([
      contains(keys(var.secret_env_bindings), "REPLICATE_API_TOKEN"),
      contains(keys(var.secret_env_bindings), "OBJECT_STORAGE_ACCESS_KEY"),
      contains(keys(var.secret_env_bindings), "OBJECT_STORAGE_SECRET_KEY"),
    ])
    error_message = "Live automation requires REPLICATE_API_TOKEN and both R2 access-key secrets."
  }

  validation {
    condition = !var.enable_public_publishing || alltrue([
      contains(keys(var.secret_env_bindings), "META_IG_USER_ID"),
      contains(keys(var.secret_env_bindings), "META_ACCESS_TOKEN"),
      contains(keys(var.secret_env_bindings), "YOUTUBE_CLIENT_ID"),
      contains(keys(var.secret_env_bindings), "YOUTUBE_CLIENT_SECRET"),
      contains(keys(var.secret_env_bindings), "YOUTUBE_REFRESH_TOKEN"),
    ])
    error_message = "Public publishing requires Meta Instagram and YouTube OAuth secrets."
  }
}

variable "scheduler_cron" {
  description = "Cron schedule interpreted in Asia/Kolkata."
  type        = string
  default     = "0 9 * * *"
}

variable "cloud_run_max_instances" {
  description = "Hard cap on concurrent Cloud Run instances."
  type        = number
  default     = 1
}

variable "cloud_run_cpu" {
  type    = string
  default = "1"
}

variable "cloud_run_memory" {
  type    = string
  default = "2Gi"
}
