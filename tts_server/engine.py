from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from .backend import HfModelBackend, TtsBackend


SYNTHESIS_TIMEOUT_SECONDS = 60


@dataclass
class SynthesisResult:
    sample_rate: int
    channels: int
    chunks: list[bytes]


def _float32_to_pcm_s16le(audio: np.ndarray) -> bytes:
    clipped = np.clip(audio, -1.0, 1.0)
    pcm = (clipped * 32767).astype(np.int16)
    return pcm.tobytes()


def _apply_speed_factor(audio: np.ndarray, sr: int, speed_factor: float) -> np.ndarray:
    if speed_factor == 1.0:
        return audio
    try:
        import librosa
        return librosa.effects.time_stretch(audio, rate=speed_factor)
    except ImportError:
        return audio


def _apply_pitch_shift(audio: np.ndarray, sr: int, semitones: float) -> np.ndarray:
    if semitones == 0.0:
        return audio
    try:
        import librosa
        return librosa.effects.pitch_shift(audio, sr=sr, n_steps=semitones)
    except ImportError:
        return audio


def _chunk_pcm(pcm_bytes: bytes, chunk_duration_ms: int, sample_rate: int, channels: int) -> list[bytes]:
    bytes_per_sample = 2 * channels
    samples_per_chunk = int(sample_rate * chunk_duration_ms / 1000)
    chunk_size = samples_per_chunk * bytes_per_sample
    if chunk_size <= 0:
        return [pcm_bytes] if pcm_bytes else []
    chunks = []
    for offset in range(0, len(pcm_bytes), chunk_size):
        chunk = pcm_bytes[offset : offset + chunk_size]
        if chunk:
            chunks.append(chunk)
    return chunks


class StreamingEngine:
    CHUNK_DURATION_MS = 2000

    def __init__(
        self,
        *,
        model: Any | None = None,
        backend: TtsBackend | None = None,
        default_profile: str,
        prompt_cache: dict[str, Any],
    ) -> None:
        if backend is None:
            if model is None:
                raise ValueError("StreamingEngine requires either a model or a backend.")
            backend = HfModelBackend(model)

        self._model = model
        self._backend = backend
        self._default_profile = default_profile
        self._prompt_cache = prompt_cache

    def synthesize(
        self,
        *,
        request_id: str | None = None,
        text: str,
        profile: str,
        language: str,
        affect_style: dict,
    ) -> SynthesisResult:
        if not text.strip():
            raise ValueError("Text must not be empty.")
        if profile not in self._prompt_cache:
            raise KeyError(f"Profile not found: {profile}")

        voice_clone_prompt = self._prompt_cache[profile]

        speed_factor = float(affect_style.get("speed_factor", 1.0))
        pitch_semitones = float(affect_style.get("pitch_semitones", 0.0))

        wavs, sample_rate = self._backend.synthesize(
            request_id=request_id,
            text=text,
            language=language,
            voice_clone_prompt=voice_clone_prompt,
            affect_style=affect_style,
        )

        audio = wavs[0]

        if speed_factor != 1.0:
            audio = _apply_speed_factor(audio, sample_rate, speed_factor)
        if pitch_semitones != 0.0:
            audio = _apply_pitch_shift(audio, sample_rate, pitch_semitones)

        pcm_bytes = _float32_to_pcm_s16le(audio)
        chunks = _chunk_pcm(pcm_bytes, self.CHUNK_DURATION_MS, sample_rate, channels=1)

        return SynthesisResult(sample_rate=sample_rate, channels=1, chunks=chunks)

    def synthesize_streaming(
        self,
        *,
        request_id: str | None = None,
        text: str,
        profile: str,
        language: str,
        affect_style: dict,
    ):
        """Yield ``SynthesisResult`` objects as audio is generated.

        Each result contains one or more PCM chunks from a single decode
        buffer flush.  The backend must implement ``synthesize_streaming``.
        """
        if not text.strip():
            raise ValueError("Text must not be empty.")
        if profile not in self._prompt_cache:
            raise KeyError(f"Profile not found: {profile}")

        voice_clone_prompt = self._prompt_cache[profile]

        stream_method = getattr(self._backend, "synthesize_streaming", None)
        if stream_method is None:
            # Fallback: non-streaming
            yield self.synthesize(
                request_id=request_id,
                text=text,
                profile=profile,
                language=language,
                affect_style=affect_style,
            )
            return

        for audio, sample_rate in stream_method(
            request_id=request_id,
            text=text,
            language=language,
            voice_clone_prompt=voice_clone_prompt,
            affect_style=affect_style,
        ):
            pcm_bytes = _float32_to_pcm_s16le(audio)
            chunks = _chunk_pcm(pcm_bytes, self.CHUNK_DURATION_MS, sample_rate, channels=1)
            yield SynthesisResult(sample_rate=sample_rate, channels=1, chunks=chunks)
