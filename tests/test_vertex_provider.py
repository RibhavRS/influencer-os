import asyncio
import json

import httpx

from app.vertex_content_provider import VertexContentProvider


def test_vertex_provider_uses_cloud_service_identity_and_structured_schema():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "aiplatform.googleapis.com"
        assert request.url.path.endswith(
            "/projects/demo-project/locations/global/publishers/google/models/gemini-3.1-flash-lite:generateContent"
        )
        assert request.headers["Authorization"] == "Bearer test-service-token"
        body = json.loads(request.content)
        config = body["generationConfig"]
        assert config["responseMimeType"] == "application/json"
        assert config["responseSchema"]["type"] == "OBJECT"
        assert config["responseSchema"]["properties"]["ideas"]["type"] == "ARRAY"
        return httpx.Response(
            200,
            json={
                "candidates": [{
                    "finishReason": "STOP",
                    "content": {
                        "parts": [{
                            "text": json.dumps({
                                "ideas": [{
                                    "title": "A slow cafe morning",
                                    "angle": "Aanya takes a quiet coffee break",
                                    "hook": "POV: you found a little pause in the day",
                                    "content_pillar": "cafes",
                                    "why_it_fits": "Relatable lifestyle diary moment.",
                                }]
                            })
                        }]
                    }
                }]
            },
        )

    async def run():
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            provider = VertexContentProvider(
                project="demo-project",
                location="global",
                model="gemini-3.1-flash-lite",
                client=client,
                token_provider=lambda: "test-service-token",
            )
            return await provider.generate_ideas("Avoid repeating cafes from last week.", count=1)

    ideas = asyncio.run(run())
    assert len(ideas) == 1
    assert ideas[0]["title"] == "A slow cafe morning"
