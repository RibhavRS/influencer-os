import io
import wave

from app.music import generate_original_ambient_bed


def test_procedural_music_is_valid_stereo_wav_and_15_seconds():
    data, record = generate_original_ambient_bed(15)
    with wave.open(io.BytesIO(data), "rb") as audio:
        assert audio.getnchannels() == 2
        assert audio.getsampwidth() == 2
        assert audio.getframerate() == 24000
        assert audio.getnframes() == 24000 * 15
    assert record["duration_seconds"] == 15
    assert record["third_party_recordings"] is False
    assert record["third_party_samples"] is False
    assert record["third_party_melody_or_soundfont"] is False
    assert record["permitted_platforms"] == ["instagram", "youtube"]
    assert record["commercial_use_allowed"] is True
    assert record["attribution_required"] is False
    assert record["sha256"]


def test_procedural_music_is_deterministic():
    first, first_meta = generate_original_ambient_bed(5)
    second, second_meta = generate_original_ambient_bed(5)
    assert first == second
    assert first_meta["sha256"] == second_meta["sha256"]
    assert first_meta["track_id"] == second_meta["track_id"]
