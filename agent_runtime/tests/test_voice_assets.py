from __future__ import annotations

import json
import wave
from pathlib import Path

import pytest

from agent_runtime.voice_assets import (
    VoiceAssetRepository,
    register_selected_voice,
    scan_voice_samples,
    transcribe_missing_samples,
)


def _write_wav(path: Path, *, frame_count: int = 2400) -> None:
    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(24000)
        wav_file.writeframes(b"\x00\x00" * frame_count)


def test_scan_voice_samples_tracks_local_audio_files(tmp_path):
    samples_root = tmp_path / "486V2.5声线"
    samples_root.mkdir()
    _write_wav(samples_root / "warm-1.wav")
    _write_wav(samples_root / "warm-2.wav")
    (samples_root / "notes.txt").write_text("ignore me", encoding="utf-8")

    manifest = scan_voice_samples(samples_root)

    assert manifest["samples_root"] == str(samples_root)
    assert manifest["current_voice_id"] is None
    assert [sample["path"] for sample in manifest["samples"]] == [
        str(samples_root / "warm-1.wav"),
        str(samples_root / "warm-2.wav"),
    ]
    assert all(sample["transcript"] is None for sample in manifest["samples"])
    assert all(sample["selected"] is False for sample in manifest["samples"])


def test_scan_voice_samples_preserves_existing_transcripts_and_selection(tmp_path):
    samples_root = tmp_path / "486V2.5声线"
    samples_root.mkdir()
    first = samples_root / "warm-1.wav"
    _write_wav(first)

    manifest = scan_voice_samples(
        samples_root,
        existing_manifest={
            "current_voice_id": "voice-existing",
            "samples": [
                {
                    "path": str(first),
                    "mime_type": "audio/wav",
                    "transcript": "晚上好。",
                    "selected": True,
                }
            ],
        },
    )

    assert manifest["current_voice_id"] == "voice-existing"
    assert manifest["samples"][0]["transcript"] == "晚上好。"
    assert manifest["samples"][0]["selected"] is True


def test_register_selected_voice_updates_manifest_and_tts_settings(tmp_path):
    samples_root = tmp_path / "486V2.5声线"
    samples_root.mkdir()
    first = samples_root / "line-1.wav"
    second = samples_root / "line-2.wav"
    _write_wav(first)
    _write_wav(second)

    repository = VoiceAssetRepository(tmp_path / ".awa-subaru")
    repository.save_manifest(
        {
            "version": 1,
            "samples_root": str(samples_root),
            "current_voice_id": None,
            "samples": [
                {
                    "path": str(first),
                    "mime_type": "audio/wav",
                    "transcript": "晚上好。",
                    "selected": True,
                },
                {
                    "path": str(second),
                    "mime_type": "audio/wav",
                    "transcript": "今天也一起慢慢来。",
                    "selected": True,
                },
            ],
        }
    )

    captured: dict = {}

    def fake_registrar(*, audio_bytes: bytes, mime_type: str, text: str, language: str, target_model: str, preferred_name: str) -> str:
        captured["audio_bytes"] = audio_bytes
        captured["mime_type"] = mime_type
        captured["text"] = text
        captured["language"] = language
        captured["target_model"] = target_model
        captured["preferred_name"] = preferred_name
        return "voice-awa-subaru"

    voice_id = register_selected_voice(
        repository=repository,
        registrar=fake_registrar,
        target_model="qwen3-tts-vc-realtime-2026-01-15",
        preferred_name="awa-subaru",
    )

    manifest = repository.load_manifest()
    tts_settings = repository.load_tts_settings()

    assert voice_id == "voice-awa-subaru"
    assert manifest["current_voice_id"] == "voice-awa-subaru"
    assert tts_settings["tts_provider"] == "qwen_realtime"
    assert tts_settings["tts_voice_id"] == "voice-awa-subaru"
    assert tts_settings["tts_streaming_enabled"] is True
    assert tts_settings["tts_fallback_enabled"] is True
    assert captured["mime_type"] == "audio/wav"
    assert captured["text"] == "晚上好。\n今天也一起慢慢来。"
    assert captured["language"] == "zh"
    assert captured["target_model"] == "qwen3-tts-vc-realtime-2026-01-15"
    assert captured["preferred_name"] == "awa-subaru"
    assert captured["audio_bytes"]


def test_register_selected_voice_leaves_existing_voice_id_untouched_on_failure(tmp_path):
    samples_root = tmp_path / "486V2.5声线"
    samples_root.mkdir()
    first = samples_root / "line-1.wav"
    _write_wav(first)

    repository = VoiceAssetRepository(tmp_path / ".awa-subaru")
    repository.save_manifest(
        {
            "version": 1,
            "samples_root": str(samples_root),
            "current_voice_id": "voice-existing",
            "samples": [
                {
                    "path": str(first),
                    "mime_type": "audio/wav",
                    "transcript": "晚上好。",
                    "selected": True,
                }
            ],
        }
    )
    repository.save_tts_settings(
        {
            "tts_provider": "qwen_realtime",
            "tts_voice_id": "voice-existing",
            "tts_streaming_enabled": True,
            "tts_fallback_enabled": True,
        }
    )

    with pytest.raises(RuntimeError, match="boom"):
        register_selected_voice(
            repository=repository,
            registrar=lambda **_: (_ for _ in ()).throw(RuntimeError("boom")),
            target_model="qwen3-tts-vc-realtime-2026-01-15",
            preferred_name="awa-subaru",
        )

    assert repository.load_manifest()["current_voice_id"] == "voice-existing"
    assert repository.load_tts_settings()["tts_voice_id"] == "voice-existing"


def test_transcribe_missing_samples_only_updates_empty_transcripts(tmp_path):
    samples_root = tmp_path / "486V2.5声线"
    samples_root.mkdir()
    first = samples_root / "line-1.wav"
    second = samples_root / "line-2.wav"
    _write_wav(first, frame_count=100)
    _write_wav(second, frame_count=200)

    repository = VoiceAssetRepository(tmp_path / ".awa-subaru")
    repository.save_manifest(
        {
            "version": 1,
            "samples_root": str(samples_root),
            "current_voice_id": None,
            "samples": [
                {
                    "path": str(first),
                    "mime_type": "audio/wav",
                    "transcript": None,
                    "selected": True,
                },
                {
                    "path": str(second),
                    "mime_type": "audio/wav",
                    "transcript": "保留原文。",
                    "selected": True,
                },
            ],
        }
    )

    class FakeAsrProvider:
        def transcribe(self, audio_bytes: bytes, mime_type: str | None = None) -> str:
            assert mime_type == "audio/wav"
            return f"转写-{len(audio_bytes)}"

    updated_manifest = transcribe_missing_samples(repository=repository, asr_provider=FakeAsrProvider())

    assert updated_manifest["samples"][0]["transcript"].startswith("转写-")
    assert updated_manifest["samples"][1]["transcript"] == "保留原文。"


def test_default_tts_settings_include_local_fields():
    from agent_runtime.voice_assets import DEFAULT_TTS_SETTINGS
    assert "tts_local_ws_url" in DEFAULT_TTS_SETTINGS
    assert "tts_local_profile" in DEFAULT_TTS_SETTINGS
    assert DEFAULT_TTS_SETTINGS["tts_local_ws_url"] == "ws://localhost:9100"
    assert DEFAULT_TTS_SETTINGS["tts_local_profile"] == "base_cn16"
