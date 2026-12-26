from __future__ import annotations

import argparse
import os
import sys
import wave
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent_runtime.providers.qwen_realtime_tts import QwenRealtimeTtsProvider


DEFAULT_TEXT = "你好呀，我是安和昴，请问你在干什么"
DEFAULT_MODEL = "qwen3-tts-vc-realtime-2026-01-15"
DEFAULT_OUTPUT = Path("voice_outputs/awa-subaru-greeting.wav")


def write_pcm_chunks_to_wav(
    *,
    pcm_chunks: list[bytes],
    sample_rate: int,
    channels: int,
    output_path: str | Path,
) -> Path:
    target_path = Path(output_path).resolve()
    target_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(target_path), "wb") as wav_file:
        wav_file.setnchannels(channels)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(b"".join(pcm_chunks))
    return target_path


def synthesize_to_wav(
    *,
    api_key: str,
    voice_id: str,
    model: str,
    text: str,
    output_path: str | Path,
) -> Path:
    provider = QwenRealtimeTtsProvider(
        api_key=api_key,
        voice_id=voice_id,
        model=model,
    )
    result = provider.synthesize_stream(
        text=text,
        affect_tag="calm",
        voice_profile={"rate": 0, "volume": 90},
    )
    return write_pcm_chunks_to_wav(
        pcm_chunks=result.chunks,
        sample_rate=result.sample_rate,
        channels=result.channels,
        output_path=output_path,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a WAV sample with a Qwen realtime voice id.")
    parser.add_argument("--text", default=DEFAULT_TEXT)
    parser.add_argument("--voice-id", required=True)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    api_key = os.getenv("DASHSCOPE_API_KEY", "").strip()
    if not api_key:
      raise RuntimeError("Missing DASHSCOPE_API_KEY.")

    output_path = synthesize_to_wav(
        api_key=api_key,
        voice_id=args.voice_id,
        model=args.model,
        text=args.text,
        output_path=args.output,
    )
    print(output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
