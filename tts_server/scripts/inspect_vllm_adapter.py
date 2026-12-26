#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def main() -> int:
    from tts_server.runtime import build_codec_decoder_from_model, load_hf_model
    from tts_server.vllm_model import register_qwen3_tts_model
    from tts_server.vllm_model.runner import create_vllm_runner
    from tts_server.vllm_model.config import VllmEngineConfig

    parser = argparse.ArgumentParser(description="Inspect Qwen3-TTS vLLM adapter wiring.")
    parser.add_argument("--model-path", required=True)
    args = parser.parse_args()

    model, device = load_hf_model(args.model_path)
    decoder = build_codec_decoder_from_model(model)
    plugin_registered = register_qwen3_tts_model()

    config = VllmEngineConfig(
        model_path=args.model_path,
        codec_decoder=decoder,
        helper_model=model,
    )

    runner = None
    runner_error = None
    try:
        runner = create_vllm_runner(config)
    except Exception as exc:
        runner_error = str(exc)

    payload = {
        "device": device,
        "plugin_registered": plugin_registered,
        "codec_decoder_found": decoder is not None,
        "runner_created": runner is not None,
        "runner_error": runner_error,
        "model_class": model.__class__.__name__,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
