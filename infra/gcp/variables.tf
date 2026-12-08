variable "project_id" {
  type = string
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
  description = "Immutable Artifact Registry image URI already pushed by Cloud Build."
  type        = string
  default     = ""
}
variable "deploy_api" {
  description = "Create the Cloud Run API after the container image has been built and pushed."
  type        = bool
  default     = false
}
variable "service_base_url" {
  description = "Cloud Run service URL. Populate from the first apply output before enabling live automation."
  type        = string
  default     = ""
}
variable "enable_live_automation" {
  description = "Enable Vertex/Replicate providers plus Cloud Tasks and Cloud Scheduler after the first deployment."
  type        = bool
  default     = false
}
variable "r2_endpoint" {
  type    = string
  default = ""
}
variable "r2_bucket" {
  type    = string
  default = "influenceros"
}
variable "aanya_reference_object_uri" {
  type    = string
  default = ""
}
variable "secret_env_bindings" {
  description = "Map of Cloud Run env var names to existing Secret Manager secret IDs."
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
