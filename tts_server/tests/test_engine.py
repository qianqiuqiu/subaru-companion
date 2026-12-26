import numpy as np
import pytest
from tts_server.engine import StreamingEngine, SynthesisResult
from tts_server.fake_model import FakeQwen3TTSModel


def make_engine() -> StreamingEngine:
    model = FakeQwen3TTSModel()
    return StreamingEngine(
        model=model,
        default_profile="test",
        prompt_cache={"test": "fake-prompt"},
    )


class RecordingBackend:
    def __init__(self) -> None:
        self.calls = []

    def synthesize(self, *, request_id, text, language, voice_clone_prompt, affect_style):
        self.calls.append(
            {
                "request_id": request_id,
                "text": text,
                "language": language,
                "voice_clone_prompt": voice_clone_prompt,
                "affect_style": affect_style,
            }
        )
        sr = 24000
        audio = np.zeros(sr // 8, dtype=np.float32)
        return [audio], sr


def test_synthesize_returns_pcm_chunks():
    engine = make_engine()
    result = engine.synthesize(
        text="hello world",
        profile="test",
        language="Chinese",
        affect_style={},
    )
    assert isinstance(result, SynthesisResult)
    assert result.sample_rate == 24000
    assert result.channels == 1
    assert len(result.chunks) > 0
    for chunk in result.chunks:
        assert isinstance(chunk, bytes)
        assert len(chunk) > 0


def test_synthesize_empty_text_raises():
    engine = make_engine()
    with pytest.raises(ValueError, match="empty"):
        engine.synthesize(text="", profile="test", language="Chinese", affect_style={})


def test_synthesize_unknown_profile_raises():
    engine = make_engine()
    with pytest.raises(KeyError, match="nonexistent"):
        engine.synthesize(text="hello", profile="nonexistent", language="Chinese", affect_style={})


def test_synthesize_pcm_is_valid_s16le():
    engine = make_engine()
    result = engine.synthesize(text="test", profile="test", language="Chinese", affect_style={})
    total = sum(len(c) for c in result.chunks)
    assert total > 0
    assert total % 2 == 0


def test_synthesize_uses_backend_abstraction():
    backend = RecordingBackend()
    engine = StreamingEngine(
        backend=backend,
        default_profile="test",
        prompt_cache={"test": "prompt-object"},
    )

    result = engine.synthesize(
        text="backend path",
        profile="test",
        language="Chinese",
        affect_style={"temperature": 0.5},
    )

    assert isinstance(result, SynthesisResult)
    assert len(result.chunks) > 0
    assert backend.calls == [
        {
            "request_id": None,
            "text": "backend path",
            "language": "Chinese",
            "voice_clone_prompt": "prompt-object",
            "affect_style": {"temperature": 0.5},
        }
    ]
