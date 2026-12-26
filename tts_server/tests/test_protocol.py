import pytest
from tts_server.protocol import (
    parse_client_message,
    SynthesizeRequest,
    CancelRequest,
    PingRequest,
    ReloadProfilesRequest,
    AudioChunkResponse,
    DoneResponse,
    ErrorResponse,
    PongResponse,
    serialize_server_message,
)


def test_parse_synthesize_message():
    raw = {
        "type": "synthesize",
        "request_id": "req-001",
        "text": "hello",
        "profile": "base_cn16",
        "language": "Chinese",
    }
    msg = parse_client_message(raw)
    assert isinstance(msg, SynthesizeRequest)
    assert msg.request_id == "req-001"
    assert msg.text == "hello"
    assert msg.profile == "base_cn16"
    assert msg.language == "Chinese"
    assert msg.affect_style == {}


def test_parse_synthesize_with_affect_style():
    raw = {
        "type": "synthesize",
        "request_id": "req-002",
        "text": "test",
        "profile": "p",
        "language": "Chinese",
        "affect_style": {"temperature": 0.8, "speed_factor": 1.1},
    }
    msg = parse_client_message(raw)
    assert isinstance(msg, SynthesizeRequest)
    assert msg.affect_style["temperature"] == 0.8
    assert msg.affect_style["speed_factor"] == 1.1


def test_parse_cancel_message():
    raw = {"type": "cancel", "request_id": "req-001"}
    msg = parse_client_message(raw)
    assert isinstance(msg, CancelRequest)
    assert msg.request_id == "req-001"


def test_parse_ping_message():
    msg = parse_client_message({"type": "ping"})
    assert isinstance(msg, PingRequest)


def test_parse_reload_profiles():
    msg = parse_client_message({"type": "reload_profiles"})
    assert isinstance(msg, ReloadProfilesRequest)


def test_parse_unknown_type_raises():
    with pytest.raises(ValueError, match="Unknown message type"):
        parse_client_message({"type": "bogus"})


def test_serialize_audio_chunk():
    msg = AudioChunkResponse(
        request_id="req-001", sequence=0, audio_base64="AAAA", sample_rate=24000, channels=1
    )
    result = serialize_server_message(msg)
    assert result["type"] == "audio_chunk"
    assert result["sequence"] == 0


def test_serialize_done():
    result = serialize_server_message(DoneResponse(request_id="req-001"))
    assert result == {"type": "done", "request_id": "req-001"}


def test_serialize_error():
    result = serialize_server_message(ErrorResponse(request_id="req-001", message="boom"))
    assert result["type"] == "error"
    assert result["message"] == "boom"


def test_serialize_pong():
    msg = PongResponse(profiles=["base_cn16"], model="Qwen3-TTS", device="cuda:0")
    result = serialize_server_message(msg)
    assert result["type"] == "pong"
    assert result["profiles"] == ["base_cn16"]
