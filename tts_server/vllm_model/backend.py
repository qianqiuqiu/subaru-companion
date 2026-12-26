from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Iterator

import numpy as np

from ..backend import TtsBackend
from .preprocessor import Qwen3TTSPreprocessor, PrefillPayload

logger = logging.getLogger(__name__)


DEFAULT_BUFFER_FRAMES = 8


@dataclass
class DirectTtsBackend:
    """TTS backend using MainTalkerRunner with direct SDPA-based KV cache.

    This backend drives the 28-layer main talker directly with manual KV cache
    management, bypassing HF generate() for the main talker while still using
    the HF sub-talker (optionally with CUDA graph acceleration).
    """

    model: Any                          # Qwen3TTSModel wrapper or HF model
    preprocessor: Qwen3TTSPreprocessor
    runner: Any                         # MainTalkerRunner
    fallback_backend: TtsBackend | None = None
    enable_hf_fallback: bool = True
    sample_rate: int = 24000

    def _get_speech_tokenizer(self) -> Any:
        if hasattr(self.model, "model"):
            return self.model.model.speech_tokenizer
        return getattr(self.model, "speech_tokenizer", None)

    def _decode_frames(
        self,
        codec_frames: list[list[int]],
        ref_code: Any | None,
    ) -> tuple[list[Any], int]:
        """Decode codec frames to audio waveforms."""
        import torch

        speech_tok = self._get_speech_tokenizer()
        if speech_tok is None:
            raise RuntimeError("No speech tokenizer available for codec decoding")

        device = next(self.runner._talker.parameters()).device

        # Stack frames into [T, 16] tensor
        codes_tensor = torch.tensor(codec_frames, device=device, dtype=torch.long)

        if ref_code is not None:
            ref_code_t = ref_code.to(device) if hasattr(ref_code, 'to') else torch.tensor(ref_code, device=device)
            if ref_code_t.dim() == 1:
                ref_code_t = ref_code_t.unsqueeze(-1)
            full_codes = torch.cat([ref_code_t, codes_tensor], dim=0)
        else:
            full_codes = codes_tensor

        wavs, sr = speech_tok.decode([{"audio_codes": full_codes}])
        wav = wavs[0]

        # Trim ref portion
        if ref_code is not None and full_codes.shape[0] > 0:
            ref_len = ref_code_t.shape[0] if hasattr(ref_code_t, 'shape') else len(ref_code)
            total_len = full_codes.shape[0]
            cut = int(ref_len / total_len * wav.shape[0])
            wav = wav[cut:]

        if hasattr(wav, 'cpu'):
            wav = wav.cpu().numpy()

        return [wav], sr

    def _get_ref_code(self, vcp: Any) -> Any:
        if not isinstance(vcp, dict):
            return None
        ref_codes = vcp.get("ref_code")
        if isinstance(ref_codes, list) and ref_codes and ref_codes[0] is not None:
            return ref_codes[0]
        return None

    def synthesize(
        self,
        *,
        request_id: str | None,
        text: str,
        language: str,
        voice_clone_prompt: Any,
        affect_style: dict[str, Any],
    ):
        """Non-streaming synthesis using the direct main talker runner."""
        seq_id = request_id or "anonymous-seq"

        try:
            payload = self.preprocessor.prepare_inputs(
                request_id=seq_id,
                text=text,
                language=language,
                voice_clone_prompt=voice_clone_prompt,
            )

            codec_frames, _ = self.runner.generate(
                inputs_embeds=payload.inputs_embeds,
                attention_mask=payload.attention_mask,
                trailing_text_hidden=payload.trailing_text_hidden,
                tts_pad_embed=payload.tts_pad_embed,
                temperature=affect_style.get("temperature", 0.9),
                top_p=affect_style.get("top_p", 1.0),
                top_k=affect_style.get("top_k", 50),
                repetition_penalty=affect_style.get("repetition_penalty", 1.05),
            )

            if not codec_frames:
                raise RuntimeError("No codec frames generated")

            ref_code = self._get_ref_code(payload.voice_clone_prompt)
            return self._decode_frames(codec_frames, ref_code)

        except Exception as exc:
            logger.warning("Direct runner failed for %s: %s", seq_id, exc)
            if self.fallback_backend is not None and self.enable_hf_fallback:
                return self.fallback_backend.synthesize(
                    request_id=seq_id,
                    text=text,
                    language=language,
                    voice_clone_prompt=voice_clone_prompt,
                    affect_style=affect_style,
                )
            raise

    def synthesize_streaming(
        self,
        *,
        request_id: str | None,
        text: str,
        language: str,
        voice_clone_prompt: Any,
        affect_style: dict[str, Any],
    ) -> Iterator[tuple[np.ndarray, int]]:
        """Streaming synthesis: yields (pcm_float32, sample_rate) tuples.

        All codec frames are accumulated and decoded in a single pass to avoid
        boundary artifacts from independent chunk decoding through the neural
        codec (which uses overlapping windows internally).
        """
        seq_id = request_id or "anonymous-seq"
        payload = self.preprocessor.prepare_inputs(
            request_id=seq_id,
            text=text,
            language=language,
            voice_clone_prompt=voice_clone_prompt,
        )

        ref_code = self._get_ref_code(payload.voice_clone_prompt)

        all_frames: list[list[int]] = []

        for frame in self.runner.generate_streaming(
            inputs_embeds=payload.inputs_embeds,
            attention_mask=payload.attention_mask,
            trailing_text_hidden=payload.trailing_text_hidden,
            tts_pad_embed=payload.tts_pad_embed,
            temperature=affect_style.get("temperature", 0.9),
            top_p=affect_style.get("top_p", 1.0),
            top_k=affect_style.get("top_k", 50),
            repetition_penalty=affect_style.get("repetition_penalty", 1.05),
        ):
            all_frames.append(frame)

        if all_frames:
            wavs, sr = self._decode_frames(all_frames, ref_code)
            for wav in wavs:
                yield wav, sr


@dataclass
class VllmTtsBackend:
    """TTS backend using a manual streaming decode loop.

    Falls back to an HF backend when streaming decode is not available.
    """

    model: Any                          # Qwen3TTSForConditionalGeneration
    preprocessor: Qwen3TTSPreprocessor
    fallback_backend: TtsBackend | None = None
    enable_hf_fallback: bool = True

    def synthesize(
        self,
        *,
        request_id: str | None,
        text: str,
        language: str,
        voice_clone_prompt: Any,
        affect_style: dict[str, Any],
    ):
        """Non-streaming synthesis (collects all chunks)."""
        from ..streaming_decode import StreamingDecodeLoop

        seq_id = request_id or "anonymous-seq"

        try:
            payload = self.preprocessor.prepare_inputs(
                request_id=seq_id,
                text=text,
                language=language,
                voice_clone_prompt=voice_clone_prompt,
            )
            loop = StreamingDecodeLoop(
                model=self.model,
                codec_decoder=None,
                sample_rate=24000,
            )
            return loop.generate_all(payload, affect_style, original_prompt=voice_clone_prompt)
        except Exception as exc:
            logger.warning("Streaming decode failed for %s: %s", seq_id, exc)
            if self.fallback_backend is not None and self.enable_hf_fallback:
                return self.fallback_backend.synthesize(
                    request_id=seq_id,
                    text=text,
                    language=language,
                    voice_clone_prompt=voice_clone_prompt,
                    affect_style=affect_style,
                )
            raise

    def synthesize_streaming(
        self,
        *,
        request_id: str | None,
        text: str,
        language: str,
        voice_clone_prompt: Any,
        affect_style: dict[str, Any],
    ) -> Iterator[tuple[np.ndarray, int]]:
        """Streaming synthesis: yields (pcm_float32, sample_rate) tuples."""
        from ..streaming_decode import StreamingDecodeLoop

        seq_id = request_id or "anonymous-seq"
        payload = self.preprocessor.prepare_inputs(
            request_id=seq_id,
            text=text,
            language=language,
            voice_clone_prompt=voice_clone_prompt,
        )
        loop = StreamingDecodeLoop(
            model=self.model,
            codec_decoder=None,
            sample_rate=24000,
        )
        yield from loop.generate_streaming(payload, affect_style, original_prompt=voice_clone_prompt)
