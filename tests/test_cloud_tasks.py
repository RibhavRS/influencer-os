import json
from types import SimpleNamespace

import pytest

from app.cloud_tasks import CloudTaskDispatcher


class FakeCloudTasksClient:
    def __init__(self, response=None, error=None):
        self.response = response or SimpleNamespace(name="projects/p/locations/l/queues/q/tasks/t")
        self.error = error
        self.created = []
    def queue_path(self, project, location, queue):
        return f"projects/{project}/locations/{location}/queues/{queue}"
    def task_path(self, project, location, queue, task):
        return f"projects/{project}/locations/{location}/queues/{queue}/tasks/{task}"
    def create_task(self, request):
        self.created.append(request)
        if self.error:
            raise self.error
        return self.response


@pytest.fixture
def dispatcher(monkeypatch):
    from app import cloud_tasks
    monkeypatch.setattr(cloud_tasks.settings, "cloud_tasks_project", "test-project")
    monkeypatch.setattr(cloud_tasks.settings, "cloud_tasks_location", "asia-south1")
    monkeypatch.setattr(cloud_tasks.settings, "cloud_tasks_queue", "video-polls")
    monkeypatch.setattr(cloud_tasks.settings, "cloud_tasks_base_url", "https://api.example.run.app")
    monkeypatch.setattr(cloud_tasks.settings, "cloud_tasks_service_account_email", "tasks@test-project.iam.gserviceaccount.com")
    monkeypatch.setattr(cloud_tasks.settings, "cloud_tasks_audience", "")
    monkeypatch.setattr(cloud_tasks.settings, "cloud_tasks_max_video_poll_attempts", 20)
    client = FakeCloudTasksClient()
    return CloudTaskDispatcher(client=client), client


def test_enqueue_video_poll_creates_oidc_authenticated_http_task(dispatcher):
    service, client = dispatcher
    response = service.enqueue_video_poll(
        job_id="job-123",
        attempt=1,
        delay_seconds=20,
    )
    request = client.created[0]
    task = request["task"]
    assert request["parent"] == "projects/test-project/locations/asia-south1/queues/video-polls"
    assert task["name"].endswith("/tasks/video-poll-job-123-1")
    assert task["http_request"]["url"] == "https://api.example.run.app/internal/tasks/video-poll"
    assert task["http_request"]["oidc_token"]["service_account_email"] == "tasks@test-project.iam.gserviceaccount.com"
    assert task["http_request"]["oidc_token"]["audience"] == "https://api.example.run.app"
    assert json.loads(task["http_request"]["body"]) == {"job_id": "job-123", "attempt": 1}
    assert response["attempt"] == 1
    assert response["duplicate"] is False


def test_enqueue_video_poll_rejects_attempt_outside_retry_policy(dispatcher):
    service, client = dispatcher
    with pytest.raises(ValueError):
        service.enqueue_video_poll("job-123", attempt=21)
    assert client.created == []


def test_enqueue_video_poll_treats_already_exists_as_idempotent(dispatcher):
    service, client = dispatcher

    class AlreadyExists(Exception):
        def code(self):
            return 6

    client.error = AlreadyExists("task already exists")
    result = service.enqueue_video_poll("job-123", attempt=1)
    assert result["duplicate"] is True
    assert result["task_name"].endswith("/tasks/video-poll-job-123-1")

def test_enqueue_voiceover_creates_deterministic_oidc_task(dispatcher):
    service, client = dispatcher
    response = service.enqueue_voiceover("job-voice-1")
    task = client.created[0]["task"]
    assert task["name"].endswith("/tasks/voiceover-job-voice-1")
    assert task["http_request"]["url"] == "https://api.example.run.app/internal/tasks/voiceover"
    assert json.loads(task["http_request"]["body"]) == {"job_id": "job-voice-1"}
    assert response["stage"] == "voiceover"
    assert response["duplicate"] is False


def test_enqueue_render_creates_deterministic_oidc_task(dispatcher):
    service, client = dispatcher
    response = service.enqueue_render("job-render-1")
    task = client.created[0]["task"]
    assert task["name"].endswith("/tasks/render-job-render-1-1")
    assert task["http_request"]["url"] == "https://api.example.run.app/internal/tasks/render"
    assert json.loads(task["http_request"]["body"]) == {"job_id": "job-render-1", "attempt": 1}
    assert response["stage"] == "render"
    assert response["duplicate"] is False


def test_enqueue_publish_creates_deterministic_oidc_task(dispatcher):
    service, client = dispatcher
    response = service.enqueue_publish("job-publish-1", attempt=2, delay_seconds=15)
    task = client.created[0]["task"]
    assert task["name"].endswith("/tasks/publish-job-publish-1-2")
    assert task["http_request"]["url"] == "https://api.example.run.app/internal/tasks/publish"
    assert task["http_request"]["oidc_token"]["audience"] == "https://api.example.run.app"
    assert json.loads(task["http_request"]["body"]) == {"job_id": "job-publish-1", "attempt": 2}
    assert response["stage"] == "publish"
    assert response["attempt"] == 2
    assert response["duplicate"] is False


def test_enqueue_publish_treats_existing_task_as_idempotent(dispatcher):
    service, client = dispatcher

    class AlreadyExists(Exception):
        def code(self):
            return 6

    client.error = AlreadyExists("task already exists")
    result = service.enqueue_publish("job-publish-1", attempt=2)
    assert result["duplicate"] is True
    assert result["task_name"].endswith("/tasks/publish-job-publish-1-2")

