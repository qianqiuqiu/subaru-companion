"""
ASR E2E Tests — simulate the full voice input pipeline:
  audio bytes → ASR transcription → LLM reply → TTS → emitted events

Tests cover:
  1. Happy path: audio input transcribed and processed through full graph
  2. ASR returns empty transcript → recoverable error
  3. ASR provider raises exception → error propagated
  4. MissingAsrProvider → settings_needed event emitted
  5. Audio input with pre-existing speech transcript → ASR skipped
  6. Streaming turn with audio input
  7. DashScope ASR provider mime type mapping
  8-10. Various audio + text precedence scenarios
  11-13. Screenshot + voice combined scenarios (visual + ASR → LLM → TTS)
"""
import base64

from agent_runtime.app import AgentRuntimeApp
from agent_runtime.providers.base import ProviderConfigurationError, TtsStreamSession
from agent_runtime.providers.fallback import MissingAsrProvider
from agent_runtime.providers.dashscope_asr import _NEEDS_CONVERSION


# ---------------------------------------------------------------------------
# Fake providers for isolated testing
# ---------------------------------------------------------------------------

class FakeAsrProvider:
    """Returns a fixed transcript for any audio input."""

    def __init__(self, transcript: str = "你好，晚上好") -> None:
        self._transcript = transcript
        self.calls: list[dict] = []

    def transcribe(self, audio_bytes: bytes, mime_type: str | None = None) -> str:
        self.calls.append({"audio_bytes": audio_bytes, "mime_type": mime_type})
        return self._transcript


class EmptyAsrProvider:
    """Simulates ASR returning empty text (unintelligible audio)."""

    def transcribe(self, audio_bytes: bytes, mime_type: str | None = None) -> str:
        return ""


class FailingAsrProvider:
    """Simulates a transient ASR failure."""

    def transcribe(self, audio_bytes: bytes, mime_type: str | None = None) -> str:
        raise RuntimeError("ASR service temporarily unavailable")


class FakeChatProvider:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def generate_reply(
        self, *, utterance, context_events, character, memory_snapshot,
        retrieval_context, emotion_state, **kwargs,
    ) -> dict:
        self.calls.append({"utterance": utterance})
        return {
            "text": f"收到：{utterance['text']}",
            "affect_tag": "warm",
            "memory_writes": {},
        }

    def classify_turn(self, *, prompt: str) -> str:
        return ""


class FakeStreamingChatProvider:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def stream_reply(
        self, *, utterance, context_events, character, memory_snapshot,
        retrieval_context, emotion_state, **kwargs,
    ):
        self.calls.append({"utterance": utterance})
        text = f"收到：{utterance['text']}"
        yield {"type": "text_delta", "delta": text}
        yield {
            "type": "completed",
            "reply": {"text": text, "affect_tag": "warm", "memory_writes": {}},
        }

    def classify_turn(self, *, prompt: str) -> str:
        return ""


class FakeTtsProvider:
    def synthesize(self, *, text: str, affect_tag: str, voice_profile: dict) -> dict:
        return {"audio_base64": "QUFB", "duration_ms": 100}


class FakeIncrementalTtsSession:
    stream_id = "stream-e2e"
    sample_rate = 24000
    channels = 1
    encoding = "pcm_s16le"

    def append_text_segment(self, text: str) -> list[bytes]:
        return [b"\x00\x01"]

    def finish(self) -> list[bytes]:
        return [b"\x02\x03"]

    def cancel(self) -> None:
        pass


class FakeIncrementalTtsProvider:
    def open_stream(self, *, affect_tag: str, voice_profile: dict):
        return FakeIncrementalTtsSession()


class FakeEmbeddingProvider:
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[0.1, 0.2] for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        return [0.1, 0.2]


class FakeVectorStoreProvider:
    def retrieve(self, *, query: str, limit: int = 4) -> list[dict]:
        return []


class FakeMemoryRepository:
    def __init__(self) -> None:
        self.persisted_turns: list[dict] = []

    def load_snapshot(self, session_id: str) -> dict:
        return {
            "recent_turns": [],
            "summary": "",
            "user_facts": {},
            "emotion_state": {
                "closeness": 0.45, "energy": 0.55,
                "focus": 0.6, "mood_tag": "calm",
            },
            "current_episode_id": "episode_test",
        }

    def persist_turn(self, *, session_id, utterance, reply, emotion_state, **kwargs):
        self.persisted_turns.append({
            "session_id": session_id,
            "utterance": utterance,
            "reply": reply,
        })

    def prepare_for_turn(self, session_id: str, utterance_text: str) -> None:
        pass

    def retrieve_referenced_past(self, session_id, query, current_episode_id):
        return []

    def persist_visual_observation(self, **kwargs):
        pass

    def retrieve_visual_context(self, session_id, query):
        return []


def _make_audio_base64(content: bytes = b"fake-webm-audio-data") -> str:
    return base64.b64encode(content).decode("ascii")


def _build_audio_submit_message(
    turn_id: str = "turn-asr-1",
    audio_base64: str | None = None,
    mime_type: str = "audio/webm",
    extra_events: list[dict] | None = None,
) -> dict:
    return {
        "type": "submit_context",
        "sessionId": "default-session",
        "turnId": turn_id,
        "events": extra_events or [],
        "audioInput": {
            "audioBase64": audio_base64 or _make_audio_base64(),
            "mimeType": mime_type,
        },
    }


def _make_app(
    asr_provider=None,
    chat_provider=None,
    tts_provider=None,
    memory_repository=None,
) -> AgentRuntimeApp:
    return AgentRuntimeApp(
        asr_provider=asr_provider or FakeAsrProvider(),
        chat_provider=chat_provider or FakeChatProvider(),
        tts_provider=tts_provider or FakeTtsProvider(),
        embedding_provider=FakeEmbeddingProvider(),
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=memory_repository or FakeMemoryRepository(),
        knowledge_base_path="knowledge",
        data_directory=".awa-subaru",
    )


# ---------------------------------------------------------------------------
# Test 1: Happy path — audio → ASR → chat → TTS → idle
# ---------------------------------------------------------------------------
def test_audio_input_happy_path_produces_audio_ready():
    """Full E2E: audio bytes are transcribed, processed by LLM, and TTS emits audio."""
    asr = FakeAsrProvider(transcript="你好，晚上好")
    chat = FakeChatProvider()
    memory = FakeMemoryRepository()
    app = _make_app(asr_provider=asr, chat_provider=chat, memory_repository=memory)

    emitted = app.handle_message(_build_audio_submit_message())

    # ASR was called with decoded audio bytes
    assert len(asr.calls) == 1
    assert asr.calls[0]["audio_bytes"] == base64.b64decode(_make_audio_base64())
    assert asr.calls[0]["mime_type"] == "audio/webm"

    # Chat provider received the transcription
    assert len(chat.calls) >= 1
    assert chat.calls[-1]["utterance"]["text"] == "你好，晚上好"
    assert chat.calls[-1]["utterance"]["source"] == "voice"

    # Events sequence: thinking → speaking → audio_ready → idle
    event_types = [e["type"] for e in emitted]
    assert "state_updated" in event_types
    assert "audio_ready" in event_types
    assert emitted[-1]["type"] == "state_updated"
    assert emitted[-1]["state"] == "idle"

    # Turn was persisted
    assert len(memory.persisted_turns) == 1
    assert memory.persisted_turns[0]["utterance"]["text"] == "你好，晚上好"


# ---------------------------------------------------------------------------
# Test 2: ASR returns empty transcript → recoverable error
# ---------------------------------------------------------------------------
def test_empty_transcript_returns_recoverable_error():
    """When ASR can't understand the audio, emit a recoverable error."""
    app = _make_app(asr_provider=EmptyAsrProvider())

    emitted = app.handle_message(_build_audio_submit_message(turn_id="turn-empty-1"))

    event_types = [e["type"] for e in emitted]
    assert "error_state" in event_types

    error_event = next(e for e in emitted if e["type"] == "error_state")
    assert error_event["recoverable"] is True
    assert "听清" in error_event["message"] or "语音" in error_event["message"]

    # Should end in idle state
    assert emitted[-1]["type"] == "state_updated"
    assert emitted[-1]["state"] == "idle"


# ---------------------------------------------------------------------------
# Test 3: ASR provider raises exception → error propagated
# ---------------------------------------------------------------------------
def test_asr_exception_returns_error_state():
    """When ASR raises a runtime error, propagate as recoverable error."""
    app = _make_app(asr_provider=FailingAsrProvider())

    emitted = app.handle_message(_build_audio_submit_message(turn_id="turn-fail-1"))

    event_types = [e["type"] for e in emitted]
    assert "error_state" in event_types

    error_event = next(e for e in emitted if e["type"] == "error_state")
    assert error_event["recoverable"] is True
    assert "语音转写失败" in error_event["message"]


# ---------------------------------------------------------------------------
# Test 4: MissingAsrProvider → settings_needed event
# ---------------------------------------------------------------------------
def test_missing_asr_provider_emits_settings_needed():
    """When no ASR is configured, emit settings_needed so UI prompts for setup."""
    app = _make_app(asr_provider=MissingAsrProvider())

    emitted = app.handle_message(_build_audio_submit_message(turn_id="turn-missing-1"))

    event_types = [e["type"] for e in emitted]
    assert "settings_needed" in event_types

    settings_event = next(e for e in emitted if e["type"] == "settings_needed")
    assert settings_event["provider"] == "asr"

    # Also has error_state
    assert "error_state" in event_types


# ---------------------------------------------------------------------------
# Test 5: Pre-existing speech transcript → ASR is skipped
# ---------------------------------------------------------------------------
def test_speech_transcript_in_events_skips_asr():
    """When renderer already provides a transcript, ASR should not be called."""
    asr = FakeAsrProvider()
    chat = FakeChatProvider()
    app = _make_app(asr_provider=asr, chat_provider=chat)

    msg = _build_audio_submit_message(
        turn_id="turn-skip-asr-1",
        extra_events=[
            {
                "type": "user_speech_transcript",
                "text": "来自浏览器的转写",
                "origin": "renderer",
                "timestamp": 1,
            }
        ],
    )
    emitted = app.handle_message(msg)

    # ASR should NOT be called since we already have a transcript
    assert len(asr.calls) == 0

    # Chat should use the renderer-provided transcript
    assert chat.calls[-1]["utterance"]["text"] == "来自浏览器的转写"

    # Full pipeline completes
    assert any(e["type"] == "audio_ready" for e in emitted)
    assert emitted[-1]["state"] == "idle"


# ---------------------------------------------------------------------------
# Test 6: Streaming turn with audio input
# ---------------------------------------------------------------------------
def test_audio_input_with_streaming_turn():
    """Audio input works correctly with streaming chat + incremental TTS."""
    asr = FakeAsrProvider(transcript="今天辛苦了")
    chat = FakeStreamingChatProvider()
    tts = FakeIncrementalTtsProvider()
    app = _make_app(asr_provider=asr, chat_provider=chat, tts_provider=tts)

    emitted = list(app.handle_message(
        _build_audio_submit_message(turn_id="turn-stream-asr-1")
    ))

    # ASR was called
    assert len(asr.calls) == 1

    # Streaming events were produced
    event_types = [e["type"] for e in emitted]
    assert "audio_stream_started" in event_types
    assert "audio_chunk" in event_types
    assert "audio_stream_finished" in event_types

    # Chat received the ASR transcript
    assert chat.calls[-1]["utterance"]["text"] == "今天辛苦了"

    assert emitted[-1]["state"] == "idle"


# ---------------------------------------------------------------------------
# Test 7: DashScope ASR container conversion detection
# ---------------------------------------------------------------------------
def test_dashscope_needs_conversion():
    """WebM/OGG/Opus containers need ffmpeg conversion to WAV."""
    assert "audio/webm" in _NEEDS_CONVERSION
    assert "audio/ogg" in _NEEDS_CONVERSION
    assert "audio/opus" in _NEEDS_CONVERSION
    assert "audio/wav" not in _NEEDS_CONVERSION


# ---------------------------------------------------------------------------
# Test 8: Audio with text event — text takes precedence
# ---------------------------------------------------------------------------
def test_text_event_takes_precedence_over_audio():
    """When both text and audio are provided, text event should be used."""
    asr = FakeAsrProvider()
    chat = FakeChatProvider()
    app = _make_app(asr_provider=asr, chat_provider=chat)

    msg = {
        "type": "submit_context",
        "sessionId": "default-session",
        "turnId": "turn-text-over-audio",
        "events": [
            {
                "type": "user_text",
                "text": "来自键盘输入",
                "timestamp": 1,
            }
        ],
        "audioInput": {
            "audioBase64": _make_audio_base64(),
            "mimeType": "audio/webm",
        },
    }
    emitted = app.handle_message(msg)

    # Text event should take precedence, ASR should not be called
    assert len(asr.calls) == 0
    assert chat.calls[-1]["utterance"]["text"] == "来自键盘输入"
    assert any(e["type"] == "audio_ready" for e in emitted)


# ---------------------------------------------------------------------------
# Test 9: Different audio MIME types pass through correctly
# ---------------------------------------------------------------------------
def test_audio_mime_type_passed_to_asr_provider():
    """Verify that MIME type from frontend is forwarded to ASR provider."""
    asr = FakeAsrProvider(transcript="测试不同格式")
    app = _make_app(asr_provider=asr)

    for mime in ["audio/webm", "audio/ogg", "audio/wav", "audio/mpeg"]:
        app.handle_message(_build_audio_submit_message(
            turn_id=f"turn-mime-{mime.split('/')[-1]}",
            mime_type=mime,
        ))

    assert len(asr.calls) == 4
    assert [c["mime_type"] for c in asr.calls] == [
        "audio/webm", "audio/ogg", "audio/wav", "audio/mpeg"
    ]


# ---------------------------------------------------------------------------
# Test 10: Audio input without any events — pure voice-only turn
# ---------------------------------------------------------------------------
def test_pure_audio_turn_with_no_events():
    """A turn with only audioInput and no context events should still work."""
    asr = FakeAsrProvider(transcript="纯语音输入")
    chat = FakeChatProvider()
    memory = FakeMemoryRepository()
    app = _make_app(asr_provider=asr, chat_provider=chat, memory_repository=memory)

    msg = {
        "type": "submit_context",
        "sessionId": "default-session",
        "turnId": "turn-pure-audio",
        "events": [],
        "audioInput": {
            "audioBase64": _make_audio_base64(),
            "mimeType": "audio/webm",
        },
    }
    emitted = app.handle_message(msg)

    assert len(asr.calls) == 1
    assert chat.calls[-1]["utterance"]["text"] == "纯语音输入"
    assert any(e["type"] == "audio_ready" for e in emitted)
    assert emitted[-1]["state"] == "idle"
    assert len(memory.persisted_turns) == 1


# ===========================================================================
# Screenshot + Voice combined scenarios
# ===========================================================================

class RecordingChatProvider:
    """Chat provider that records all arguments for inspection, including
    context_events and kwargs like visual_analysis / input_arbitration."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def generate_reply(
        self, *, utterance, context_events, character, memory_snapshot,
        retrieval_context, emotion_state, **kwargs,
    ) -> dict:
        self.calls.append({
            "utterance": utterance,
            "context_events": context_events,
            "kwargs": kwargs,
        })
        return {
            "text": f"收到：{utterance['text']}",
            "affect_tag": "warm",
            "memory_writes": {},
        }

    def classify_turn(self, *, prompt: str) -> str:
        return ""

    def analyze_screen(self, *, prompt: str, image_base64: str, mime_type: str) -> str:
        """Return a minimal valid visual analysis JSON."""
        import json
        return json.dumps({
            "screen_type": "code_editor",
            "ui_regions": ["editor"],
            "detected_focus": "Error on line 42",
            "important_texts": ["TypeError"],
            "likely_user_goal": "Fix bug",
            "change_summary": "",
            "uncertainties": [],
        })


# ---------------------------------------------------------------------------
# Test 11: Screenshot + voice → ASR transcribes, then LLM sees text + image
# ---------------------------------------------------------------------------
def test_screenshot_plus_voice_produces_text_and_image_for_llm():
    """When a screenshot and voice audio are submitted together:
    1. ASR transcribes the audio
    2. LLM receives both the transcript AND the screenshot in context_events
    3. TTS produces audio output
    4. Turn completes with idle state
    """
    asr = FakeAsrProvider(transcript="这个报错怎么修")
    chat = RecordingChatProvider()
    memory = FakeMemoryRepository()
    app = _make_app(asr_provider=asr, chat_provider=chat, memory_repository=memory)

    msg = {
        "type": "submit_context",
        "sessionId": "default-session",
        "turnId": "turn-screen-voice-1",
        "events": [
            {
                "type": "screen_snapshot",
                "imageBase64": "iVBORw0KGgoAAAANSUhEUg==",
                "mimeType": "image/png",
                "timestamp": 100,
            },
        ],
        "audioInput": {
            "audioBase64": _make_audio_base64(),
            "mimeType": "audio/webm",
        },
    }
    emitted = app.handle_message(msg)

    # 1. ASR was called (audio was transcribed)
    assert len(asr.calls) == 1
    assert asr.calls[0]["mime_type"] == "audio/webm"

    # 2. Chat provider received the ASR transcript
    assert len(chat.calls) >= 1
    last_call = chat.calls[-1]
    assert last_call["utterance"]["text"] == "这个报错怎么修"
    assert last_call["utterance"]["source"] == "voice"

    # 3. Chat provider ALSO received the screenshot in context_events
    event_types_in_context = [e["type"] for e in last_call["context_events"]]
    assert "screen_snapshot" in event_types_in_context, \
        f"screen_snapshot missing from context_events! Got types: {event_types_in_context}"

    # Verify the screenshot data is intact
    screen_event = next(
        e for e in last_call["context_events"] if e["type"] == "screen_snapshot"
    )
    assert screen_event["image_base64"] == "iVBORw0KGgoAAAANSUhEUg=="
    assert screen_event["mime_type"] == "image/png"

    # 4. The ASR transcript event was also added to context_events
    assert "user_speech_transcript" in event_types_in_context

    # 5. Full pipeline completed with audio output
    output_types = [e["type"] for e in emitted]
    assert "audio_ready" in output_types
    assert emitted[-1]["type"] == "state_updated"
    assert emitted[-1]["state"] == "idle"

    # 6. Turn was persisted
    assert len(memory.persisted_turns) == 1
    assert memory.persisted_turns[0]["utterance"]["text"] == "这个报错怎么修"


# ---------------------------------------------------------------------------
# Test 12: Screenshot + app context + voice → all context reaches LLM
# ---------------------------------------------------------------------------
def test_screenshot_with_app_context_and_voice():
    """Full context: app info + screenshot + voice audio all reach the LLM."""
    asr = FakeAsrProvider(transcript="帮我看看这个页面")
    chat = RecordingChatProvider()
    app = _make_app(asr_provider=asr, chat_provider=chat)

    msg = {
        "type": "submit_context",
        "sessionId": "default-session",
        "turnId": "turn-screen-app-voice-1",
        "events": [
            {
                "type": "active_app_context",
                "appName": "VS Code",
                "windowTitle": "main.py - project",
                "timestamp": 99,
            },
            {
                "type": "screen_snapshot",
                "imageBase64": "c2NyZWVuc2hvdC1kYXRh",
                "mimeType": "image/jpeg",
                "timestamp": 100,
            },
        ],
        "audioInput": {
            "audioBase64": _make_audio_base64(),
            "mimeType": "audio/webm",
        },
    }
    emitted = app.handle_message(msg)

    # ASR transcribed
    assert len(asr.calls) == 1

    last_call = chat.calls[-1]
    event_types = [e["type"] for e in last_call["context_events"]]

    # All three context types present
    assert "active_app_context" in event_types
    assert "screen_snapshot" in event_types
    assert "user_speech_transcript" in event_types

    # App context data intact
    app_event = next(e for e in last_call["context_events"] if e["type"] == "active_app_context")
    assert app_event["app_name"] == "VS Code"
    assert app_event["window_title"] == "main.py - project"

    # Screenshot data intact
    screen_event = next(e for e in last_call["context_events"] if e["type"] == "screen_snapshot")
    assert screen_event["image_base64"] == "c2NyZWVuc2hvdC1kYXRh"

    # Pipeline completed
    assert any(e["type"] == "audio_ready" for e in emitted)
    assert emitted[-1]["state"] == "idle"


# ---------------------------------------------------------------------------
# Test 13: Screenshot + voice with streaming chat + incremental TTS
# ---------------------------------------------------------------------------
def test_screenshot_plus_voice_streaming_turn():
    """Screenshot + voice works with streaming chat and incremental TTS."""

    class StreamingRecordingChatProvider:
        def __init__(self):
            self.calls: list[dict] = []

        def stream_reply(
            self, *, utterance, context_events, character, memory_snapshot,
            retrieval_context, emotion_state, **kwargs,
        ):
            self.calls.append({
                "utterance": utterance,
                "context_events": context_events,
            })
            text = f"收到截图和语音：{utterance['text']}"
            yield {"type": "text_delta", "delta": text}
            yield {
                "type": "completed",
                "reply": {"text": text, "affect_tag": "warm", "memory_writes": {}},
            }

        def classify_turn(self, *, prompt: str) -> str:
            return ""

    asr = FakeAsrProvider(transcript="这是什么错误")
    chat = StreamingRecordingChatProvider()
    tts = FakeIncrementalTtsProvider()
    app = _make_app(asr_provider=asr, chat_provider=chat, tts_provider=tts)

    msg = {
        "type": "submit_context",
        "sessionId": "default-session",
        "turnId": "turn-stream-screen-voice-1",
        "events": [
            {
                "type": "screen_snapshot",
                "imageBase64": "c3RyZWFtLXNjcmVlbg==",
                "mimeType": "image/png",
                "timestamp": 100,
            },
        ],
        "audioInput": {
            "audioBase64": _make_audio_base64(),
            "mimeType": "audio/webm",
        },
    }
    emitted = list(app.handle_message(msg))

    # ASR was called
    assert len(asr.calls) == 1

    # Streaming chat received both screenshot and transcript
    last_call = chat.calls[-1]
    event_types = [e["type"] for e in last_call["context_events"]]
    assert "screen_snapshot" in event_types
    assert "user_speech_transcript" in event_types
    assert last_call["utterance"]["text"] == "这是什么错误"

    # Streaming TTS events produced
    output_types = [e["type"] for e in emitted]
    assert "audio_stream_started" in output_types
    assert "audio_chunk" in output_types
    assert "audio_stream_finished" in output_types
    assert emitted[-1]["state"] == "idle"


# ---------------------------------------------------------------------------
# Test 14: Screenshot + voice — visual analysis is triggered
# ---------------------------------------------------------------------------
def test_screenshot_plus_voice_triggers_visual_analysis():
    """When screenshot + voice include screen-related keywords,
    visual analysis should be triggered and passed to generate_reply."""
    asr = FakeAsrProvider(transcript="帮我看看屏幕上这个怎么改")
    chat = RecordingChatProvider()
    app = _make_app(asr_provider=asr, chat_provider=chat)

    msg = {
        "type": "submit_context",
        "sessionId": "default-session",
        "turnId": "turn-visual-analysis-1",
        "events": [
            {
                "type": "screen_snapshot",
                "imageBase64": "dmlzdWFsLWRhdGE=",
                "mimeType": "image/png",
                "timestamp": 100,
            },
        ],
        "audioInput": {
            "audioBase64": _make_audio_base64(),
            "mimeType": "audio/webm",
        },
    }
    emitted = app.handle_message(msg)

    # Chat provider should receive visual_analysis in kwargs
    last_call = chat.calls[-1]
    visual_analysis = last_call["kwargs"].get("visual_analysis")
    assert visual_analysis is not None, \
        f"visual_analysis not passed to generate_reply! kwargs={last_call['kwargs']}"
    assert visual_analysis.get("screen_type") == "code_editor"
    assert visual_analysis.get("detected_focus") == "Error on line 42"

    # Pipeline completed
    assert any(e["type"] == "audio_ready" for e in emitted)
    assert emitted[-1]["state"] == "idle"
