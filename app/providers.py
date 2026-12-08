from typing import Protocol

class ScriptProvider(Protocol):
    async def create_script(self, idea: str) -> str: ...

class VideoProvider(Protocol):
    async def generate(self, prompt: str, duration_seconds: int, reference_uri: str | None = None) -> str: ...

class StubScriptProvider:
    async def create_script(self, idea: str) -> str:
        return (f"Hook: A tiny moment worth remembering.\nVoiceover: Today, Aanya explores {idea}. "
                "Sometimes the simplest moments make the loveliest memories.\n"
                "Scenes: 1) Establishing shot 2) Detail close-up 3) Aanya enjoying the moment.\n"
                "Captions: Match the voiceover, short readable phrases.")

class StubVideoProvider:
    async def generate(self, prompt: str, duration_seconds: int, reference_uri: str | None = None) -> str:
        raise RuntimeError("Video provider is not configured. No paid generation call has been made.")
