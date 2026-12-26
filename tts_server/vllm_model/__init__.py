import importlib.util

from .backend import DirectTtsBackend, VllmTtsBackend
from .config import VllmEngineConfig
from .plugin import Qwen3TTSForVLLM
from .preprocessor import PrefillPayload, Qwen3TTSPreprocessor
from .runner import AsyncEngineRunner, create_vllm_runner
from .sequence_state import SequenceState, SequenceStateStore, get_default_sequence_store


def patch_qwen3tts_config() -> None:
    """Monkey-patch Qwen3TTSConfig.get_text_config to return talker_config.

    vLLM's ``ModelConfig`` calls ``config.get_text_config()`` and expects the
    result to have ``hidden_size``, ``num_attention_heads``, etc.  The default
    ``PretrainedConfig.get_text_config()`` returns *self* because
    ``Qwen3TTSConfig`` does not have a ``text_config`` attribute — but the
    top-level config has no ``hidden_size``.  ``talker_config`` does.
    """
    try:
        from qwen_tts.core.models.configuration_qwen3_tts import Qwen3TTSConfig
    except ImportError:
        return

    if getattr(Qwen3TTSConfig, "_vllm_patched", False):
        return

    def _get_text_config(self, **kwargs):
        return self.talker_config

    Qwen3TTSConfig.get_text_config = _get_text_config
    Qwen3TTSConfig._vllm_patched = True


def register_qwen3_tts_model() -> bool:
    if importlib.util.find_spec("vllm") is None:
        return False

    patch_qwen3tts_config()

    from vllm import ModelRegistry

    ModelRegistry.register_model(
        "Qwen3TTSForConditionalGeneration",
        "tts_server.vllm_model.plugin:Qwen3TTSForVLLM",
    )
    return True


__all__ = [
    "DirectTtsBackend",
    "PrefillPayload",
    "Qwen3TTSForVLLM",
    "Qwen3TTSPreprocessor",
    "SequenceState",
    "SequenceStateStore",
    "get_default_sequence_store",
    "AsyncEngineRunner",
    "VllmEngineConfig",
    "VllmTtsBackend",
    "create_vllm_runner",
    "patch_qwen3tts_config",
    "register_qwen3_tts_model",
]


def get_cuda_graph_subtalker():
    """Lazy import to avoid CUDA init at module load time."""
    from ..cuda_graph_subtalker import (
        CUDAGraphSubTalkerRunner,
        patch_code_predictor_cuda_graph,
    )
    return CUDAGraphSubTalkerRunner, patch_code_predictor_cuda_graph
