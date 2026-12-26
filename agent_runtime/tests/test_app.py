import json

from agent_runtime.app import AgentRuntimeApp
from agent_runtime.providers.base import TtsStreamSession
from agent_runtime.providers import (
    FallbackEmbeddingProvider,
    MissingAsrProvider,
    OpenAiAsrProvider,
    OpenAiChatProvider,
    OpenAiEmbeddingProvider,
    SelfHostedChatProvider,
)
import base64


class FakeAsrProvider:
    def transcribe(self, _audio_bytes: bytes, mime_type: str | None = None) -> str:
        return "晚上好"


class FakeChatProvider:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def generate_reply(self, *, utterance, context_events, character, memory_snapshot, retrieval_context, emotion_state, **kwargs) -> dict:
        self.calls.append(
            {
                "utterance": utterance,
                "context_events": context_events,
                "memory_snapshot": memory_snapshot,
            }
        )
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
        self,
        *,
        utterance,
        context_events,
        character,
        memory_snapshot,
        retrieval_context,
        emotion_state,
        **kwargs,
    ):
        self.calls.append(
            {
                "utterance": utterance,
                "context_events": context_events,
            }
        )
        yield {"type": "text_delta", "delta": "晚上好，"}
        yield {"type": "text_delta", "delta": "今天也辛苦了。"}
        yield {
            "type": "completed",
            "reply": {
                "text": "晚上好，今天也辛苦了。",
                "affect_tag": "warm",
                "memory_writes": {},
            },
        }

    def classify_turn(self, *, prompt: str) -> str:
        return ""


class FakeTtsProvider:
    def synthesize(self, *, text: str, affect_tag: str, voice_profile: dict) -> dict:
        return {
            "audio_base64": "UklGRiQAAABXQVZF",
            "duration_ms": 24,
        }


class FakeStreamingTtsProvider:
    def synthesize_stream(self, *, text: str, affect_tag: str, voice_profile: dict):
        return TtsStreamSession(
            stream_id="stream-1",
            mime_type="audio/pcm",
            sample_rate=24000,
            channels=1,
            encoding="pcm_s16le",
            chunks=[b"\x00\x01", b"\x02\x03"],
        )


class FakeIncrementalTtsSession:
    def __init__(self) -> None:
        self.appended_segments: list[str] = []
        self.cancelled = False

    @property
    def stream_id(self) -> str:
        return "stream-2"

    @property
    def sample_rate(self) -> int:
        return 24000

    @property
    def channels(self) -> int:
        return 1

    @property
    def encoding(self) -> str:
        return "pcm_s16le"

    def append_text_segment(self, text: str) -> list[bytes]:
        self.appended_segments.append(text)
        return [f"chunk:{text}".encode("utf-8")]

    def finish(self) -> list[bytes]:
        return [b"chunk:finish"]

    def cancel(self) -> None:
        self.cancelled = True


class FakeIncrementalTtsProvider:
    def __init__(self) -> None:
        self.sessions: list[FakeIncrementalTtsSession] = []
        self.open_calls: list[dict] = []

    def open_stream(self, *, affect_tag: str, voice_profile: dict):
        self.open_calls.append(
            {
                "affect_tag": affect_tag,
                "voice_profile": voice_profile,
            }
        )
        session = FakeIncrementalTtsSession()
        self.sessions.append(session)
        return session


class FailingStreamingTtsProvider:
    def synthesize_stream(self, *, text: str, affect_tag: str, voice_profile: dict):
        raise RuntimeError("stream offline")


class FakeEmbeddingProvider:
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[0.1, 0.2] for _ in texts]


class FakeVectorStoreProvider:
    def retrieve(self, *, query: str, limit: int = 4) -> list[dict]:
        return []


def test_openai_backend_keeps_openai_chat_and_asr_when_key_exists(tmp_path, monkeypatch):
    monkeypatch.delenv("AWA_SUBARU_INFERENCE_BACKEND", raising=False)
    monkeypatch.delenv("INFERENCE_BACKEND", raising=False)
    monkeypatch.delenv("SELF_HOSTED_BASE_URL", raising=False)
    monkeypatch.delenv("SELF_HOSTED_MODEL", raising=False)
    monkeypatch.delenv("SELF_HOSTED_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-openai")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://openai.example/v1")
    # Embedding provider requires a dedicated EMBEDDING_API_KEY
    # (OPENAI_API_KEY is not reused for embeddings to avoid issues with
    # third-party chat endpoints that don't support embedding models).
    monkeypatch.setenv("EMBEDDING_API_KEY", "sk-test-embedding")

    app = AgentRuntimeApp(
        tts_provider=FakeTtsProvider(),
        fallback_tts_provider=FakeTtsProvider(),
        embedding_provider=None,
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=FakeMemoryRepository(),
        knowledge_base_path="knowledge",
        data_directory=str(tmp_path / "runtime"),
    )

    assert isinstance(app.chat_provider, OpenAiChatProvider)
    assert isinstance(app.asr_provider, OpenAiAsrProvider)
    assert isinstance(app.embedding_provider, OpenAiEmbeddingProvider)


def test_openai_backend_uses_ui_configured_openai_model_for_chat(tmp_path, monkeypatch):
    monkeypatch.delenv("AWA_SUBARU_INFERENCE_BACKEND", raising=False)
    monkeypatch.delenv("INFERENCE_BACKEND", raising=False)
    monkeypatch.delenv("SELF_HOSTED_BASE_URL", raising=False)
    monkeypatch.delenv("SELF_HOSTED_MODEL", raising=False)
    monkeypatch.delenv("SELF_HOSTED_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-openai")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://openai.example/v1")
    monkeypatch.setenv("OPENAI_PERSONA_MODEL", "gpt-4.1-mini")

    app = AgentRuntimeApp(
        tts_provider=FakeTtsProvider(),
        fallback_tts_provider=FakeTtsProvider(),
        embedding_provider=None,
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=FakeMemoryRepository(),
        knowledge_base_path="knowledge",
        data_directory=str(tmp_path / "runtime"),
    )

    app.handle_message(
        {
            "type": "update_settings",
            "settings": {
                "inference_backend": "openai",
                "openai_api_key": "sk-test-openai",
                "openai_base_url": "http://openai.example/v1",
                "openai_model": "doubao-seed-2-0-lite-260215",
            },
        }
    )

    assert isinstance(app.chat_provider, OpenAiChatProvider)
    assert app.chat_provider.model == "doubao-seed-2-0-lite-260215"


def test_self_hosted_backend_uses_self_hosted_chat_and_openai_asr_when_key_exists(tmp_path, monkeypatch):
    monkeypatch.setenv("AWA_SUBARU_INFERENCE_BACKEND", "self_hosted")
    monkeypatch.setenv("SELF_HOSTED_BASE_URL", "http://127.0.0.1:8001/v1")
    monkeypatch.setenv("SELF_HOSTED_MODEL", "qwen3-vl-8b-instruct")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-openai")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://openai.example/v1")
    monkeypatch.setenv("EMBEDDING_API_KEY", "sk-test-embedding")

    app = AgentRuntimeApp(
        tts_provider=FakeTtsProvider(),
        fallback_tts_provider=FakeTtsProvider(),
        embedding_provider=None,
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=FakeMemoryRepository(),
        knowledge_base_path="knowledge",
        data_directory=str(tmp_path / "runtime"),
    )

    assert isinstance(app.chat_provider, SelfHostedChatProvider)
    assert app.chat_provider.base_url == "http://127.0.0.1:8001/v1"
    assert app.chat_provider.model == "qwen3-vl-8b-instruct"
    assert isinstance(app.asr_provider, OpenAiAsrProvider)
    assert isinstance(app.embedding_provider, OpenAiEmbeddingProvider)


def test_self_hosted_backend_uses_missing_asr_without_key(tmp_path, monkeypatch):
    monkeypatch.setenv("AWA_SUBARU_INFERENCE_BACKEND", "self_hosted")
    monkeypatch.setenv("SELF_HOSTED_BASE_URL", "http://127.0.0.1:8001/v1")
    monkeypatch.setenv("SELF_HOSTED_MODEL", "qwen3-vl-8b-instruct")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)

    app = AgentRuntimeApp(
        tts_provider=FakeTtsProvider(),
        fallback_tts_provider=FakeTtsProvider(),
        embedding_provider=None,
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=FakeMemoryRepository(),
        knowledge_base_path="knowledge",
        data_directory=str(tmp_path / "runtime"),
    )

    assert isinstance(app.chat_provider, SelfHostedChatProvider)
    assert isinstance(app.asr_provider, MissingAsrProvider)
    assert isinstance(app.embedding_provider, FallbackEmbeddingProvider)


class FakeMemoryRepository:
    def __init__(self) -> None:
        self.prepare_calls: list[dict] = []
        self.referenced_queries: list[dict] = []

    def load_snapshot(self, session_id: str) -> dict:
        return {
            "recent_turns": [],
            "summary": "",
            "user_facts": {},
            "emotion_state": {
                "closeness": 0.45,
                "energy": 0.55,
                "focus": 0.6,
                "mood_tag": "calm",
            },
            "current_episode_id": "episode_current",
        }

    def persist_turn(self, *, session_id: str, utterance: dict, reply: dict, emotion_state: dict) -> None:
        self.last_turn = {
            "session_id": session_id,
            "utterance": utterance,
            "reply": reply,
            "emotion_state": emotion_state,
        }

    def prepare_for_turn(self, session_id: str, utterance_text: str) -> None:
        self.prepare_calls.append(
            {
                "session_id": session_id,
                "utterance_text": utterance_text,
            }
        )

    def retrieve_referenced_past(self, session_id: str, query: str, current_episode_id: str) -> list[dict]:
        self.referenced_queries.append(
            {
                "session_id": session_id,
                "query": query,
                "current_episode_id": current_episode_id,
            }
        )
        if "昨天" not in query:
            return []
        return [
            {
                "episode_id": "episode_yesterday",
                "summary": "昨天聊了项目计划",
                "matched_turns": [
                    {
                        "user_text": "昨天那个项目排期要改",
                        "reply_text": "我们可以先收一下范围。",
                    }
                ],
            }
        ]

    def persist_visual_observation(self, **kwargs):
        pass

    def retrieve_visual_context(self, session_id, query):
        return []


class ScreenAwareChatProvider:
    """Chat provider that returns screen_grounded for screen-reference prompts."""
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def generate_reply(self, *, utterance, context_events, character, memory_snapshot, retrieval_context, emotion_state, **kwargs) -> dict:
        self.calls.append({"utterance": utterance, "context_events": context_events, "memory_snapshot": memory_snapshot})
        return {"text": f"收到：{utterance['text']}", "affect_tag": "warm", "memory_writes": {}}

    def classify_turn(self, *, prompt: str) -> str:
        if "屏幕" in prompt or "界面" in prompt or "看看" in prompt:
            return json.dumps({
                "turn_mode": "screen_grounded_turn", "primary_user_intent": "User wants screen help.",
                "continue_visual_focus": True, "needs_fresh_capture": True,
                "can_answer_with_existing_visual": False, "reply_context_summary": "Screen-grounded turn.",
                "memory_write_summary": "", "reasoning_confidence": 0.9, "organizer_reason": "Screen reference detected.",
            })
        return json.dumps({
            "turn_mode": "chat_turn", "primary_user_intent": "Casual chat.",
            "continue_visual_focus": False, "needs_fresh_capture": False,
            "can_answer_with_existing_visual": False, "reply_context_summary": "Chat turn.",
            "memory_write_summary": "", "reasoning_confidence": 0.85, "organizer_reason": "No screen reference.",
        })


def test_submit_context_runs_graph_and_emits_audio_ready():
    app = AgentRuntimeApp(
        asr_provider=FakeAsrProvider(),
        chat_provider=FakeChatProvider(),
        tts_provider=FakeTtsProvider(),
        embedding_provider=FakeEmbeddingProvider(),
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=FakeMemoryRepository(),
        knowledge_base_path="knowledge",
        data_directory=".awa-subaru",
    )

    emitted = app.handle_message(
        {
            "type": "submit_context",
            "sessionId": "default-session",
            "turnId": "turn-1",
            "events": [
                {
                    "type": "user_text",
                    "text": "晚上好",
                    "timestamp": 1,
                }
            ],
        }
    )

    assert emitted[0]["type"] == "state_updated"
    assert any(event["type"] == "audio_ready" for event in emitted)
    assert emitted[-1]["type"] == "state_updated"
    assert emitted[-1]["state"] == "idle"


def test_initialize_rebinds_runtime_to_requested_data_directory(tmp_path):
    default_data_directory = tmp_path / "default"
    requested_data_directory = tmp_path / "requested"
    app = AgentRuntimeApp(
        chat_provider=FakeChatProvider(),
        tts_provider=FakeTtsProvider(),
        embedding_provider=FakeEmbeddingProvider(),
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=None,
        knowledge_base_path="knowledge",
        data_directory=str(default_data_directory),
    )

    app.handle_message(
        {
            "type": "initialize",
            "sessionId": "default-session",
            "dataDirectory": str(requested_data_directory),
        }
    )
    app.handle_message(
        {
            "type": "submit_context",
            "sessionId": "default-session",
            "turnId": "turn-1",
            "events": [
                {
                    "type": "user_text",
                    "text": "晚上好",
                    "timestamp": 1,
                }
            ],
        }
    )

    assert (requested_data_directory / "memory.sqlite").exists()


def test_initialize_applies_episode_idle_split_hours_to_runtime_repository(tmp_path):
    default_data_directory = tmp_path / "default"
    requested_data_directory = tmp_path / "requested"
    app = AgentRuntimeApp(
        chat_provider=FakeChatProvider(),
        tts_provider=FakeTtsProvider(),
        embedding_provider=FakeEmbeddingProvider(),
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=None,
        knowledge_base_path="knowledge",
        data_directory=str(default_data_directory),
    )

    app.handle_message(
        {
            "type": "initialize",
            "sessionId": "default-session",
            "dataDirectory": str(requested_data_directory),
            "episodeIdleSplitHours": 1.5,
        }
    )

    assert app.memory_repository.episode_idle_split_hours == 1.5


def test_update_settings_reconfigures_episode_idle_split_hours(tmp_path):
    data_directory = tmp_path / "runtime"
    app = AgentRuntimeApp(
        chat_provider=FakeChatProvider(),
        tts_provider=FakeTtsProvider(),
        embedding_provider=FakeEmbeddingProvider(),
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=None,
        knowledge_base_path="knowledge",
        data_directory=str(data_directory),
    )

    app.handle_message(
        {
            "type": "update_settings",
            "settings": {
                "episode_idle_split_hours": 2,
            },
        }
    )

    assert app.memory_repository.episode_idle_split_hours == 2


def test_tts_audition_synthesizes_audio_streaming(tmp_path):
    data_directory = tmp_path / "runtime"
    app = AgentRuntimeApp(
        chat_provider=FakeChatProvider(),
        tts_provider=FakeStreamingTtsProvider(),
        embedding_provider=FakeEmbeddingProvider(),
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=None,
        knowledge_base_path="knowledge",
        data_directory=str(data_directory),
    )

    events = list(
        app.handle_message(
            {
                "type": "update_settings",
                "settings": {"tts_audition_text": "晚上好，我来陪你了。"},
            }
        )
    )

    types = [e["type"] for e in events]
    assert "audio_stream_started" in types
    assert "audio_chunk" in types
    assert "audio_stream_finished" in types
    assert types[-1] == "state_updated"
    assert events[-1]["state"] == "idle"

    started = next(e for e in events if e["type"] == "audio_stream_started")
    assert started["sampleRate"] == 24000
    assert started["encoding"] == "pcm_s16le"

    chunks = [e for e in events if e["type"] == "audio_chunk"]
    assert len(chunks) == 2
    assert chunks[0]["sequence"] == 0
    assert chunks[1]["sequence"] == 1


def test_tts_audition_synthesizes_audio_non_streaming(tmp_path):
    data_directory = tmp_path / "runtime"
    app = AgentRuntimeApp(
        chat_provider=FakeChatProvider(),
        tts_provider=FakeTtsProvider(),
        embedding_provider=FakeEmbeddingProvider(),
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=None,
        knowledge_base_path="knowledge",
        data_directory=str(data_directory),
    )

    events = list(
        app.handle_message(
            {
                "type": "update_settings",
                "settings": {"tts_audition_text": "晚上好"},
            }
        )
    )

    types = [e["type"] for e in events]
    assert "audio_ready" in types
    assert types[-1] == "state_updated"

    audio = next(e for e in events if e["type"] == "audio_ready")
    assert audio["audioBase64"] == "UklGRiQAAABXQVZF"


def test_screen_request_turn_emits_tool_request_before_final_reply():
    chat_provider = ScreenAwareChatProvider()
    app = AgentRuntimeApp(
        chat_provider=chat_provider,
        tts_provider=FakeTtsProvider(),
        embedding_provider=FakeEmbeddingProvider(),
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=FakeMemoryRepository(),
        knowledge_base_path="knowledge",
        data_directory=".awa-subaru",
    )

    emitted = app.handle_message(
        {
            "type": "submit_context",
            "sessionId": "default-session",
            "turnId": "turn-screen-1",
            "events": [
                {
                    "type": "user_speech_transcript",
                    "text": "你看看我现在这个屏幕",
                    "origin": "renderer",
                    "timestamp": 1,
                }
            ],
        }
    )

    assert any(event["type"] == "tool_request" for event in emitted)
    assert not any(event["type"] == "audio_ready" for event in emitted)
    assert chat_provider.calls == []


def test_submit_context_emits_streaming_audio_events_when_provider_supports_streaming():
    app = AgentRuntimeApp(
        asr_provider=FakeAsrProvider(),
        chat_provider=FakeChatProvider(),
        tts_provider=FakeStreamingTtsProvider(),
        embedding_provider=FakeEmbeddingProvider(),
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=FakeMemoryRepository(),
        knowledge_base_path="knowledge",
        data_directory=".awa-subaru",
    )

    emitted = app.handle_message(
        {
            "type": "submit_context",
            "sessionId": "default-session",
            "turnId": "turn-stream-1",
            "events": [
                {
                    "type": "user_text",
                    "text": "晚上好",
                    "timestamp": 1,
                }
            ],
        }
    )

    assert any(event["type"] == "audio_stream_started" for event in emitted)
    assert [event["type"] for event in emitted].count("audio_chunk") == 2
    assert any(event["type"] == "audio_stream_finished" for event in emitted)
    assert not any(event["type"] == "audio_ready" for event in emitted)


def test_streaming_tts_failure_falls_back_to_audio_ready():
    app = AgentRuntimeApp(
        asr_provider=FakeAsrProvider(),
        chat_provider=FakeChatProvider(),
        tts_provider=FailingStreamingTtsProvider(),
        fallback_tts_provider=FakeTtsProvider(),
        embedding_provider=FakeEmbeddingProvider(),
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=FakeMemoryRepository(),
        knowledge_base_path="knowledge",
        data_directory=".awa-subaru",
    )

    emitted = app.handle_message(
        {
            "type": "submit_context",
            "sessionId": "default-session",
            "turnId": "turn-stream-2",
            "events": [
                {
                    "type": "user_text",
                    "text": "晚上好",
                    "timestamp": 1,
                }
            ],
        }
    )

    assert any(event["type"] == "audio_stream_failed" for event in emitted)
    assert any(event["type"] == "audio_ready" for event in emitted)
    assert emitted[-1]["type"] == "state_updated"
    assert emitted[-1]["state"] == "idle"


def test_submit_context_streams_persona_text_into_incremental_tts_segments():
    chat_provider = FakeStreamingChatProvider()
    tts_provider = FakeIncrementalTtsProvider()
    app = AgentRuntimeApp(
        asr_provider=FakeAsrProvider(),
        chat_provider=chat_provider,
        tts_provider=tts_provider,
        embedding_provider=FakeEmbeddingProvider(),
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=FakeMemoryRepository(),
        knowledge_base_path="knowledge",
        data_directory=".awa-subaru",
    )

    emitted = list(
        app.handle_message(
            {
                "type": "submit_context",
                "sessionId": "default-session",
                "turnId": "turn-stream-chat-1",
                "events": [
                    {
                        "type": "user_text",
                        "text": "晚上好",
                        "timestamp": 1,
                    }
                ],
            }
        )
    )

    assert any(event["type"] == "audio_stream_started" for event in emitted)
    assert [event["type"] for event in emitted].count("audio_chunk") == 3
    assert tts_provider.sessions[0].appended_segments == ["晚上好，今天也辛苦了。"]
    assert tts_provider.open_calls[0]["affect_tag"] == "warm"
    silence_chunks = [
        base64.b64decode(event["audioBase64"])
        for event in emitted
        if event["type"] == "audio_chunk" and set(base64.b64decode(event["audioBase64"])) == {0}
    ]
    assert len(silence_chunks) == 1
    assert emitted[-1]["type"] == "state_updated"
    assert emitted[-1]["state"] == "idle"


def test_streaming_turn_uses_predicted_affect_tag_before_reply_completion():
    chat_provider = FakeStreamingChatProvider()
    tts_provider = FakeIncrementalTtsProvider()
    app = AgentRuntimeApp(
        asr_provider=FakeAsrProvider(),
        chat_provider=chat_provider,
        tts_provider=tts_provider,
        embedding_provider=FakeEmbeddingProvider(),
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=FakeMemoryRepository(),
        knowledge_base_path="knowledge",
        data_directory=".awa-subaru",
    )

    list(
        app.handle_message(
            {
                "type": "submit_context",
                "sessionId": "default-session",
                "turnId": "turn-stream-chat-2",
                "events": [
                    {
                        "type": "user_text",
                        "text": "我今天有点累",
                        "timestamp": 1,
                    }
                ],
            }
        )
    )

    assert tts_provider.open_calls[0]["affect_tag"] == "caring"


def test_submit_tool_result_resumes_turn_and_emits_audio_ready():
    chat_provider = ScreenAwareChatProvider()
    app = AgentRuntimeApp(
        chat_provider=chat_provider,
        tts_provider=FakeTtsProvider(),
        embedding_provider=FakeEmbeddingProvider(),
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=FakeMemoryRepository(),
        knowledge_base_path="knowledge",
        data_directory=".awa-subaru",
    )

    app.handle_message(
        {
            "type": "submit_context",
            "sessionId": "default-session",
            "turnId": "turn-screen-2",
            "events": [
                {
                    "type": "user_speech_transcript",
                    "text": "你看看我现在这个屏幕",
                    "origin": "renderer",
                    "timestamp": 1,
                }
            ],
        }
    )
    emitted = app.handle_message(
        {
            "type": "submit_tool_result",
            "sessionId": "default-session",
            "turnId": "turn-screen-2",
            "toolName": "capture_screen",
            "payload": {
                "imageBase64": "screen-image",
                "mimeType": "image/png",
                "appName": "Code",
                "windowTitle": "main.py",
                "capturedAt": 2,
            },
        }
    )

    assert any(event["type"] == "audio_ready" for event in emitted)
    assert emitted[-1]["type"] == "state_updated"
    assert emitted[-1]["state"] == "idle"
    assert any(
        event["type"] == "screen_snapshot"
        for event in chat_provider.calls[-1]["context_events"]
    )


def test_tool_result_error_degrades_to_conversational_reply():
    chat_provider = ScreenAwareChatProvider()
    app = AgentRuntimeApp(
        chat_provider=chat_provider,
        tts_provider=FakeTtsProvider(),
        embedding_provider=FakeEmbeddingProvider(),
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=FakeMemoryRepository(),
        knowledge_base_path="knowledge",
        data_directory=".awa-subaru",
    )

    app.handle_message(
        {
            "type": "submit_context",
            "sessionId": "default-session",
            "turnId": "turn-screen-3",
            "events": [
                {
                    "type": "user_speech_transcript",
                    "text": "你看看我现在这个屏幕",
                    "origin": "renderer",
                    "timestamp": 1,
                }
            ],
        }
    )
    emitted = app.handle_message(
        {
            "type": "submit_tool_result",
            "sessionId": "default-session",
            "turnId": "turn-screen-3",
            "toolName": "capture_screen",
            "error": "capture failed",
        }
    )

    assert any(event["type"] == "audio_ready" for event in emitted)
    assert chat_provider.calls[-1]["utterance"]["text"] == "你看看我现在这个屏幕"


def test_submit_context_prepares_memory_for_turn_before_graph_execution():
    memory_repository = FakeMemoryRepository()
    app = AgentRuntimeApp(
        chat_provider=FakeChatProvider(),
        tts_provider=FakeTtsProvider(),
        embedding_provider=FakeEmbeddingProvider(),
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=memory_repository,
        knowledge_base_path="knowledge",
        data_directory=".awa-subaru",
    )

    app.handle_message(
        {
            "type": "submit_context",
            "sessionId": "default-session",
            "turnId": "turn-prepare-1",
            "events": [
                {
                    "type": "user_text",
                    "text": "晚安，我先去睡了",
                    "timestamp": 1,
                }
            ],
        }
    )

    assert memory_repository.prepare_calls == [
        {
            "session_id": "default-session",
            "utterance_text": "晚安，我先去睡了",
        }
    ]


def test_submit_context_injects_temporal_reference_into_memory_snapshot():
    chat_provider = FakeChatProvider()
    memory_repository = FakeMemoryRepository()
    app = AgentRuntimeApp(
        chat_provider=chat_provider,
        tts_provider=FakeTtsProvider(),
        embedding_provider=FakeEmbeddingProvider(),
        vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=memory_repository,
        knowledge_base_path="knowledge",
        data_directory=".awa-subaru",
    )

    app.handle_message(
        {
            "type": "submit_context",
            "sessionId": "default-session",
            "turnId": "turn-time-1",
            "events": [
                {
                    "type": "user_text",
                    "text": "你记得昨天那个项目吗",
                    "timestamp": 1,
                }
            ],
        }
    )

    assert memory_repository.referenced_queries == [
        {
            "session_id": "default-session",
            "query": "你记得昨天那个项目吗",
            "current_episode_id": "episode_current",
        }
    ]
    assert chat_provider.calls[-1]["memory_snapshot"]["referenced_past"][0]["summary"] == "昨天聊了项目计划"


def test_turn_organizer_triggers_screen_capture_via_model_classification():
    chat_provider = ScreenAwareChatProvider()
    app = AgentRuntimeApp(
        chat_provider=chat_provider, tts_provider=FakeTtsProvider(),
        embedding_provider=FakeEmbeddingProvider(), vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=FakeMemoryRepository(), knowledge_base_path="knowledge", data_directory=".awa-subaru",
    )
    emitted = app.handle_message({
        "type": "submit_context", "sessionId": "default-session", "turnId": "turn-org-1",
        "events": [{"type": "user_text", "text": "帮我看看这个界面怎么修", "timestamp": 1}],
    })
    assert any(event["type"] == "tool_request" for event in emitted)


def test_turn_organizer_skips_capture_for_plain_chat():
    chat_provider = ScreenAwareChatProvider()
    app = AgentRuntimeApp(
        chat_provider=chat_provider, tts_provider=FakeTtsProvider(),
        embedding_provider=FakeEmbeddingProvider(), vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=FakeMemoryRepository(), knowledge_base_path="knowledge", data_directory=".awa-subaru",
    )
    emitted = app.handle_message({
        "type": "submit_context", "sessionId": "default-session", "turnId": "turn-org-2",
        "events": [{"type": "user_text", "text": "今天好累啊", "timestamp": 1}],
    })
    assert not any(event["type"] == "tool_request" for event in emitted)
    assert any(event["type"] == "audio_ready" for event in emitted)


def test_screen_turn_includes_visual_analysis_and_arbitration():
    chat_provider = ScreenAwareChatProvider()
    chat_provider.analyze_screen = lambda *, prompt, image_base64, mime_type: json.dumps({
        "screen_type": "code_editor", "ui_regions": ["editor"],
        "detected_focus": "Error on line 42", "important_texts": ["TypeError"],
        "likely_user_goal": "Fix error", "change_summary": "", "uncertainties": [],
    })
    app = AgentRuntimeApp(
        chat_provider=chat_provider, tts_provider=FakeTtsProvider(),
        embedding_provider=FakeEmbeddingProvider(), vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=FakeMemoryRepository(), knowledge_base_path="knowledge", data_directory=".awa-subaru",
    )
    # Phase 1: trigger screen capture
    app.handle_message({
        "type": "submit_context", "sessionId": "default-session", "turnId": "turn-va-1",
        "events": [{"type": "user_text", "text": "帮我看看这个界面", "timestamp": 1}],
    })
    # Phase 2: submit screenshot
    emitted = app.handle_message({
        "type": "submit_tool_result", "sessionId": "default-session", "turnId": "turn-va-1",
        "toolName": "capture_screen",
        "payload": {"imageBase64": "screen-image", "mimeType": "image/png", "appName": "Code", "windowTitle": "main.py", "capturedAt": 2},
    })
    assert any(event["type"] == "audio_ready" for event in emitted)
    assert emitted[-1]["state"] == "idle"


def test_recapture_re_runs_organizer_after_screenshot_arrives():
    chat_provider = ScreenAwareChatProvider()
    app = AgentRuntimeApp(
        chat_provider=chat_provider, tts_provider=FakeTtsProvider(),
        embedding_provider=FakeEmbeddingProvider(), vector_store_provider=FakeVectorStoreProvider(),
        memory_repository=FakeMemoryRepository(), knowledge_base_path="knowledge", data_directory=".awa-subaru",
    )
    # Phase 1: triggers capture
    app.handle_message({
        "type": "submit_context", "sessionId": "default-session", "turnId": "turn-recap-1",
        "events": [{"type": "user_text", "text": "帮我看看这个界面", "timestamp": 1}],
    })
    # Phase 2: submit screenshot — organizer re-runs with visual context
    emitted = app.handle_message({
        "type": "submit_tool_result", "sessionId": "default-session", "turnId": "turn-recap-1",
        "toolName": "capture_screen",
        "payload": {"imageBase64": "screen-image", "mimeType": "image/png", "appName": "Code", "windowTitle": "main.py", "capturedAt": 2},
    })
    assert any(event["type"] == "audio_ready" for event in emitted)
    assert emitted[-1]["state"] == "idle"
