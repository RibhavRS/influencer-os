import asyncio
import json

import httpx
import pytest

from app.instagram_publisher import InstagramReelsPublisher
from app.youtube_publisher import YouTubeShortsPublisher


def test_instagram_reel_lifecycle_applies_ai_label():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        path = request.url.path
        if request.method == "POST" and path.endswith("/1784/media"):
            form = request.read().decode()
            assert "is_ai_generated=true" in form
            assert "media_type=REELS" in form
            return httpx.Response(200, json={"id": "123456"})
        if request.method == "GET" and path.endswith("/123456"):
            return httpx.Response(200, json={"id": "123456", "status_code": "FINISHED"})
        if request.method == "POST" and path.endswith("/1784/media_publish"):
            return httpx.Response(200, json={"id": "654321"})
        if request.method == "GET" and path.endswith("/654321"):
            return httpx.Response(200, json={
                "id": "654321",
                "permalink": "https://www.instagram.com/reel/abc123/",
                "media_type": "REELS",
                "timestamp": "2026-12-08T09:00:00+0000",
            })
        return httpx.Response(404, json={"error": {"message": "unexpected route"}})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            publisher = InstagramReelsPublisher("1784", "test-meta-token", client=client)
            container = await publisher.create_reel_container(
                "https://cdn.example.com/final.mp4",
                "A little cafe escape ☕",
            )
            assert container["container_id"] == "123456"
            state = await publisher.get_container_status("123456")
            assert state["ready_to_publish"] is True
            published = await publisher.publish_reel("123456")
            permalink = await publisher.get_permalink(published["media_id"])
            return published, permalink

    published, permalink = asyncio.run(run())
    assert published["media_id"] == "654321"
    assert permalink["permalink"] == "https://www.instagram.com/reel/abc123/"
    assert len(calls) == 5


def test_instagram_will_not_publish_unready_container():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id": "123456", "status_code": "IN_PROGRESS"})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            publisher = InstagramReelsPublisher("1784", "test-meta-token", client=client)
            with pytest.raises(Exception, match="not ready"):
                await publisher.publish_reel("123456")

    asyncio.run(run())


class FakeYouTubeRequest:
    def __init__(self, response, captured=None):
        self.response = response
        self.captured = captured or {}

    def next_chunk(self):
        return None, self.response

    def execute(self):
        return self.response


class FakeYouTubeVideos:
    def __init__(self):
        self.insert_body = None
        self.insert_parts = None
        self.media_body = None

    def insert(self, *, part, body, media_body):
        self.insert_parts = part
        self.insert_body = body
        self.media_body = media_body
        return FakeYouTubeRequest({"id": "ytShort123"})

    def list(self, *, part, id):
        return FakeYouTubeRequest({
            "items": [{
                "id": id,
                "status": {"uploadStatus": "processed"},
                "processingDetails": {"processingStatus": "succeeded"},
            }]
        })


class FakeYouTubeService:
    def __init__(self):
        self.video_resource = FakeYouTubeVideos()

    def videos(self):
        return self.video_resource


def test_youtube_short_upload_sets_synthetic_media_disclosure():
    fake = FakeYouTubeService()
    publisher = YouTubeShortsPublisher(service=fake)
    result = publisher.upload_short(
        b"fake-mp4-bytes",
        title="A Little Cafe Escape",
        description="A cosy moment. #Shorts",
        tags=["shorts", "#lifestyle"],
    )
    assert result["video_id"] == "ytShort123"
    assert result["url"] == "https://www.youtube.com/shorts/ytShort123"
    assert result["contains_synthetic_media"] == "true"
    assert fake.video_resource.insert_parts == "snippet,status"
    assert fake.video_resource.insert_body["status"]["containsSyntheticMedia"] is True
    assert fake.video_resource.insert_body["status"]["selfDeclaredMadeForKids"] is False
    assert fake.video_resource.insert_body["snippet"]["categoryId"] == "22"


def test_youtube_rejects_omitted_synthetic_media_disclosure():
    publisher = YouTubeShortsPublisher(service=FakeYouTubeService())
    with pytest.raises(ValueError, match="synthetic-media disclosure"):
        publisher.upload_short(
            b"fake-mp4-bytes",
            title="Aanya cafe",
            description="A cosy cafe",
            contains_synthetic_media=False,
        )


def test_youtube_processing_status():
    publisher = YouTubeShortsPublisher(service=FakeYouTubeService())
    result = publisher.get_processing_status("ytShort123")
    assert result["processing_status"] == "succeeded"
    assert result["upload_status"] == "processed"
