from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Qwen3-TTS streaming WebSocket server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9100)
    parser.add_argument("--model-path", required=True)
    parser.add_argument("--profiles-dir", required=True)
    parser.add_argument("--backend", choices=["auto", "hf", "vllm", "vllm_direct", "cuda_graph", "fake"], default="vllm_direct")
    parser.add_argument("--default-profile", default="base_cn16")
    parser.add_argument("--log-level", default="INFO")
    return parser.parse_args(argv)


async def _run(args: argparse.Namespace) -> None:
    from .engine import StreamingEngine
    from .profiles import ProfileManager
    from .runtime import build_runtime
    from .server import create_tts_server

    logging.basicConfig(level=getattr(logging, args.log_level.upper(), logging.INFO))
    logger = logging.getLogger("tts_server")

    logger.info("Loading model from %s ...", args.model_path)

    try:
        runtime = build_runtime(args)
        model = runtime.model
        device = runtime.device

        if runtime.backend_name == "hf":
            from .fast_subtalker import patch_code_predictor

            patch_code_predictor(model.model.talker)
            logger.info("Applied fast sub-talker patch (custom loop + SDPA)")
        elif runtime.backend_name == "cuda_graph":
            logger.info("Using CUDA graph sub-talker (~7.5x speedup over HF generate)")
        elif runtime.backend_name == "vllm_direct":
            logger.info("Using direct SDPA main talker + CUDA graph sub-talker (RTF ~0.55)")
        elif runtime.backend_name == "vllm":
            logger.info("Using vLLM backend scaffold with backend-managed decode state")
    except ImportError:
        logger.warning("torch/qwen_tts not available, using FakeModel for testing")
        from tts_server.fake_model import FakeQwen3TTSModel
        from .backend import HfModelBackend

        model = FakeQwen3TTSModel()
        runtime = type(
            "FallbackRuntime",
            (),
            {
                "model": model,
                "backend": HfModelBackend(model),
                "device": "cpu",
                "backend_name": "fake",
            },
        )()
        device = "cpu"

    profile_mgr = ProfileManager(args.profiles_dir)
    profile_mgr.scan()

    prompt_cache: dict = {}
    for pid in profile_mgr.list_profile_names():
        prompt_path = profile_mgr.get_prompt_path(pid)
        try:
            import torch as _torch
            prompt_cache[pid] = _torch.load(prompt_path, map_location="cpu", weights_only=False)
        except Exception:
            prompt_cache[pid] = prompt_path.read_bytes()
        logger.info("Loaded profile: %s", pid)

    engine = StreamingEngine(
        model=model,
        backend=runtime.backend,
        default_profile=args.default_profile,
        prompt_cache=prompt_cache,
    )

    def reload_profiles():
        profile_mgr.scan()
        logger.info("Profiles reloaded: %s", profile_mgr.list_profile_names())

    server = await create_tts_server(
        engine=engine,
        profiles=profile_mgr.list_profile_names(),
        model_name=Path(args.model_path).name,
        device=device,
        host=args.host,
        port=args.port,
        on_reload_profiles=reload_profiles,
    )

    logger.info("Server ready. Profiles: %s", profile_mgr.list_profile_names())
    await asyncio.Future()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        asyncio.run(_run(args))
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
