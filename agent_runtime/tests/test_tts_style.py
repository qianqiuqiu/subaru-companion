import pytest

from agent_runtime.tts_style import build_pcm_silence, resolve_tts_style


def test_resolve_tts_style_maps_affect_to_qwen_and_windows_parameters():
    caring = resolve_tts_style("caring", {"rate": 0, "volume": 90})
    playful = resolve_tts_style("playful", {"rate": 0, "volume": 90})

    assert caring["windows_rate"] < playful["windows_rate"]
    assert caring["qwen_speech_rate"] < playful["qwen_speech_rate"]
    assert caring["pause_ms"] > playful["pause_ms"]
    assert "温柔" in caring["qwen_instructions"]
    assert "俏皮" in playful["qwen_instructions"]


def test_build_pcm_silence_matches_requested_duration():
    silence = build_pcm_silence(duration_ms=200, sample_rate=24000, channels=1)

    assert len(silence) == 24000 * 2 // 5
    assert set(silence) == {0}


def test_resolve_tts_style_includes_local_fields():
    style = resolve_tts_style("warm", {"rate": 0, "volume": 90})
    assert "local_temperature" in style
    assert "local_speed_factor" in style
    assert "local_pitch_semitones" in style
    assert style["local_speed_factor"] <= 1.0  # warm = not faster


def test_resolve_tts_style_default_local_fields():
    style = resolve_tts_style("calm", {"rate": 0, "volume": 90})
    assert style["local_temperature"] == 0.9
    assert style["local_speed_factor"] == 1.0
    assert style["local_pitch_semitones"] == 0.0


def test_affect_tag_parameter_ranges():
    """Snapshot test: ensure widened parameters match expected values."""
    base_profile = {"rate": 0, "volume": 90}

    caring = resolve_tts_style("caring", base_profile)
    assert caring["qwen_speech_rate"] == pytest.approx(0.92, abs=0.01)
    assert caring["local_speed_factor"] == pytest.approx(0.95, abs=0.01)
    assert caring["qwen_pitch_rate"] == pytest.approx(0.98, abs=0.01)
    assert caring["pause_ms"] == 180

    playful = resolve_tts_style("playful", base_profile)
    assert playful["qwen_speech_rate"] == pytest.approx(1.15, abs=0.01)
    assert playful["local_speed_factor"] == pytest.approx(1.15, abs=0.01)
    assert playful["qwen_pitch_rate"] == pytest.approx(1.10, abs=0.01)
    assert playful["pause_ms"] == 150

    warm = resolve_tts_style("warm", base_profile)
    assert warm["qwen_speech_rate"] == pytest.approx(0.95, abs=0.01)
    assert warm["local_speed_factor"] == pytest.approx(1.0, abs=0.01)
    assert warm["qwen_pitch_rate"] == pytest.approx(1.02, abs=0.01)
    assert warm["pause_ms"] == 250

    apologetic = resolve_tts_style("apologetic", base_profile)
    assert apologetic["qwen_speech_rate"] == pytest.approx(0.92, abs=0.01)
    assert apologetic["local_speed_factor"] == pytest.approx(0.95, abs=0.01)
    assert apologetic["qwen_pitch_rate"] == pytest.approx(0.97, abs=0.01)
    assert apologetic["pause_ms"] == 180

    focused = resolve_tts_style("focused", base_profile)
    assert focused["qwen_speech_rate"] == pytest.approx(1.06, abs=0.01)
    assert focused["local_speed_factor"] == pytest.approx(1.06, abs=0.01)
    assert focused["qwen_pitch_rate"] == pytest.approx(0.97, abs=0.01)
    assert focused["pause_ms"] == 150
