# -*- mode: python ; coding: utf-8 -*-
#
# PyInstaller spec for tts_server (GPU-only, minimal packaging).
#
# Build:
#   uv run --python 3.12 pyinstaller --noconfirm \
#       --distpath build/pyinstaller/dist \
#       --workpath build/pyinstaller/work \
#       tts_server/packaging/tts_server.spec
#
# The bundled exe expects:
#   tts_server --model-path /path/to/Qwen3-TTS --port 9100
#
# Voice profiles are bundled from agent_runtime/character/voices/.

from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules, collect_dynamic_libs

project_root = Path(SPECPATH).resolve().parents[1]
tts_root = project_root / "tts_server"
voices_root = project_root / "agent_runtime" / "character" / "voices"

# ---------------------------------------------------------------------------
# Torch size reduction: exclude modules that the TTS server never uses.
# This saves ~800 MB from the bundled binary.
# ---------------------------------------------------------------------------
TORCH_EXCLUDES = [
    # Distributed / multi-GPU (not used, single-GPU inference only)
    "torch.distributed",
    "torch._C._distributed_c10d",
    "torch.nn.parallel",
    # Dynamo / Inductor / compiler stack (not used at inference)
    "torch._dynamo",
    "torch._inductor",
    "torch._functorch",
    "torch.compiler",
    # ONNX export (not used)
    "torch.onnx",
    # Profiling / debug tools
    "torch.utils.tensorboard",
    "torch.utils.bottleneck",
    "torch.utils.benchmark",
    "torch.testing",
    # Quantization (model uses bfloat16, no int8)
    "torch.ao",
    "torch.quantization",
    # Misc
    "torch.package",
    "torch.fx",
    "torch.export",
]

# Other big packages we do not need
GENERAL_EXCLUDES = [
    # vLLM runtime — vllm_direct backend is custom SDPA, doesn't use vllm lib
    "vllm",
    # Caffe2 / legacy
    "caffe2",
    # Triton compiler (only needed by torch._inductor)
    "triton",
    # Test frameworks
    "pytest",
    "pytest_asyncio",
    "_pytest",
    # Interactive / notebook
    "IPython",
    "jupyter",
    "notebook",
    "matplotlib",
    # Unused HF components
    "transformers.agents",
    "transformers.generation.beam_search",
    "transformers.onnx",
    "transformers.training_args",
    "transformers.trainer",
    "transformers.pipelines",
    "transformers.data",
    # Unused audio
    "torchaudio",
    "torchvision",
]

ALL_EXCLUDES = TORCH_EXCLUDES + GENERAL_EXCLUDES

# ---------------------------------------------------------------------------
# Hidden imports: modules that PyInstaller cannot detect via static analysis.
# ---------------------------------------------------------------------------
hiddenimports = [
    # tts_server core
    "tts_server",
    "tts_server.__main__",
    "tts_server.engine",
    "tts_server.server",
    "tts_server.runtime",
    "tts_server.profiles",
    "tts_server.backend",
    "tts_server.protocol",
    "tts_server.fake_model",
    "tts_server.fast_subtalker",
    "tts_server.cuda_graph_subtalker",
    "tts_server.streaming_decode",
    # vllm_model subpackage (vllm_direct backend uses main_talker_runner etc.)
    "tts_server.vllm_model",
    "tts_server.vllm_model.backend",
    "tts_server.vllm_model.preprocessor",
    "tts_server.vllm_model.main_talker_runner",
    "tts_server.vllm_model.config",
    "tts_server.vllm_model.sequence_state",
    # ML dependencies
    "qwen_tts",
    "torch",
    "torch.nn",
    "torch.nn.functional",
    "torch.cuda",
    "numpy",
    "librosa",
    "librosa.effects",
    "soundfile",
    "websockets",
    "websockets.server",
    "websockets.asyncio",
    "websockets.asyncio.server",
    # Transformers (HF model loading)
    "transformers",
    "transformers.cache_utils",
    "transformers.models.auto",
    "safetensors",
    "safetensors.torch",
    "accelerate",
]

# Collect all submodules for packages with complex internal imports
hiddenimports += collect_submodules("qwen_tts")

# ---------------------------------------------------------------------------
# Data files: bundle voice profiles so the exe works out-of-the-box.
# ---------------------------------------------------------------------------
datas = []
if voices_root.exists():
    datas.append(
        (str(voices_root), "voices")
    )

# ---------------------------------------------------------------------------
# Collect torch CUDA binaries (libcudart, libcublas, etc.)
# PyInstaller may miss these since they're loaded at runtime via ctypes.
# ---------------------------------------------------------------------------
torch_binaries = collect_dynamic_libs("torch")

# Filter out CUDA libraries we don't need to save space.
# Keep: cudart, cublas, cublasLt, cufft, cudnn (needed for SDPA)
# Remove: cusolver, cusparse, curand, nccl, nvrtc, nvjitlink, nvfatbin
CUDA_KEEP_PATTERNS = [
    "cudart", "cublas", "cufft", "cudnn",
    # Core torch libs (not CUDA-specific)
    "torch", "c10", "caffe2",  # caffe2 .so is part of torch core, not the python module
    "gomp", "shm", "nvtool",
]
CUDA_REMOVE_PATTERNS = [
    "cusolver", "cusparse", "curand",
    "nccl", "nvrtc", "nvjitlink", "nvfatbin",
]


def should_keep_binary(path_str):
    """Return True if this binary should be kept in the bundle."""
    name = Path(path_str).name.lower()
    for pat in CUDA_REMOVE_PATTERNS:
        if pat in name:
            return False
    return True


filtered_binaries = [
    (src, dst) for src, dst in torch_binaries if should_keep_binary(src)
]

# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------
a = Analysis(
    [str(tts_root / "__main__.py")],
    pathex=[str(project_root)],
    binaries=filtered_binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=ALL_EXCLUDES,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="tts_server",
    debug=False,
    bootloader_ignore_signals=False,
    strip=True,       # Strip debug symbols (~10% size reduction)
    upx=True,          # UPX compression where applicable
    upx_exclude=[
        # UPX can corrupt some CUDA/torch libs — skip them
        "libcudart*",
        "libcublas*",
        "libcudnn*",
        "libtorch*",
        "libc10*",
    ],
    console=True,
)
