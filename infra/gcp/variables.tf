variable "project_id" {
  description = "Existing Google Cloud project to host the API and managed orchestration."
  type        = string
}

variable "region" {
  type    = string
  default = "asia-south1"
}

variable "service_name" {
  type    = string
  default = "influencer-os-api"
}

variable "image_uri" {
  description = "Container image already pushed to Artifact Registry. Required when deploy_api=true."
  type        = string
  default     = ""
}

variable "deploy_api" {
  description = "Create the Cloud Run API service after the container image and required secrets exist."
  type        = bool
  default     = false
}

variable "service_base_url" {
  description = "Cloud Run service URL output from the previous apply. Required to enable Cloud Tasks and Scheduler."
  type        = string
  default     = ""
}

variable "enable_live_automation" {
  description = "Enable Vertex, Replicate, Cloud Tasks and the Asia/Kolkata daily Cloud Scheduler job."
  type        = bool
  default     = false
}

variable "enable_public_publishing" {
  description = "Enable the Instagram + YouTube publishing stage. Keep false until real cloud end-to-end tests pass."
  type        = bool
  default     = false
}

variable "youtube_privacy_status" {
  description = "YouTube privacy for upload testing; prefer unlisted until the live flow is verified."
  type        = string
  default     = "unlisted"

  validation {
    condition     = contains(["private", "unlisted", "public"], var.youtube_privacy_status)
    error_message = "youtube_privacy_status must be private, unlisted or public."
  }
}

variable "r2_endpoint" {
  description = "Cloudflare R2 S3-compatible endpoint, e.g. https://<account-id>.r2.cloudflarestorage.com."
  type        = string
  default     = ""
}

variable "r2_bucket" {
  type    = string
  default = "influenceros"
}

variable "aanya_reference_object_uri" {
  description = "Approved master portrait URI in private R2, e.g. s3://influenceros/aanya/references/aanya-master.jpg."
  type        = string
  default     = ""
}

variable "secret_env_bindings" {
  description = "Map of Cloud Run environment variable names to existing Secret Manager secret IDs. Secret versions must exist before deploy_api=true."
  type        = map(string)
  default     = {}
}

variable "scheduler_cron" {
  type    = string
  default = "0 9 * * *"
}

variable "cloud_run_max_instances" {
  type    = number
  default = 1
}

variable "cloud_run_cpu" {
  type    = string
  default = "2"
}

variable "cloud_run_memory" {
  type    = string
  default = "2Gi"
}

resource "terraform_data" "deployment_guardrails" {
  input = {
    deploy_service           = var.deploy_service
    enable_live_automation   = var.enable_live_automation
    enable_public_publishing = var.enable_public_publishing
  }

  lifecycle {
    precondition {
      condition = !var.enable_live_automation || (
        var.deploy_service &&
        length(trimspace(var.service_base_url)) > 0 &&
        startswith(var.aanya_reference_object_uri, "s3://") &&
        contains(keys(var.secret_env_bindings), "REPLICATE_API_TOKEN") &&
        contains(keys(var.secret_env_bindings), "OBJECT_STORAGE_ACCESS_KEY") &&
        contains(keys(var.secret_env_bindings), "OBJECT_STORAGE_SECRET_KEY")
      )
      error_message = "Live automation requires a deployed service URL, Aanya's private R2 reference URI and Replicate/R2 secrets."
    }
    precondition {
      condition = !var.enable_public_publishing || (
        var.enable_live_automation &&
        contains(keys(var.secret_env_bindings), "META_IG_USER_ID") &&
        contains(keys(var.secret_env_bindings), "META_ACCESS_TOKEN") &&
        contains(keys(var.secret_env_bindings), "YOUTUBE_CLIENT_ID") &&
        contains(keys(var.secret_env_bindings), "YOUTUBE_CLIENT_SECRET") &&
        contains(keys(var.secret_env_bindings), "YOUTUBE_REFRESH_TOKEN")
      )
      error_message = "Public publishing requires live automation and both Meta and YouTube credential sets."
    }
  }
}
