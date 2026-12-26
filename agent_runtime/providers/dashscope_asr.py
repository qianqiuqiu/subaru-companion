from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .base import ProviderConfigurationError

try:
    import dashscope
    from dashscope.audio.asr import Recognition, RecognitionCallback
except ImportError:  # pragma: no cover
    dashscope = None  # type: ignore[assignment]
    Recognition = None  # type: ignore[assignment,misc]
    RecognitionCallback = None  # type: ignore[assignment,misc]

logger = logging.getLogger(__name__)

# MIME types that need container-to-WAV conversion via ffmpeg.
# WebM/OGG containers with Opus codec cannot be sent directly to DashScope —
# the SDK expects raw codec streams or WAV, not Matroska/OGG containers.
_NEEDS_CONVERSION = {"audio/webm", "audio/ogg", "audio/opus"}


def _convert_to_wav(src_path: str, sample_rate: int = 16000) -> str | None:
    """Convert audio file to 16-bit mono WAV using ffmpeg. Returns WAV path or None."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    wav_path = src_path + ".wav"
    try:
        subprocess.run(
            [ffmpeg, "-y", "-i", src_path,
             "-ar", str(sample_rate), "-ac", "1", "-f", "wav", wav_path],
            capture_output=True, timeout=10, check=True,
        )
        return wav_path
    except (subprocess.SubprocessError, OSError) as exc:
        logger.warning("ffmpeg conversion failed: %s", exc)
        return None


class DashScopeAsrProvider:
    """ASR provider using DashScope Paraformer (paraformer-realtime-v2)."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str = "paraformer-realtime-v2",
        sample_rate: int = 16000,
    ) -> None:
        if Recognition is None:
            raise ProviderConfigurationError(
                "asr",
                "dashscope package is not installed. Install it with: pip install dashscope",
            )

        resolved_key = (api_key or os.getenv("DASHSCOPE_API_KEY", "")).strip()
        if not resolved_key:
            raise ProviderConfigurationError(
                "asr", "DASHSCOPE_API_KEY is required for DashScope ASR."
            )

        self._api_key = resolved_key
        self._model = model
        self._sample_rate = sample_rate

    def transcribe(self, audio_bytes: bytes, mime_type: str | None = None) -> str:
        if not audio_bytes:
            return ""

        tmp_path: str | None = None
        wav_path: str | None = None
        try:
            mime_base = (mime_type or "").split(";")[0].strip().lower()

            # Choose temp-file suffix based on input format
            suffix = ".wav" if mime_base == "audio/wav" else ".webm"
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                tmp.write(audio_bytes)
                tmp_path = tmp.name

            # WAV can be sent directly; WebM/OGG/Opus need ffmpeg conversion
            if mime_base == "audio/wav":
                call_path = tmp_path
                call_format = "wav"
            elif mime_base in _NEEDS_CONVERSION or not mime_type:
                wav_path = _convert_to_wav(tmp_path, self._sample_rate)
                if wav_path:
                    call_path = wav_path
                    call_format = "wav"
                else:
                    call_path = tmp_path
                    call_format = "wav"  # fallback — hope for the best
            else:
                call_path = tmp_path
                call_format = "wav"

            dashscope.api_key = self._api_key
            recognition = Recognition(
                model=self._model,
                callback=RecognitionCallback(),
                format=call_format,
                sample_rate=self._sample_rate,
            )
            result = recognition.call(call_path)
            if result is None:
                return ""

            sentence = result.get_sentence()
            if sentence and isinstance(sentence, list):
                return " ".join(s.get("text", "") for s in sentence).strip()
            if sentence and isinstance(sentence, dict):
                return (sentence.get("text") or "").strip()
            return ""
        finally:
            for p in (tmp_path, wav_path):
                if p:
                    try:
                        Path(p).unlink(missing_ok=True)
                    except OSError:
                        pass
