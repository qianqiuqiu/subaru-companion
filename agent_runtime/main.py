from __future__ import annotations

import os
import sys
from pathlib import Path

from agent_runtime.app import AgentRuntimeApp
from agent_runtime.protocol import AgentRuntimeServer


def _resolve_paths() -> tuple[str, str]:
    data_directory = os.getenv("AWA_SUBARU_DATA_DIR", ".awa-subaru")
    # In PyInstaller bundled mode, _MEIPASS points to the temp directory
    # where data files are extracted; fall back to cwd for dev mode.
    default_root = getattr(sys, "_MEIPASS", None) or str(Path.cwd())
    agent_root = Path(os.getenv("AWA_SUBARU_AGENT_ROOT", default_root))
    knowledge_base_path = str((agent_root / "knowledge").resolve())
    return data_directory, knowledge_base_path


def main() -> int:
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    data_directory, knowledge_base_path = _resolve_paths()
    app = AgentRuntimeApp(
        data_directory=data_directory,
        knowledge_base_path=knowledge_base_path,
    )
    server = AgentRuntimeServer(app=app)

    # Start debug dashboard on a background thread (http://127.0.0.1:19815)
    debug_port = int(os.getenv("AWA_DEBUG_PORT", "19815"))
    if os.getenv("AWA_DEBUG_DISABLE", "1") != "1":
        try:
            from agent_runtime.debug.server import start_debug_server
            start_debug_server(app.memory_repository, port=debug_port)
            sys.stderr.write(f"[DEBUG] Memory dashboard: http://127.0.0.1:{debug_port}\n")
        except Exception as exc:
            sys.stderr.write(f"[DEBUG] Dashboard failed to start: {exc}\n")

    for output_line in server.handle_input_lines(sys.stdin):
        sys.stdout.write(output_line)
        sys.stdout.flush()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
