# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules

project_root = Path(SPECPATH).resolve().parents[1]
agent_root = project_root / "agent_runtime"
knowledge_root = project_root / "knowledge"

a = Analysis(
    [str(agent_root / "main.py")],
    pathex=[str(project_root)],
    binaries=[],
    datas=[
        (str(agent_root / "character" / "awa_subaru.json"), "agent_runtime/character"),
        (str(knowledge_root), "knowledge"),
    ],
    hiddenimports=collect_submodules("chromadb") + [
        "agent_runtime.app",
        "agent_runtime.graph.app",
        "agent_runtime.protocol.server",
        "dashscope",
        "dashscope.audio.asr",
        "dashscope.audio.qwen_tts_realtime",
        "anthropic",
        "agent_runtime.providers.anthropic",
        "agent_runtime.providers.dashscope_asr",
        "agent_runtime.providers.qwen_realtime_tts",
        "agent_runtime.providers.qwen_local_tts",
        "agent_runtime.providers.openai",
        "agent_runtime.providers.self_hosted",
        "agent_runtime.providers.windows_tts",
        "agent_runtime.providers.fallback",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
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
    name="agent_runtime",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)
