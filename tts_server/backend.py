from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


AudioBatch = tuple[list[Any], int]


class TtsBackend(Protocol):
    def synthesize(
        self,
        *,
        request_id: str | None,
        text: str,
        language: str,
        voice_clone_prompt: Any,
        affect_style: dict[str, Any],
    ) -> AudioBatch:
        """Generate waveform batches for a single TTS request."""


@dataclass
class HfModelBackend:
    model: Any

    def synthesize(
        self,
        *,
        request_id: str | None,
        text: str,
        language: str,
        voice_clone_prompt: Any,
        affect_style: dict[str, Any],
    ) -> AudioBatch:
        temperature = affect_style.get("temperature", 0.9)
        top_p = affect_style.get("top_p", 1.0)
        return self.model.generate_voice_clone(
            text=text,
            language=language,
            voice_clone_prompt=voice_clone_prompt,
            temperature=temperature,
            top_p=top_p,
        )
