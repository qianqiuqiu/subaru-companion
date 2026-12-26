import asyncio
import base64
import json
import threading
import pytest
import websockets
from agent_runtime.providers.qwen_local_tts import QwenLocalTtsProvider


def _make_fake_server(port: int):
    """Start a minimal fake WS TTS server on a background thread."""

    async def handler(ws):
        async for raw in ws:
            msg = json.loads(raw)
            if msg["type"] == "ping":
                await ws.send(json.dumps({
                    "type": "pong", "profiles": ["base_cn16"], "model": "fake", "device": "cpu"
                }))
            elif msg["type"] == "synthesize":
                fake_pcm = b"\x00\x00" * 2400
                await ws.send(json.dumps({
                    "type": "audio_chunk",
                    "request_id": msg["request_id"],
                    "sequence": 0,
                    "audio_base64": base64.b64encode(fake_pcm).decode(),
                    "sample_rate": 24000,
                    "channels": 1,
                }))
                await ws.send(json.dumps({
                    "type": "done", "request_id": msg["request_id"]
                }))

    loop = asyncio.new_event_loop()
    server = None

    async def start():
        nonlocal server
        server = await websockets.serve(handler, "127.0.0.1", port)

    loop.run_until_complete(start())
    t = threading.Thread(target=loop.run_forever, daemon=True)
    t.start()
    return loop, server


@pytest.fixture
def fake_server():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    loop, server = _make_fake_server(port)
    yield port
    server.close()
    loop.call_soon_threadsafe(loop.stop)


def test_open_stream_and_append_text_segment(fake_server):
    port = fake_server
    provider = QwenLocalTtsProvider(ws_url=f"ws://127.0.0.1:{port}", default_profile="base_cn16")
    session = provider.open_stream(
        affect_tag="warm",
        voice_profile={"rate": 0, "volume": 90},
    )
    assert session.sample_rate == 24000
    assert session.encoding == "pcm_s16le"

    chunks = session.append_text_segment("hello")
    assert len(chunks) > 0
    assert isinstance(chunks[0], bytes)

    remaining = session.finish()
    assert isinstance(remaining, list)


def test_synthesize_stream(fake_server):
    port = fake_server
    provider = QwenLocalTtsProvider(ws_url=f"ws://127.0.0.1:{port}", default_profile="base_cn16")
    result = provider.synthesize_stream(
        text="hello",
        affect_tag="calm",
        voice_profile={"rate": 0, "volume": 90},
    )
    assert result.sample_rate == 24000
    assert len(result.chunks) > 0
