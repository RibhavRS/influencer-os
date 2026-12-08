import json
from pathlib import Path

import pytest

from app import render


SRT = "1\n00:00:00,000 --> 00:00:02,000\nA little coffee moment\n"


def make_inputs(tmp_path: Path):
    paths = {}
    for name in ("source.mp4", "voice.mp3", "music.mp3"):
        path = tmp_path / name
        path.write_bytes(b"input")
        paths[name] = str(path)
    subtitle = tmp_path / "captions.srt"
    subtitle.write_text(SRT, encoding="utf-8")
    paths["captions.srt"] = str(subtitle)
    paths["output.mp4"] = str(tmp_path / "final.mp4")
    return paths


def test_render_burns_subtitles_and_writes_receipt(tmp_path, monkeypatch):
    paths = make_inputs(tmp_path)
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        Path(command[-1]).write_bytes(b"rendered-video")
        return None

    monkeypatch.setattr(render.subprocess, "run", fake_run)
    manifest_path = render.render_vertical_with_burned_captions(
        paths["source.mp4"], paths["voice.mp3"], paths["music.mp3"],
        paths["captions.srt"], paths["output.mp4"],
    )

    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    assert "subtitles=" in captured["command"][captured["command"].index("-vf") + 1]
    assert manifest["subtitle_filter_applied"] is True
    assert manifest["subtitle_cue_count"] == 1
    assert manifest["output_sha256"] == render.sha256_file(paths["output.mp4"])


def test_render_rejects_empty_subtitles(tmp_path, monkeypatch):
    paths = make_inputs(tmp_path)
    Path(paths["captions.srt"]).write_text("", encoding="utf-8")
    monkeypatch.setattr(render.subprocess, "run", lambda *args, **kwargs: None)
    with pytest.raises(ValueError, match="at least one valid SRT cue"):
        render.render_vertical_with_burned_captions(
            paths["source.mp4"], paths["voice.mp3"], paths["music.mp3"],
            paths["captions.srt"], paths["output.mp4"],
        )


def test_render_rejects_music_volume_out_of_range(tmp_path):
    paths = make_inputs(tmp_path)
    with pytest.raises(ValueError):
        render.render_vertical_with_burned_captions(
            paths["source.mp4"], paths["voice.mp3"], paths["music.mp3"],
            paths["captions.srt"], paths["output.mp4"], music_volume=1.5,
        )


def test_three_shot_renderer_uses_one_generated_scene_for_budget(tmp_path, monkeypatch):
    paths = make_inputs(tmp_path)
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        Path(command[-1]).write_bytes(b"mocked-media")
        return None

    monkeypatch.setattr(render.subprocess, "run", fake_run)
    manifest_path = render.render_vertical_short_from_one_generated_scene(
        paths["source.mp4"],
        paths["voice.mp3"],
        paths["music.mp3"],
        paths["captions.srt"],
        paths["output.mp4"],
    )
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    assert manifest["scene_count"] == 3
    assert manifest["scene_strategy"].startswith("one-generated-clip")
    assert manifest["caption_burn_in"] is True
    assert manifest["target_duration_seconds"] == 15
    # Two still clips are digitally animated from frames extracted from the
    # single generated scene; only the source scene is paid generation.
    filters = " ".join(" ".join(command) for command in calls)
    assert filters.count("zoompan=") == 2
    assert any("subtitles=" in " ".join(command) for command in calls)
    assert Path(paths["output.mp4"]).is_file()
