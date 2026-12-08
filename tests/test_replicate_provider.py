import pytest

from app.replicate_provider import ReplicateWanI2V


def test_builds_wan_22_fast_portrait_input():
    payload = ReplicateWanI2V.build_input(
        image_url="https://cdn.example.com/aanya-reference.jpg",
        prompt="Aanya gently turns toward the window in a quiet cafe.",
        duration_seconds=5,
        seed=123,
    )
    assert payload["image"].startswith("https://")
    assert payload["num_frames"] == 81
    assert payload["frames_per_second"] == 16
    assert payload["go_fast"] is True
    assert payload["seed"] == 123


@pytest.mark.parametrize("duration", [4, 31])
def test_rejects_unsupported_durations(duration):
    with pytest.raises(ValueError):
        ReplicateWanI2V.build_input(
            "https://cdn.example.com/aanya.jpg", "Aanya walks", duration
        )


def test_rejects_non_https_reference_image():
    with pytest.raises(ValueError):
        ReplicateWanI2V.build_input(
            "http://cdn.example.com/aanya.jpg", "Aanya walks", 5
        )


def test_extracts_output_url_from_prediction():
    assert ReplicateWanI2V.output_url({"output": "https://cdn.example.com/video.mp4"}) == (
        "https://cdn.example.com/video.mp4"
    )
    assert ReplicateWanI2V.output_url(
        {"output": ["https://cdn.example.com/video.mp4"]}
    ) == "https://cdn.example.com/video.mp4"
    assert ReplicateWanI2V.output_url({"output": None}) is None
