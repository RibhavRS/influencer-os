variable "project_id" {
  description = "Existing Google Cloud project ID. Billing must already be enabled."
  type        = string
}

variable "region" {
  description = "Google Cloud region for Cloud Run, Cloud Tasks and Cloud Scheduler."
  type        = string
  default     = "asia-south1"
}

variable "service_name" {
  type    = string
  default = "influencer-os-api"
}

variable "image_uri" {
  description = "Immutable Artifact Registry image URI. Required only when deploy_service=true."
  type        = string
  default     = ""
  validation {
    condition     = var.image_uri == "" || can(regex("^.+-docker\\.pkg\\.dev/.+/.+:.+$", var.image_uri))
    error_message = "image_uri must be an Artifact Registry Docker image URI with a tag."
  }
}

variable "deploy_service" {
  description = "Create the Cloud Run service after the image has been built and pushed."
  type        = bool
  default     = false
}

variable "service_base_url" {
  description = "Cloud Run URL from output. Required when enabling live automation so Cloud Tasks and Scheduler can use OIDC."
  type        = string
  default     = ""
}

variable "enable_live_automation" {
  description = "Opt in to Vertex, Replicate, Cloud Tasks and the daily Cloud Scheduler job. Requires deploy_service and a second Terraform apply."
  type        = bool
  default     = false
}

variable "enable_public_publishing" {
  description = "Opt in to automatic Instagram and YouTube publishing. Keep false until live end-to-end tests pass."
  type        = bool
  default     = false
}

variable "youtube_privacy_status" {
  description = "Privacy for automatically published YouTube Shorts. Prefer unlisted during a controlled test."
  type        = string
  default     = "public"
  validation {
    condition     = contains(["public", "unlisted", "private"], var.youtube_privacy_status)
    error_message = "youtube_privacy_status must be public, unlisted or private."
  }
}

variable "r2_endpoint" {
  description = "Cloudflare R2 S3-compatible endpoint URL."
  type        = string
  default     = ""
}

variable "r2_bucket" {
  type    = string
  default = "influenceros"
}

variable "aanya_reference_object_uri" {
  description = "Private R2 URI of Aanya's approved master reference portrait."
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
  type    = number
  default = 1
}

variable "cloud_run_cpu" {
  type    = string
  default = "1"
}

variable "cloud_run_memory" {
  type    = string
  default = "2Gi"
}

variable "enable_public_publishing" {
  description = "Enable public Instagram and YouTube publishing only after all production gates pass."
  type        = bool
  default     = false
}
