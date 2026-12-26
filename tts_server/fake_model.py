from __future__ import annotations

import numpy as np


class FakeQwen3TTSModel:
    """Mimics Qwen3TTSModel for testing/dev without GPU."""

    def generate_voice_clone(self, *, text, language, voice_clone_prompt, **kwargs):
        sr = 24000
        duration = max(0.5, len(text) / 20.0)
        t = np.linspace(0, duration, int(sr * duration), endpoint=False)
        wav = (0.1 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
        return [wav], sr
