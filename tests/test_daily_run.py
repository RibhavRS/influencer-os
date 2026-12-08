import json

from fastapi.testclient import TestClient

import app.main as main_module
from app.config import settings
from app.main import app

client = TestClient(app)
AUTH = {"Authorization": f"Bearer {settings.api_bearer_token}"}


class FakeDailyContentProvider:
    def __init__(self):
        self.idea_calls = 0
        self.script_calls = 0

    async def generate_ideas(self, context, count=5):
        self.idea_calls += 1
        return [{
            "title": "A little coffee break",
            "angle": "Aanya takes a quiet pause in a cafe.",
            "hook": "Sometimes a small pause is everything.",
            "content_pillar": "cafes",
            "why_it_fits": "Fits Aanya's lifestyle diary.",
        }]

    async def create_script(self, idea):
        self.script_calls += 1
        parsed = json.loads(idea)
        return {
            "hook": "Sometimes a small pause is everything.",
            "voiceover": "Aanya takes a little break and enjoys the moment.",
            "scenes": [
                {"scene_number": 1, "scene_type": "image_to_video", "visual_direction": "Cafe window shot", "generation_prompt": "Aanya lifts a coffee cup", "duration_seconds": 5},
                {"scene_number": 2, "scene_type": "still_motion", "visual_direction": "Coffee close-up", "generation_prompt": "Slow push in", "duration_seconds": 5},
                {"scene_number": 3, "scene_type": "still_motion", "visual_direction": "Aanya smiling", "generation_prompt": "Gentle pan", "duration_seconds": 5},
            ],
            "caption_segments": [
                {"start_seconds": 0, "end_seconds": 4, "text": "A little coffee break"},
                {"start_seconds": 4, "end_seconds": 9, "text": "A little pause"},
            ],
            "instagram_caption": "A little pause and a coffee. ☕",
            "youtube_title": "A Little Coffee Break",
            "youtube_description": "Aanya's lifestyle diary.",
            "hashtags": ["aanya", "cafe"],
            "music_mood": "Soft instrumental",
        }


def test_daily_run_generates_and_idempotently_reuses_one_scripted_job(monkeypatch):
    provider = FakeDailyContentProvider()
    monkeypatch.setattr(main_module, "content_provider", provider)

    first = client.post("/v1/daily/run", headers=AUTH)
    second = client.post("/v1/daily/run", headers=AUTH)

    assert first.status_code == 200
    assert first.json()["status"] == "SCRIPTED"
    assert first.json()["trend_research_included"] is False
    assert first.json()["estimated_generation_reserve_inr"] == 5 * settings.estimated_inr_per_generated_second
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert provider.idea_calls == 1
    assert provider.script_calls == 1
