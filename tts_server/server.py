from __future__ import annotations

import asyncio
import base64
import json
import logging
from typing import Any

import websockets
from websockets.server import WebSocketServerProtocol

from .engine import StreamingEngine
from .protocol import (
    AudioChunkResponse,
    CancelRequest,
    DoneResponse,
    ErrorResponse,
    PingRequest,
    PongResponse,
    ReloadProfilesRequest,
    SynthesizeRequest,
    parse_client_message,
    serialize_server_message,
)

logger = logging.getLogger(__name__)


class TtsConnectionHandler:
    def __init__(
        self,
        engine: StreamingEngine,
        profiles: list[str],
        model_name: str,
        device: str,
        on_reload_profiles: Any | None = None,
    ) -> None:
        self._engine = engine
        self._profiles = profiles
        self._model_name = model_name
        self._device = device
        self._on_reload_profiles = on_reload_profiles

    async def handle(self, ws: WebSocketServerProtocol) -> None:
        async for raw_message in ws:
            try:
                raw = json.loads(raw_message)
                msg = parse_client_message(raw)
            except (json.JSONDecodeError, ValueError, KeyError) as exc:
                await ws.send(json.dumps(serialize_server_message(
                    ErrorResponse(request_id="unknown", message=str(exc))
                )))
                continue

            if isinstance(msg, PingRequest):
                await ws.send(json.dumps(serialize_server_message(
                    PongResponse(profiles=self._profiles, model=self._model_name, device=self._device)
                )))
            elif isinstance(msg, SynthesizeRequest):
                await self._handle_synthesize(ws, msg)
            elif isinstance(msg, CancelRequest):
                pass
            elif isinstance(msg, ReloadProfilesRequest):
                if self._on_reload_profiles:
                    self._on_reload_profiles()

    async def _handle_synthesize(self, ws: WebSocketServerProtocol, req: SynthesizeRequest) -> None:
        use_streaming = hasattr(self._engine, "synthesize_streaming")

        if use_streaming:
            await self._handle_synthesize_streaming(ws, req)
        else:
            await self._handle_synthesize_batch(ws, req)

    async def _handle_synthesize_batch(self, ws: WebSocketServerProtocol, req: SynthesizeRequest) -> None:
        try:
            result = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self._engine.synthesize(
                    request_id=req.request_id,
                    text=req.text,
                    profile=req.profile,
                    language=req.language,
                    affect_style=req.affect_style,
                ),
            )
        except Exception as exc:
            await ws.send(json.dumps(serialize_server_message(
                ErrorResponse(request_id=req.request_id, message=str(exc))
            )))
            return

        for seq, chunk in enumerate(result.chunks):
            await ws.send(json.dumps(serialize_server_message(
                AudioChunkResponse(
                    request_id=req.request_id,
                    sequence=seq,
                    audio_base64=base64.b64encode(chunk).decode("ascii"),
                    sample_rate=result.sample_rate,
                    channels=result.channels,
                )
            )))

        await ws.send(json.dumps(serialize_server_message(
            DoneResponse(request_id=req.request_id)
        )))

    async def _handle_synthesize_streaming(self, ws: WebSocketServerProtocol, req: SynthesizeRequest) -> None:
        seq = 0
        try:
            loop = asyncio.get_event_loop()
            stream_iter = self._engine.synthesize_streaming(
                request_id=req.request_id,
                text=req.text,
                profile=req.profile,
                language=req.language,
                affect_style=req.affect_style,
            )
            # Run the blocking generator in a thread, pulling results one at a time
            import queue
            import threading

            q: queue.Queue = queue.Queue()
            sentinel = object()

            def _produce():
                try:
                    for result in stream_iter:
                        q.put(result)
                except Exception as exc:
                    q.put(exc)
                finally:
                    q.put(sentinel)

            thread = threading.Thread(target=_produce, daemon=True)
            thread.start()

            while True:
                item = await loop.run_in_executor(None, q.get)
                if item is sentinel:
                    break
                if isinstance(item, Exception):
                    await ws.send(json.dumps(serialize_server_message(
                        ErrorResponse(request_id=req.request_id, message=str(item))
                    )))
                    return

                for chunk in item.chunks:
                    await ws.send(json.dumps(serialize_server_message(
                        AudioChunkResponse(
                            request_id=req.request_id,
                            sequence=seq,
                            audio_base64=base64.b64encode(chunk).decode("ascii"),
                            sample_rate=item.sample_rate,
                            channels=item.channels,
                        )
                    )))
                    seq += 1

        except Exception as exc:
            await ws.send(json.dumps(serialize_server_message(
                ErrorResponse(request_id=req.request_id, message=str(exc))
            )))
            return

        await ws.send(json.dumps(serialize_server_message(
            DoneResponse(request_id=req.request_id)
        )))


async def create_tts_server(
    engine: StreamingEngine,
    profiles: list[str],
    model_name: str,
    device: str,
    host: str = "127.0.0.1",
    port: int = 9100,
    on_reload_profiles: Any | None = None,
) -> websockets.WebSocketServer:
    handler = TtsConnectionHandler(engine, profiles, model_name, device, on_reload_profiles)
    server = await websockets.serve(handler.handle, host, port)
    logger.info("TTS WebSocket server listening on %s:%d", host, port)
    return server
