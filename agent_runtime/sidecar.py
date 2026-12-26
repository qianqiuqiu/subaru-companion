from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


def _find_bundled_tts_exe() -> str | None:
    """Return the path to a bundled tts_server executable, or None."""
    # 1. Explicit env var (set by Electron main process).
    explicit = os.getenv("AWA_TTS_BUNDLED_EXE")
    if explicit and Path(explicit).is_file():
        return explicit

    # 2. When agent_runtime itself is a PyInstaller bundle, the tts_server exe
    #    is placed alongside it:  <resources>/tts/tts_server/tts_server[.exe]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        base = Path(meipass).parent
    else:
        base = None

    # 3. Also check relative to the running executable (covers both PyInstaller
    #    onefile and Electron extraResources layouts).
    exe_dir = Path(sys.executable).resolve().parent
    candidates: list[Path] = []
    if base:
        candidates.append(base / "tts" / "tts_server" / "tts_server")
    candidates.append(exe_dir / "tts" / "tts_server" / "tts_server")
    # Windows variant
    candidates.append(exe_dir / "tts" / "tts_server" / "tts_server.exe")
    if base:
        candidates.append(base / "tts" / "tts_server" / "tts_server.exe")

    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)

    return None


class SidecarManager:
    def __init__(
        self,
        *,
        ws_url: str,
        model_path: str,
        profiles_dir: str,
        default_profile: str,
        backend: str = "vllm_direct",
        python_executable: str | None = None,
    ) -> None:
        self._ws_url = ws_url
        self._model_path = model_path
        self._profiles_dir = profiles_dir
        self._default_profile = default_profile
        self._backend = backend
        self._python_executable = python_executable or os.getenv("AWA_TTS_PYTHON") or sys.executable
        self._bundled_exe = _find_bundled_tts_exe()
        self._process: subprocess.Popen | None = None

        parsed = urlparse(ws_url)
        self._host = parsed.hostname or "localhost"
        self._port = parsed.port or 9100

    def is_remote(self) -> bool:
        return self._host not in ("localhost", "127.0.0.1", "::1")

    def _build_command(self) -> list[str]:
        common_args = [
            "--host", "0.0.0.0",
            "--port", str(self._port),
            "--model-path", self._model_path,
            "--profiles-dir", self._profiles_dir,
            "--default-profile", self._default_profile,
            "--backend", self._backend,
        ]
        if self._bundled_exe:
            logger.info("Using bundled tts_server: %s", self._bundled_exe)
            return [self._bundled_exe, *common_args]
        return [self._python_executable, "-m", "tts_server", *common_args]

    def _health_check(self) -> bool:
        try:
            from websocket import create_connection
            ws = create_connection(self._ws_url, timeout=3)
            ws.send(json.dumps({"type": "ping"}))
            raw = json.loads(ws.recv())
            ws.close()
            return raw.get("type") == "pong"
        except Exception:
            return False

    def ensure_running(self, timeout_seconds: float = 30.0) -> None:
        if self.is_remote():
            if not self._health_check():
                logger.warning("Remote TTS server at %s is not responding.", self._ws_url)
            return

        if self._health_check():
            logger.info("TTS server already running at %s", self._ws_url)
            return

        cmd = self._build_command()
        logger.info("Starting TTS sidecar: %s", " ".join(cmd))
        self._process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                stderr = (self._process.stderr.read() or b"").decode(errors="replace")
                raise RuntimeError(f"TTS sidecar exited prematurely: {stderr[:500]}")
            if self._health_check():
                logger.info("TTS sidecar ready at %s", self._ws_url)
                return
            time.sleep(1.0)

        raise TimeoutError(f"TTS sidecar did not become ready within {timeout_seconds}s")

    def shutdown(self) -> None:
        if self._process is None:
            return
        logger.info("Shutting down TTS sidecar (pid=%d)", self._process.pid)
        self._process.terminate()
        try:
            self._process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait(timeout=3)
        self._process = None

    def is_healthy(self) -> bool:
        return self._health_check()
