output "cloud_run_service_url" {
  description = "HTTPS URL of the deployed InfluencerOS API."
  value       = try(google_cloud_run_v2_service.api[0].uri, null)
}

output "artifact_registry_repository" {
  description = "Artifact Registry repository for API images."
  value       = google_artifact_registry_repository.app.id
}

output "runtime_service_account_email" {
  description = "Cloud Run runtime service account."
  value       = google_service_account.runtime.email
}

output "task_callback_service_account_email" {
  description = "OIDC identity used by Cloud Tasks callbacks."
  value       = google_service_account.task_callback.email
}

output "scheduler_service_account_email" {
  description = "OIDC identity used by Cloud Scheduler."
  value       = google_service_account.scheduler.email
}

output "cloud_tasks_queue_name" {
  description = "Fully qualified Cloud Tasks queue."
  value       = google_cloud_tasks_queue.pipeline.name
}

output "daily_scheduler_job_name" {
  description = "Cloud Scheduler job name; null while orchestration is disabled."
  value       = try(google_cloud_scheduler_job.daily[0].name, null)
}

output "artifact_registry_docker_url" {
  description = "Docker repository URL used by Cloud Build."
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.app.repository_id}"
}
