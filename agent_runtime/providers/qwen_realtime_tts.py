from __future__ import annotations

import base64
import logging
import threading
import time
from uuid import uuid4

from .base import IncrementalTtsStreamSession, ProviderConfigurationError, TtsStreamSession
from agent_runtime.tts_style import resolve_tts_style

logger = logging.getLogger(__name__)


class _RealtimeChunkCollector:
    def __init__(self) -> None:
        self.complete_event = threading.Event()
        self.response_done_event = threading.Event()
        self.audio_chunks: list[bytes] = []
        self.error: str | None = None
        self.session_id: str | None = None

    def on_open(self) -> None:
        return None

    def on_close(self, _close_status_code, _close_msg) -> None:
        # Signal all waiters so they don't block if the connection drops
        # before a response is received.
        if not self.response_done_event.is_set():
            if self.error is None:
                self.error = f"WebSocket closed unexpectedly (code={_close_status_code})"
            self.response_done_event.set()
        self.complete_event.set()

    def on_event(self, response: dict) -> None:
        event_type = response.get("type", "")
        if event_type == "session.created":
            self.session_id = response.get("session", {}).get("id")
            return
        if event_type == "response.audio.delta":
            delta = response.get("delta")
            if delta:
                self.audio_chunks.append(base64.b64decode(delta))
            return
        if event_type in {"response.audio.done", "response.done"}:
            self.response_done_event.set()
            return
        if event_type == "response.error":
            self.error = response.get("message") or "Qwen realtime TTS returned an error."
            self.response_done_event.set()
            self.complete_event.set()
            return
        if event_type == "session.finished":
            self.response_done_event.set()
            self.complete_event.set()

    def wait_for_finished(self, *, timeout_seconds: float = 30.0) -> None:
        if not self.complete_event.wait(timeout=timeout_seconds):
            raise TimeoutError("Timed out while waiting for realtime TTS audio.")

    def wait_for_response_done(self, *, timeout_seconds: float = 15.0) -> None:
        if not self.response_done_event.wait(timeout=timeout_seconds):
            raise TimeoutError("Timed out while waiting for realtime TTS response audio.")

    def reset_response(self) -> None:
        # Don't clear if the connection is already finished/closed —
        # otherwise a subsequent wait_for_response_done would block forever
        # on a dead connection.
        if not self.complete_event.is_set():
            self.response_done_event.clear()

    def drain_audio_chunks(self) -> list[bytes]:
        chunks = list(self.audio_chunks)
        self.audio_chunks.clear()
        return chunks


class _QwenIncrementalTtsSession:
    def __init__(self, *, client, collector: _RealtimeChunkCollector) -> None:
        self._client = client
        self._collector = collector
        self.stream_id = collector.session_id or f"qwen-stream-{uuid4().hex[:8]}"
        self.sample_rate = 24000
        self.channels = 1
        self.encoding = "pcm_s16le"

    def append_text_segment(self, text: str) -> list[bytes]:
        if not text.strip():
            return []
        self._collector.reset_response()
        self._client.append_text(text)
        self._client.commit()
        self._collector.wait_for_response_done()
        if self._collector.error:
            raise RuntimeError(f"Qwen realtime TTS error: {self._collector.error}")
        return self._collector.drain_audio_chunks()

    def finish(self) -> list[bytes]:
        self._collector.reset_response()
        try:
            self._client.finish()
            self._collector.wait_for_finished()
            if self._collector.error:
                raise RuntimeError(f"Qwen realtime TTS error: {self._collector.error}")
            return self._collector.drain_audio_chunks()
        finally:
            try:
                self._client.close()
            except Exception:
                pass

    def cancel(self) -> None:
        try:
            self._client.cancel_response()
        except Exception:
            pass
        try:
            self._client.close()
        except Exception:
            pass


_CONNECT_TIMEOUT_SECONDS = 15
"""SDK default is 5 s which is too short for cross-region connections
(e.g. Japan → China).  We monkey-patch the polling timeout to this value."""

_MAX_CONNECT_ATTEMPTS = 2
"""Retry the WebSocket handshake once on timeout before giving up."""

_WS_PING_INTERVAL_SECONDS = 15
"""Send WebSocket ping frames at this interval to prevent server-side
idle timeout.  DashScope closes idle connections after ~30 s; pinging
every 15 s keeps the connection alive as a secondary defense (the primary
fix is lazy-opening the stream only when text is ready)."""

_WS_PING_TIMEOUT_SECONDS = 10
"""If the server does not respond with a pong within this many seconds,
consider the connection dead and close it."""


def _patch_connect_timeout(client, timeout: int = _CONNECT_TIMEOUT_SECONDS) -> None:
    """Replace the SDK's hard-coded 5 s poll loop with a longer *timeout*.

    The upstream ``QwenTtsRealtime.connect()`` contains::

        timeout = 5
        while not connected and elapsed < timeout: …

    We cannot change the constant without modifying the installed package, so
    we override ``connect`` on this instance with an equivalent that uses our
    own timeout.

    In addition to a configurable timeout, this patch captures errors raised
    by the WebSocket thread (e.g. HTTP 401 from the server) so that we can
    fail fast with a descriptive message instead of waiting for the full
    timeout to elapse.
    """
    import websocket as _ws_mod

    def _connect_with_timeout() -> None:
        # Mutable container so the WS thread can signal errors to the
        # polling loop on the main thread.
        ws_error: list[Exception | None] = [None]
        ws_thread_done = threading.Event()

        # Wrap the SDK's on_error so we capture the exception.
        _original_on_error = client.on_error

        def _capturing_on_error(ws, error):
            ws_error[0] = error if isinstance(error, Exception) else Exception(str(error))
            ws_thread_done.set()
            # Still call the original so the SDK can do its own cleanup.
            try:
                _original_on_error(ws, error)
            except Exception:
                pass  # SDK's on_error re-raises; swallow it here.

        # Similarly detect when run_forever exits (e.g. after an error or
        # server-initiated close) so we stop polling immediately.
        def _run_forever_then_signal():
            try:
                client.ws.run_forever(
                    ping_interval=_WS_PING_INTERVAL_SECONDS,
                    ping_timeout=_WS_PING_TIMEOUT_SECONDS,
                )
            finally:
                ws_thread_done.set()

        client.ws = _ws_mod.WebSocketApp(
            client.url,
            header=client._get_websocket_header(),
            on_message=client.on_message,
            on_error=_capturing_on_error,
            on_close=client.on_close,
        )
        client.thread = threading.Thread(target=_run_forever_then_signal)
        client.thread.daemon = True
        client.thread.start()

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            # Fast-fail if the WS thread encountered an error or exited.
            if ws_error[0] is not None:
                err = ws_error[0]
                # Extract a human-readable message from the handshake error.
                err_str = str(err)
                if "401" in err_str:
                    raise ConnectionError(
                        f"DashScope WebSocket 鉴权失败 (HTTP 401)。"
                        f"请检查 DASHSCOPE_API_KEY 是否有效。"
                        f"\n  Detail: {err_str}"
                    )
                raise ConnectionError(
                    f"WebSocket connection to {client.url} failed: {err_str}"
                )
            if ws_thread_done.is_set():
                # run_forever exited without setting an error — likely a
                # server-initiated close before we could even finish the
                # handshake.
                raise ConnectionError(
                    f"WebSocket to {client.url} closed before the "
                    f"connection was established."
                )
            sock = client.ws.sock
            if sock and sock.connected:
                break
            time.sleep(0.1)
        else:
            raise TimeoutError(
                f"WebSocket connection to {client.url} could not be "
                f"established within {timeout}s. Please check your network "
                f"connection, firewall settings, or server status."
            )
        client.callback.on_open()

    client.connect = _connect_with_timeout


class QwenRealtimeTtsProvider:
    def __init__(
        self,
        *,
        api_key: str,
        voice_id: str,
        model: str = "qwen3-tts-vc-realtime-2026-01-15",
    ) -> None:
        self.api_key = api_key.strip()
        self.voice_id = voice_id.strip()
        self.model = model

    def open_stream(self, *, affect_tag: str, voice_profile: dict) -> IncrementalTtsStreamSession:
        active_voice_id = (voice_profile.get("qwen_voice_id") or self.voice_id or "").strip()
        if not self.api_key:
            raise ProviderConfigurationError("tts", "缺少 DASHSCOPE_API_KEY，无法启用 Qwen 实时语音。")
        if not active_voice_id:
            raise ProviderConfigurationError("tts", "缺少角色 voice id，无法启用 Qwen 实时语音。")
        style = resolve_tts_style(affect_tag, voice_profile)

        try:
            import dashscope
            from dashscope.audio.qwen_tts_realtime import AudioFormat, QwenTtsRealtime, QwenTtsRealtimeCallback
        except ImportError as exc:  # pragma: no cover - exercised only when dependency missing.
            raise ProviderConfigurationError(
                "tts",
                "未安装 DashScope Python SDK，无法启用 Qwen 实时语音。",
            ) from exc

        dashscope.api_key = self.api_key

        last_exc: Exception | None = None
        for attempt in range(1, _MAX_CONNECT_ATTEMPTS + 1):
            collector = _RealtimeChunkCollector()
            callback = type(
                "AwaSubaruRealtimeCallback",
                (QwenTtsRealtimeCallback,),
                {
                    "on_open": lambda _self: collector.on_open(),
                    "on_close": lambda _self, code, msg: collector.on_close(code, msg),
                    "on_event": lambda _self, response: collector.on_event(response),
                },
            )()
            # Let the SDK build its own default URL (includes ?model=…) so
            # future SDK URL changes take effect automatically.
            # Always use self.model (cloud model ID like qwen3-tts-vc-realtime-latest).
            # voice_profile["qwen_target_model"] is the LOCAL TTS model name
            # (e.g. qwen3-tts-12hz-1.7b) which is invalid for the cloud API.
            client = QwenTtsRealtime(
                model=self.model,
                callback=callback,
            )
            _patch_connect_timeout(client)

            try:
                client.connect()
                client.update_session(
                    voice=active_voice_id,
                    response_format=AudioFormat.PCM_24000HZ_MONO_16BIT,
                    mode="commit",
                    volume=style["qwen_volume"],
                    speech_rate=style["qwen_speech_rate"],
                    pitch_rate=style["qwen_pitch_rate"],
                    instructions=style["qwen_instructions"],
                )
                return _QwenIncrementalTtsSession(client=client, collector=collector)
            except Exception as exc:
                last_exc = exc
                close_method = getattr(client, "close", None)
                if callable(close_method):
                    try:
                        close_method()
                    except Exception:
                        pass
                # Auth / config errors should not be retried.
                if isinstance(exc, ConnectionError) and "401" in str(exc):
                    raise ProviderConfigurationError(
                        "tts",
                        "DashScope API Key 无效 (HTTP 401)。请在设置中更新 API Key。",
                    ) from exc
                if attempt < _MAX_CONNECT_ATTEMPTS and isinstance(exc, (TimeoutError, ConnectionError)):
                    logger.warning(
                        "Qwen realtime TTS connection attempt %d/%d failed (%s), retrying…",
                        attempt,
                        _MAX_CONNECT_ATTEMPTS,
                        type(exc).__name__,
                    )
                    continue
                raise RuntimeError(
                    f"Qwen realtime TTS failed after {attempt} attempt(s): {exc}"
                ) from exc

        # Should be unreachable, but satisfy type checkers.
        raise RuntimeError(f"Qwen realtime TTS failed: {last_exc}") from last_exc

    def synthesize_stream(self, *, text: str, affect_tag: str, voice_profile: dict) -> TtsStreamSession:
        if not text.strip():
            raise ProviderConfigurationError("tts", "没有可播报的文本。")
        session = self.open_stream(affect_tag=affect_tag, voice_profile=voice_profile)
        chunks = session.append_text_segment(text)
        chunks.extend(session.finish())
        if not chunks:
            raise RuntimeError("Qwen realtime TTS did not return any audio chunks.")

        return TtsStreamSession(
            stream_id=session.stream_id,
            mime_type="audio/pcm",
            sample_rate=session.sample_rate,
            channels=session.channels,
            encoding=session.encoding,
            chunks=chunks,
        )
