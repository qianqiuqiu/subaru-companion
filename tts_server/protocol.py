from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SynthesizeRequest:
    request_id: str
    text: str
    profile: str
    language: str
    affect_style: dict = field(default_factory=dict)


@dataclass
class CancelRequest:
    request_id: str


@dataclass
class PingRequest:
    pass


@dataclass
class ReloadProfilesRequest:
    pass


ClientMessage = SynthesizeRequest | CancelRequest | PingRequest | ReloadProfilesRequest


def parse_client_message(raw: dict) -> ClientMessage:
    msg_type = raw.get("type")
    if msg_type == "synthesize":
        return SynthesizeRequest(
            request_id=raw["request_id"],
            text=raw["text"],
            profile=raw["profile"],
            language=raw.get("language", "Chinese"),
            affect_style=raw.get("affect_style", {}),
        )
    if msg_type == "cancel":
        return CancelRequest(request_id=raw["request_id"])
    if msg_type == "ping":
        return PingRequest()
    if msg_type == "reload_profiles":
        return ReloadProfilesRequest()
    raise ValueError(f"Unknown message type: {msg_type}")


@dataclass
class AudioChunkResponse:
    request_id: str
    sequence: int
    audio_base64: str
    sample_rate: int
    channels: int


@dataclass
class DoneResponse:
    request_id: str


@dataclass
class ErrorResponse:
    request_id: str
    message: str


@dataclass
class PongResponse:
    profiles: list[str]
    model: str
    device: str


ServerMessage = AudioChunkResponse | DoneResponse | ErrorResponse | PongResponse


def serialize_server_message(msg: ServerMessage) -> dict:
    if isinstance(msg, AudioChunkResponse):
        return {
            "type": "audio_chunk",
            "request_id": msg.request_id,
            "sequence": msg.sequence,
            "audio_base64": msg.audio_base64,
            "sample_rate": msg.sample_rate,
            "channels": msg.channels,
        }
    if isinstance(msg, DoneResponse):
        return {"type": "done", "request_id": msg.request_id}
    if isinstance(msg, ErrorResponse):
        return {"type": "error", "request_id": msg.request_id, "message": msg.message}
    if isinstance(msg, PongResponse):
        return {
            "type": "pong",
            "profiles": msg.profiles,
            "model": msg.model,
            "device": msg.device,
        }
    raise TypeError(f"Unknown server message: {type(msg)}")
