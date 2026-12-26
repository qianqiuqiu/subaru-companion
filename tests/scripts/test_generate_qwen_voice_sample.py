from __future__ import annotations

import importlib.util
import wave
from pathlib import Path


def _load_script_module():
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "generate_qwen_voice_sample.py"
    spec = importlib.util.spec_from_file_location("generate_qwen_voice_sample", script_path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_write_pcm_chunks_to_wav_creates_expected_wave_file(tmp_path):
    module = _load_script_module()
    output_path = tmp_path / "sample.wav"
    pcm_chunks = [b"\x00\x00\xff\x7f", b"\x01\x80\x00\x00"]

    module.write_pcm_chunks_to_wav(
        pcm_chunks=pcm_chunks,
        sample_rate=24000,
        channels=1,
        output_path=output_path,
    )

    assert output_path.exists()
    with wave.open(str(output_path), "rb") as wav_file:
        assert wav_file.getframerate() == 24000
        assert wav_file.getnchannels() == 1
        assert wav_file.getsampwidth() == 2
        assert wav_file.readframes(wav_file.getnframes()) == b"".join(pcm_chunks)
