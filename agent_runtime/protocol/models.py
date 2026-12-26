from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, TypeAdapter


class UserTextEvent(BaseModel):
    type: Literal["user_text"]
    text: str
    timestamp: int


class UserSpeechTranscriptEvent(BaseModel):
    type: Literal["user_speech_transcript"]
    text: str
    origin: Literal["renderer", "asr"] = "renderer"
    timestamp: int


class ScreenSnapshotEvent(BaseModel):
    type: Literal["screen_snapshot"]
    image_base64: str = Field(alias="imageBase64")
    mime_type: str = Field(alias="mimeType")
    timestamp: int


class ActiveAppContextEvent(BaseModel):
    type: Literal["active_app_context"]
    app_name: str | None = Field(default=None, alias="appName")
    window_title: str | None = Field(default=None, alias="windowTitle")
    timestamp: int


ContextEvent = Annotated[
    Union[
        UserTextEvent,
        UserSpeechTranscriptEvent,
        ScreenSnapshotEvent,
        ActiveAppContextEvent,
    ],
    Field(discriminator="type"),
]


class AudioInput(BaseModel):
    audio_base64: str = Field(alias="audioBase64")
    mime_type: str | None = Field(default=None, alias="mimeType")


class ScreenCapturePayload(BaseModel):
    image_base64: str = Field(alias="imageBase64")
    mime_type: str = Field(alias="mimeType")
    app_name: str | None = Field(default=None, alias="appName")
    window_title: str | None = Field(default=None, alias="windowTitle")
    captured_at: int | None = Field(default=None, alias="capturedAt")


class InitializeMessage(BaseModel):
    type: Literal["initialize"]
    session_id: str = Field(alias="sessionId")
    data_directory: str = Field(alias="dataDirectory")
    episode_idle_split_hours: float | None = Field(default=None, alias="episodeIdleSplitHours")
    debug: bool = False


class SubmitContextMessage(BaseModel):
    type: Literal["submit_context"]
    session_id: str = Field(alias="sessionId")
    turn_id: str = Field(alias="turnId")
    events: list[ContextEvent]
    audio_input: AudioInput | None = Field(default=None, alias="audioInput")


class CancelTurnMessage(BaseModel):
    type: Literal["cancel_turn"]
    session_id: str = Field(alias="sessionId")
    turn_id: str = Field(alias="turnId")


class UpdateSettingsMessage(BaseModel):
    type: Literal["update_settings"]
    settings: dict


class HealthCheckMessage(BaseModel):
    type: Literal["health_check"]
    request_id: str | None = Field(default=None, alias="requestId")


class SubmitToolResultMessage(BaseModel):
    type: Literal["submit_tool_result"]
    session_id: str = Field(alias="sessionId")
    turn_id: str = Field(alias="turnId")
    tool_name: Literal["capture_screen"] = Field(alias="toolName")
    payload: ScreenCapturePayload | None = None
    error: str | None = None


class ProactiveTriggerMessage(BaseModel):
    type: Literal["proactive_trigger"]
    session_id: str = Field(alias="sessionId")
    trigger_id: str = Field(alias="triggerId")
    trigger_kind: str = Field(alias="triggerKind")
    context: dict = {}


InputMessage = Annotated[
    Union[
        InitializeMessage,
        SubmitContextMessage,
        CancelTurnMessage,
        UpdateSettingsMessage,
        HealthCheckMessage,
        SubmitToolResultMessage,
        ProactiveTriggerMessage,
    ],
    Field(discriminator="type"),
]

INPUT_MESSAGE_ADAPTER = TypeAdapter(InputMessage)


def parse_input_message(payload: dict) -> InputMessage:
    return INPUT_MESSAGE_ADAPTER.validate_python(payload)


class StateUpdatedMessage(BaseModel):
    type: Literal["state_updated"]
    state: Literal["idle", "listening", "thinking", "speaking", "cooldown", "error"]
    mood_tag: Literal["calm", "warm", "playful", "focused", "concerned", "sleepy"] = Field(
        alias="moodTag"
    )
    hint: str | None = None


class AudioReadyMessage(BaseModel):
    type: Literal["audio_ready"]
    audio_base64: str = Field(alias="audioBase64")
    duration_ms: int = Field(alias="durationMs")
    mood_tag: Literal["calm", "warm", "playful", "focused", "concerned", "sleepy"] = Field(
        alias="moodTag"
    )


class AudioStreamStartedMessage(BaseModel):
    type: Literal["audio_stream_started"]
    stream_id: str = Field(alias="streamId")
    sample_rate: int = Field(alias="sampleRate")
    channels: int
    encoding: Literal["pcm_s16le"]
    mood_tag: Literal["calm", "warm", "playful", "focused", "concerned", "sleepy"] = Field(
        alias="moodTag"
    )


class AudioChunkMessage(BaseModel):
    type: Literal["audio_chunk"]
    stream_id: str = Field(alias="streamId")
    sequence: int
    audio_base64: str = Field(alias="audioBase64")


class AudioStreamFinishedMessage(BaseModel):
    type: Literal["audio_stream_finished"]
    stream_id: str = Field(alias="streamId")


class AudioStreamFailedMessage(BaseModel):
    type: Literal["audio_stream_failed"]
    stream_id: str = Field(alias="streamId")
    message: str
    recoverable: bool


class AudioStreamCancelledMessage(BaseModel):
    type: Literal["audio_stream_cancelled"]
    stream_id: str = Field(alias="streamId")


class ErrorStateMessage(BaseModel):
    type: Literal["error_state"]
    state: Literal["error"] = "error"
    message: str
    recoverable: bool


class SettingsNeededMessage(BaseModel):
    type: Literal["settings_needed"]
    provider: Literal["asr", "persona", "tts"]
    message: str


class HealthStatusMessage(BaseModel):
    type: Literal["health_status"]
    healthy: bool
    detail: str | None = None


class DebugEventMessage(BaseModel):
    type: Literal["debug_event"]
    name: str
    payload: dict


class ToolRequestMessage(BaseModel):
    type: Literal["tool_request"]
    turn_id: str = Field(alias="turnId")
    tool_name: Literal["capture_screen"] = Field(alias="toolName")
    capture_mode: Literal["full"] = Field(default="full", alias="captureMode")
    implicit: bool = True


OutputMessage = Annotated[
    Union[
        StateUpdatedMessage,
        AudioReadyMessage,
        AudioStreamStartedMessage,
        AudioChunkMessage,
        AudioStreamFinishedMessage,
        AudioStreamFailedMessage,
        AudioStreamCancelledMessage,
        ErrorStateMessage,
        SettingsNeededMessage,
        HealthStatusMessage,
        DebugEventMessage,
        ToolRequestMessage,
    ],
    Field(discriminator="type"),
]

OUTPUT_MESSAGE_ADAPTER = TypeAdapter(OutputMessage)


def serialize_output_message(payload: OutputMessage | dict) -> str:
    if isinstance(payload, BaseModel):
        return payload.model_dump_json(by_alias=True, exclude_none=True)

    validated = OUTPUT_MESSAGE_ADAPTER.validate_python(payload)
    return validated.model_dump_json(by_alias=True, exclude_none=True)
