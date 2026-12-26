import pytest
from unittest.mock import patch
from agent_runtime.sidecar import SidecarManager


def test_is_remote_for_non_localhost():
    mgr = SidecarManager(ws_url="ws://192.168.1.100:9100", model_path="x", profiles_dir="x", default_profile="x")
    assert mgr.is_remote() is True


def test_is_not_remote_for_localhost():
    mgr = SidecarManager(ws_url="ws://localhost:9100", model_path="x", profiles_dir="x", default_profile="x")
    assert mgr.is_remote() is False


def test_is_not_remote_for_127():
    mgr = SidecarManager(ws_url="ws://127.0.0.1:9100", model_path="x", profiles_dir="x", default_profile="x")
    assert mgr.is_remote() is False


def test_build_command_python():
    """In dev mode (no bundled exe), uses python -m tts_server."""
    with patch("agent_runtime.sidecar._find_bundled_tts_exe", return_value=None):
        mgr = SidecarManager(
            ws_url="ws://localhost:9100",
            model_path="/models/qwen",
            profiles_dir="/data/profiles",
            default_profile="base_cn16",
            python_executable="/usr/bin/python3",
        )
    cmd = mgr._build_command()
    assert cmd[0] == "/usr/bin/python3"
    assert cmd[1:3] == ["-m", "tts_server"]
    assert "--model-path" in cmd
    assert "/models/qwen" in cmd
    assert "--port" in cmd


def test_build_command_bundled_exe():
    """When a bundled exe is found, uses it directly without python -m."""
    with patch("agent_runtime.sidecar._find_bundled_tts_exe", return_value="/app/tts/tts_server/tts_server"):
        mgr = SidecarManager(
            ws_url="ws://localhost:9100",
            model_path="/models/qwen",
            profiles_dir="/data/profiles",
            default_profile="base_cn16",
        )
    cmd = mgr._build_command()
    assert cmd[0] == "/app/tts/tts_server/tts_server"
    assert "-m" not in cmd
    assert "--model-path" in cmd
    assert "/models/qwen" in cmd


def test_shutdown_without_process_is_noop():
    mgr = SidecarManager(ws_url="ws://localhost:9100", model_path="x", profiles_dir="x", default_profile="x")
    mgr.shutdown()  # should not raise
