import asyncio
import json
import pytest
import pytest_asyncio
import websockets
from tts_server.server import create_tts_server
from tts_server.engine import StreamingEngine
from tts_server.fake_model import FakeQwen3TTSModel


@pytest.fixture
def engine():
    model = FakeQwen3TTSModel()
    return StreamingEngine(
        model=model,
        default_profile="base_cn16",
        prompt_cache={"base_cn16": "fake-prompt"},
    )


@pytest_asyncio.fixture
async def server(engine):
    srv = await create_tts_server(engine, profiles=["base_cn16"], model_name="test", device="cpu", host="127.0.0.1", port=0)
    port = srv.sockets[0].getsockname()[1]
    yield port
    srv.close()
    await srv.wait_closed()


@pytest.mark.asyncio
async def test_ping_pong(server):
    port = server
    async with websockets.connect(f"ws://127.0.0.1:{port}", proxy=None) as ws:
        await ws.send(json.dumps({"type": "ping"}))
        response = json.loads(await ws.recv())
        assert response["type"] == "pong"
        assert "base_cn16" in response["profiles"]


@pytest.mark.asyncio
async def test_synthesize_returns_chunks_and_done(server):
    port = server
    async with websockets.connect(f"ws://127.0.0.1:{port}", proxy=None) as ws:
        await ws.send(json.dumps({
            "type": "synthesize",
            "request_id": "r1",
            "text": "hello world test",
            "profile": "base_cn16",
            "language": "Chinese",
        }))
        messages = []
        while True:
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
            messages.append(msg)
            if msg["type"] in ("done", "error"):
                break
        types = [m["type"] for m in messages]
        assert "audio_chunk" in types
        assert types[-1] == "done"
        chunk_seqs = [m["sequence"] for m in messages if m["type"] == "audio_chunk"]
        assert chunk_seqs == list(range(len(chunk_seqs)))


@pytest.mark.asyncio
async def test_synthesize_bad_profile_returns_error(server):
    port = server
    async with websockets.connect(f"ws://127.0.0.1:{port}", proxy=None) as ws:
        await ws.send(json.dumps({
            "type": "synthesize",
            "request_id": "r2",
            "text": "hello",
            "profile": "nonexistent",
            "language": "Chinese",
        }))
        msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
        assert msg["type"] == "error"
        assert msg["request_id"] == "r2"
