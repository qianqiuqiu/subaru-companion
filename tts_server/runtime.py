from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from .backend import HfModelBackend, TtsBackend


@dataclass
class RuntimeComponents:
    model: Any
    backend: TtsBackend
    device: str
    backend_name: str


def build_runtime(args) -> RuntimeComponents:
    backend_name = getattr(args, "backend", "auto")

    if backend_name == "fake":
        from .fake_model import FakeQwen3TTSModel

        model = FakeQwen3TTSModel()
        return RuntimeComponents(
            model=model,
            backend=HfModelBackend(model),
            device="cpu",
            backend_name="fake",
        )

    if backend_name == "hf":
        model, device = load_hf_model(args.model_path)
        return RuntimeComponents(
            model=model,
            backend=HfModelBackend(model),
            device=device,
            backend_name="hf",
        )

    if backend_name == "vllm":
        model, device = load_hf_model(args.model_path)

        from .vllm_model.preprocessor import Qwen3TTSPreprocessor
        from .vllm_model.backend import VllmTtsBackend

        tokenizer = _load_tokenizer(args.model_path)
        preprocessor = Qwen3TTSPreprocessor(model=model, tokenizer=tokenizer)
        backend = VllmTtsBackend(
            model=model,
            preprocessor=preprocessor,
            fallback_backend=HfModelBackend(model),
        )
        return RuntimeComponents(
            model=model,
            backend=backend,
            device=device,
            backend_name="vllm",
        )

    if backend_name == "cuda_graph":
        model, device = load_hf_model(args.model_path)
        _apply_cuda_graph_subtalker(model)

        from .vllm_model.preprocessor import Qwen3TTSPreprocessor
        from .vllm_model.backend import VllmTtsBackend

        tokenizer = _load_tokenizer(args.model_path)
        preprocessor = Qwen3TTSPreprocessor(model=model, tokenizer=tokenizer)
        backend = VllmTtsBackend(
            model=model,
            preprocessor=preprocessor,
            fallback_backend=HfModelBackend(model),
        )
        return RuntimeComponents(
            model=model,
            backend=backend,
            device=device,
            backend_name="cuda_graph",
        )

    if backend_name == "vllm_direct":
        model, device = load_hf_model(args.model_path)

        from .vllm_model.preprocessor import Qwen3TTSPreprocessor
        from .vllm_model.backend import DirectTtsBackend
        from .vllm_model.main_talker_runner import create_main_talker_runner

        tokenizer = _load_tokenizer(args.model_path)
        preprocessor = Qwen3TTSPreprocessor(model=model, tokenizer=tokenizer)

        max_seq_len = getattr(args, "max_seq_len", 4096)
        apply_cuda_graph_sub = getattr(args, "cuda_graph_subtalker", True)

        runner = create_main_talker_runner(
            model,
            max_seq_len=max_seq_len,
            max_batch_size=1,
            apply_cuda_graph_subtalker=apply_cuda_graph_sub,
        )

        backend = DirectTtsBackend(
            model=model,
            preprocessor=preprocessor,
            runner=runner,
            fallback_backend=HfModelBackend(model),
        )
        return RuntimeComponents(
            model=model,
            backend=backend,
            device=device,
            backend_name="vllm_direct",
        )

    def _args_with_backend(b):
        d = dict(vars(args))
        d["backend"] = b
        return SimpleNamespace(**d)

    try:
        return build_runtime(_args_with_backend("vllm_direct"))
    except Exception:
        try:
            return build_runtime(_args_with_backend("hf"))
        except Exception:
            return build_runtime(_args_with_backend("fake"))


def _load_tokenizer(model_path: str):
    from transformers import AutoTokenizer
    return AutoTokenizer.from_pretrained(model_path, trust_remote_code=True)


def _apply_cuda_graph_subtalker(model) -> None:
    """Apply CUDA graph sub-talker optimization to the HF model."""
    import torch

    if not torch.cuda.is_available():
        return

    hf_model = model.model if hasattr(model, "model") else model
    talker = hf_model.talker

    from .cuda_graph_subtalker import patch_code_predictor_cuda_graph

    patch_code_predictor_cuda_graph(talker, max_batch_size=1, capture=True)


def load_hf_model(model_path: str) -> tuple[Any, str]:
    import torch
    from qwen_tts import Qwen3TTSModel

    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    dtype = torch.bfloat16 if torch.cuda.is_available() else torch.float32
    attn_impl = "sdpa" if torch.cuda.is_available() else None
    model = Qwen3TTSModel.from_pretrained(
        model_path,
        device_map=device,
        dtype=dtype,
        attn_implementation=attn_impl,
    )
    return model, device


def build_codec_decoder_from_model(model: Any):
    candidate_paths = [
        ("speech_tokenizer", "decode"),
        ("speech_tokenizer", "decode_codec"),
        ("audio_tokenizer", "decode"),
        ("codec_decoder", "__call__"),
    ]

    for attr_name, method_name in candidate_paths:
        owner = getattr(model, attr_name, None)
        if owner is None:
            continue

        if method_name == "__call__" and callable(owner):
            return lambda *, codec_tokens, sample_rate: owner(codec_tokens)

        method = getattr(owner, method_name, None)
        if callable(method):
            if attr_name in {"speech_tokenizer", "audio_tokenizer"}:
                return (
                    lambda *,
                    codec_tokens,
                    sample_rate,
                    _method=method: _decode_with_tokenizer_method(_method, codec_tokens)
                )
            return lambda *, codec_tokens, sample_rate, _method=method: _method(codec_tokens)

    decode_method = getattr(model, "decode_codec_tokens", None)
    if callable(decode_method):
        return lambda *, codec_tokens, sample_rate: decode_method(codec_tokens=codec_tokens)

    return None


def _decode_with_tokenizer_method(method, codec_tokens):
    result = method([{"audio_codes": codes} for codes in codec_tokens])
    if isinstance(result, tuple) and len(result) == 2:
        wavs, _sample_rate = result
        return wavs
    return result
