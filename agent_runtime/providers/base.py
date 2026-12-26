from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal, Protocol, runtime_checkable


class ProviderConfigurationError(RuntimeError):
    def __init__(self, provider: Literal["asr", "persona", "tts"], message: str) -> None:
        super().__init__(message)
        self.provider = provider


@runtime_checkable
class AsrProvider(Protocol):
    def transcribe(self, audio_bytes: bytes, mime_type: str | None = None) -> str: ...


@runtime_checkable
class ChatProvider(Protocol):
    def generate_reply(
        self,
        *,
        utterance: dict,
        context_events: list[dict],
        character: dict,
        memory_snapshot: dict,
        retrieval_context: list[dict],
        emotion_state: dict,
    ) -> dict: ...


@runtime_checkable
class StreamingChatProvider(Protocol):
    def stream_reply(
        self,
        *,
        utterance: dict,
        context_events: list[dict],
        character: dict,
        memory_snapshot: dict,
        retrieval_context: list[dict],
        emotion_state: dict,
    ) -> Iterable[dict]: ...


@runtime_checkable
class TurnClassifier(Protocol):
    def classify_turn(self, *, prompt: str) -> str: ...


@runtime_checkable
class ScreenAnalyzer(Protocol):
    def analyze_screen(self, *, prompt: str, image_base64: str, mime_type: str) -> str: ...


@runtime_checkable
class EmbeddingProvider(Protocol):
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


@runtime_checkable
class TtsProvider(Protocol):
    def synthesize(self, *, text: str, affect_tag: str, voice_profile: dict) -> dict: ...


@dataclass
class TtsStreamSession:
    stream_id: str
    mime_type: str
    sample_rate: int
    channels: int
    encoding: str
    chunks: list[bytes]


@runtime_checkable
class StreamingTtsProvider(Protocol):
    def synthesize_stream(self, *, text: str, affect_tag: str, voice_profile: dict) -> TtsStreamSession: ...


@runtime_checkable
class IncrementalTtsStreamSession(Protocol):
    stream_id: str
    sample_rate: int
    channels: int
    encoding: str

    def append_text_segment(self, text: str) -> list[bytes]: ...

    def finish(self) -> list[bytes]: ...

    def cancel(self) -> None: ...


@runtime_checkable
class IncrementalStreamingTtsProvider(Protocol):
    def open_stream(
        self,
        *,
        affect_tag: str,
        voice_profile: dict,
    ) -> IncrementalTtsStreamSession: ...


@runtime_checkable
class VectorStoreProvider(Protocol):
    def retrieve(self, *, query: str, limit: int = 4) -> list[dict]: ...


@runtime_checkable
class MemoryRepository(Protocol):
    def load_snapshot(self, session_id: str) -> dict: ...

    def persist_turn(
        self,
        *,
        session_id: str,
        turn_id: str,
        utterance: dict,
        reply: dict,
        emotion_state: dict,
    ) -> None: ...
