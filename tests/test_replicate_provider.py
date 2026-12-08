import pytest

from app.replicate_provider import ReplicateWanI2V


@pytest.fixture
def provider():
    return ReplicateWanI2V(api_token="test-token", resolution="480p")


def test_build_input_is_portrait_and_480p(provider):
    payload = provider.build_input(
        image_url="https://cdn.example.com/aanya-reference.jpg",
        prompt="Aanya gently turns toward the window in a quiet cafe.",
        duration_seconds=5,
        seed=123,
    )
    assert payload["aspect_ratio"] == "9:16"
    assert payload["resolution"] == "480p"
    assert payload["num_frames"] == 81
    assert payload["frames_per_second"] == 16
    assert payload["go_fast"] is True
    assert payload["interpolate_output"] is False
    assert payload["seed"] == 123


def test_seven_second_scene_fits_model_frame_limit(provider):
    payload = provider.build_input(
        "https://cdn.example.com/aanya.jpg", "Aanya walks through the cafe", 7
    )
    assert payload["num_frames"] == 113
    assert payload["num_frames"] <= 121


@pytest.mark.parametrize("duration", [4, 8, 31])
def test_rejects_unsupported_durations(provider, duration):
    with pytest.raises(ValueError):
        provider.build_input("https://cdn.example.com/aanya.jpg", "Aanya walks", duration)


def test_rejects_non_https_reference_image(provider):
    with pytest.raises(ValueError):
        provider.build_input("http://cdn.example.com/aanya.jpg", "Aanya walks", 5)


def test_rejects_empty_prompt(provider):
    with pytest.raises(ValueError):
        provider.build_input("https://cdn.example.com/aanya.jpg", "  ", 5)


def test_extracts_output_url_from_prediction():
    assert ReplicateWanI2V.output_url({"output": "https://cdn.example.com/video.mp4"}) == (
        "https://cdn.example.com/video.mp4"
    )
    assert ReplicateWanI2V.output_url({"output": ["https://cdn.example.com/video.mp4"]}) == (
        "https://cdn.example.com/video.mp4"
    )
    assert ReplicateWanI2V.output_url({"output": None}) is None
