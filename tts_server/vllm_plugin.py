from __future__ import annotations

from .vllm_model import register_qwen3_tts_model


def register() -> None:
    register_qwen3_tts_model()
