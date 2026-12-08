"""Google Cloud Tasks dispatcher for durable asynchronous video polling."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from google.cloud import tasks_v2
from google.protobuf import timestamp_pb2

from app.config import settings


class CloudTasksNotConfigured(RuntimeError):
    pass


class CloudTaskDispatcher:
    def __init__(self, client: Any | None = None):
        required = (
            settings.cloud_tasks_project,
            settings.cloud_tasks_location,
            settings.cloud_tasks_queue,
            settings.cloud_tasks_base_url,
            settings.cloud_tasks_service_account_email,
        )
        if not all(required):
            raise CloudTasksNotConfigured("Cloud Tasks is not fully configured.")
        self.client = client or tasks_v2.CloudTasksClient()
        self.project = settings.cloud_tasks_project
        self.location = settings.cloud_tasks_location
        self.queue = settings.cloud_tasks_queue
        self.base_url = settings.cloud_tasks_base_url.rstrip("/")
        self.service_account_email = settings.cloud_tasks_service_account_email
        self.audience = settings.cloud_tasks_audience or self.base_url

    def enqueue_video_poll(
        self,
        job_id: str,
        attempt: int,
        delay_seconds: int = 20,
    ) -> dict[str, Any]:
        if attempt < 1 or attempt > settings.cloud_tasks_max_video_poll_attempts:
            raise ValueError("Video poll attempt is outside the configured retry limit.")
        if delay_seconds < 1 or delay_seconds > 3600:
            raise ValueError("Cloud Task delay must be between 1 and 3600 seconds.")

        parent = self.client.queue_path(self.project, self.location, self.queue)
        task_id = f"video-poll-{job_id}-{attempt}"
        task_name = self.client.task_path(
            self.project, self.location, self.queue, task_id
        )
        schedule_time = timestamp_pb2.Timestamp()
        schedule_time.FromDatetime(
            datetime.now(timezone.utc) + timedelta(seconds=delay_seconds)
        )
        task = {
            "name": task_name,
            "schedule_time": schedule_time,
            "http_request": {
                "http_method": tasks_v2.HttpMethod.POST,
                "url": f"{self.base_url}/internal/tasks/video-poll",
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps(
                    {"job_id": job_id, "attempt": attempt}
                ).encode("utf-8"),
                "oidc_token": {
                    "service_account_email": self.service_account_email,
                    "audience": self.audience,
                },
            },
        }
        try:
            response = self.client.create_task(request={"parent": parent, "task": task})
            name = getattr(response, "name", task_name)
            return {"task_name": name, "attempt": attempt, "duplicate": False}
        except Exception as exc:
            # Cloud Tasks returns ALREADY_EXISTS when this deterministic task ID
            # has already been enqueued. Treat that as an idempotent success.
            code = getattr(exc, "code", None)
            code_value = code() if callable(code) else code
            if str(code_value) in {"6", "ALREADY_EXISTS"}:
                return {"task_name": task_name, "attempt": attempt, "duplicate": True}
            raise

    def enqueue_voiceover(self, job_id: str, delay_seconds: int = 1) -> dict[str, Any]:
        """Create one deterministic Cloud Task for the billable TTS stage."""
        return self._enqueue_stage(job_id, "voiceover", delay_seconds)

    def _enqueue_stage(
        self,
        job_id: str,
        stage: str,
        delay_seconds: int,
    ) -> dict[str, Any]:
        if stage not in {"voiceover", "render"}:
            raise ValueError("Unsupported Cloud Task stage.")
        if delay_seconds < 1 or delay_seconds > 3600:
            raise ValueError("Cloud Task delay must be between 1 and 3600 seconds.")
        parent = self.client.queue_path(self.project, self.location, self.queue)
        task_id = f"{stage}-{job_id}"
        task_name = self.client.task_path(
            self.project, self.location, self.queue, task_id
        )
        schedule_time = timestamp_pb2.Timestamp()
        schedule_time.FromDatetime(
            datetime.now(timezone.utc) + timedelta(seconds=delay_seconds)
        )
        task = {
            "name": task_name,
            "schedule_time": schedule_time,
            "http_request": {
                "http_method": tasks_v2.HttpMethod.POST,
                "url": f"{self.base_url}/internal/tasks/{stage}",
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps({"job_id": job_id}).encode("utf-8"),
                "oidc_token": {
                    "service_account_email": self.service_account_email,
                    "audience": self.audience,
                },
            },
        }
        try:
            response = self.client.create_task(request={"parent": parent, "task": task})
            name = getattr(response, "name", task_name)
            return {"task_name": name, "stage": stage, "duplicate": False}
        except Exception as exc:
            code = getattr(exc, "code", None)
            code_value = code() if callable(code) else code
            if str(code_value) in {"6", "ALREADY_EXISTS"}:
                return {"task_name": task_name, "stage": stage, "duplicate": True}
            raise

    def enqueue_render(
        self,
        job_id: str,
        attempt: int = 1,
        delay_seconds: int = 5,
    ) -> dict[str, Any]:
        """Enqueue one deterministic render task after a generated scene is stored."""
        if attempt < 1 or attempt > 20:
            raise ValueError("Render attempt must be between 1 and 20.")
        if delay_seconds < 1 or delay_seconds > 3600:
            raise ValueError("Cloud Task delay must be between 1 and 3600 seconds.")

        parent = self.client.queue_path(self.project, self.location, self.queue)
        task_id = f"render-{job_id}-{attempt}"
        task_name = self.client.task_path(
            self.project, self.location, self.queue, task_id
        )
        schedule_time = timestamp_pb2.Timestamp()
        schedule_time.FromDatetime(
            datetime.now(timezone.utc) + timedelta(seconds=delay_seconds)
        )
        task = {
            "name": task_name,
            "schedule_time": schedule_time,
            "http_request": {
                "http_method": tasks_v2.HttpMethod.POST,
                "url": f"{self.base_url}/internal/tasks/render",
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps({"job_id": job_id, "attempt": attempt}).encode("utf-8"),
                "oidc_token": {
                    "service_account_email": self.service_account_email,
                    "audience": self.audience,
                },
            },
        }
        try:
            response = self.client.create_task(request={"parent": parent, "task": task})
            name = getattr(response, "name", task_name)
            return {"task_name": name, "stage": "render", "attempt": attempt, "duplicate": False}
        except Exception as exc:
            code = getattr(exc, "code", None)
            code_value = code() if callable(code) else code
            if str(code_value) in {"6", "ALREADY_EXISTS"}:
                return {"task_name": task_name, "stage": "render", "attempt": attempt, "duplicate": True}
            raise


    def enqueue_publish(
        self,
        job_id: str,
        attempt: int = 1,
        delay_seconds: int = 15,
    ) -> dict[str, Any]:
        """Enqueue a deterministic task for the two-platform publishing stage."""
        if attempt < 1 or attempt > 20:
            raise ValueError("Publish attempt must be between 1 and 20.")
        if delay_seconds < 1 or delay_seconds > 3600:
            raise ValueError("Cloud Task delay must be between 1 and 3600 seconds.")

        parent = self.client.queue_path(self.project, self.location, self.queue)
        task_id = f"publish-{job_id}-{attempt}"
        task_name = self.client.task_path(
            self.project, self.location, self.queue, task_id
        )
        schedule_time = timestamp_pb2.Timestamp()
        schedule_time.FromDatetime(
            datetime.now(timezone.utc) + timedelta(seconds=delay_seconds)
        )
        task = {
            "name": task_name,
            "schedule_time": schedule_time,
            "http_request": {
                "http_method": tasks_v2.HttpMethod.POST,
                "url": f"{self.base_url}/internal/tasks/publish",
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps({"job_id": job_id, "attempt": attempt}).encode("utf-8"),
                "oidc_token": {
                    "service_account_email": self.service_account_email,
                    "audience": self.audience,
                },
            },
        }
        try:
            response = self.client.create_task(request={"parent": parent, "task": task})
            name = getattr(response, "name", task_name)
            return {"task_name": name, "stage": "publish", "attempt": attempt, "duplicate": False}
        except Exception as exc:
            code = getattr(exc, "code", None)
            code_value = code() if callable(code) else code
            if str(code_value) in {"6", "ALREADY_EXISTS"}:
                return {"task_name": task_name, "stage": "publish", "attempt": attempt, "duplicate": True}
            raise
