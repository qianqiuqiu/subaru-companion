from __future__ import annotations

import base64
import os
import subprocess
import tempfile
import wave
from contextlib import closing
from pathlib import Path

from .base import ProviderConfigurationError
from agent_runtime.tts_style import resolve_tts_style


def _estimate_wave_duration_ms(audio_bytes: bytes) -> int:
    with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as handle:
        handle.write(audio_bytes)
        temp_path = Path(handle.name)

    try:
        with closing(wave.open(str(temp_path), "rb")) as wav_file:
            frames = wav_file.getnframes()
            frame_rate = wav_file.getframerate() or 1
            return int((frames / frame_rate) * 1000)
    finally:
        temp_path.unlink(missing_ok=True)


def _escape_powershell_string(value: str) -> str:
    return value.replace("'", "''")


class WindowsTtsProvider:
    def synthesize(self, *, text: str, affect_tag: str, voice_profile: dict) -> dict:
        if not text.strip():
            raise ProviderConfigurationError("tts", "没有可播报的文本。")

        import sys
        if sys.platform != "win32":
            raise ProviderConfigurationError(
                "tts",
                "Windows TTS (System.Speech) 仅在 Windows 平台可用。"
                "请在设置中配置 Qwen 实时语音或本地 TTS 服务。",
            )

        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as handle:
            target_path = Path(handle.name)

        try:
            style = resolve_tts_style(affect_tag, voice_profile)
            preferred_voice = _escape_powershell_string(voice_profile.get("preferred_voice", ""))
            rate = style["windows_rate"]
            volume = style["windows_volume"]
            script = "; ".join(
                [
                    "Add-Type -AssemblyName System.Speech",
                    "$speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer",
                    (
                        f"if ('{preferred_voice}'.Length -gt 0) "
                        f"{{ try {{ $speaker.SelectVoice('{preferred_voice}') }} catch {{ }} }}"
                    ),
                    f"$speaker.Rate = {rate}",
                    f"$speaker.Volume = {volume}",
                    f"$speaker.SetOutputToWaveFile('{_escape_powershell_string(str(target_path))}')",
                    f"$speaker.Speak('{_escape_powershell_string(text)}')",
                    "$speaker.Dispose()",
                ]
            )
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", script],
                check=True,
                capture_output=True,
                text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            audio_bytes = target_path.read_bytes()
        except Exception as exc:  # pragma: no cover - depends on host Windows audio stack.
            raise ProviderConfigurationError(
                "tts",
                f"Windows TTS 播报失败：{exc}",
            ) from exc
        finally:
            if target_path.exists():
                try:
                    os.unlink(target_path)
                except OSError:
                    pass

        return {
            "audio_base64": base64.b64encode(audio_bytes).decode("ascii"),
            "duration_ms": _estimate_wave_duration_ms(audio_bytes),
            "affect_tag": affect_tag,
        }
