from __future__ import annotations

import base64
import json
from uuid import uuid4

from .base import IncrementalTtsStreamSession, ProviderConfigurationError, TtsStreamSession
from agent_runtime.tts_style import resolve_tts_style


class _QwenLocalTtsSession:
    def __init__(self, *, ws, profile: str, affect_style: dict) -> None:
        self._ws = ws
        self._profile = profile
        self._affect_style = affect_style
        self._closed = False
        self.stream_id = f"local-{uuid4().hex[:8]}"
        self.sample_rate = 24000
        self.channels = 1
        self.encoding = "pcm_s16le"

    def append_text_segment(self, text: str) -> list[bytes]:
        if not text.strip() or self._closed:
            return []

        request_id = f"{self.stream_id}-{uuid4().hex[:6]}"
        self._ws.send(json.dumps({
            "type": "synthesize",
            "request_id": request_id,
            "text": text,
            "profile": self._profile,
            "language": "Chinese",
            "affect_style": self._affect_style,
        }))

        chunks: list[bytes] = []
        while True:
            raw = json.loads(self._ws.recv())
            if raw["type"] == "audio_chunk" and raw["request_id"] == request_id:
                chunks.append(base64.b64decode(raw["audio_base64"]))
            elif raw["type"] == "done" and raw["request_id"] == request_id:
                break
            elif raw["type"] == "error" and raw["request_id"] == request_id:
                raise RuntimeError(f"TTS server error: {raw.get('message', 'unknown')}")
        return chunks

    def finish(self) -> list[bytes]:
        self._closed = True
        try:
            self._ws.close()
        except Exception:
            pass
        return []

    def cancel(self) -> None:
        self._closed = True
        try:
            self._ws.close()
        except Exception:
            pass


class QwenLocalTtsProvider:
    def __init__(self, *, ws_url: str, default_profile: str = "base_cn16") -> None:
        self.ws_url = ws_url.rstrip("/")
        self.default_profile = default_profile

    def _connect(self):
        import os
        from websocket import create_connection
        # Temporarily remove ALL proxy env vars so localhost connections are not
        # routed through any system HTTP/SOCKS proxy that may be configured.
        _proxy_names = ("http_proxy", "https_proxy", "all_proxy", "socks_proxy", "no_proxy")
        _proxy_keys = [k for k in os.environ if k.lower() in _proxy_names]
        _saved = {k: os.environ.pop(k) for k in _proxy_keys}
        try:
            ws = create_connection(self.ws_url, timeout=10, http_no_proxy=["*"])
            # Use a generous recv timeout: TTS synthesis for longer text can
            # take well over 10 seconds depending on model and hardware.
            ws.settimeout(120)
            return ws
        except Exception as exc:
            raise ProviderConfigurationError(
                "tts", f"无法连接本地 TTS 服务 {self.ws_url}: {exc}"
            ) from exc
        finally:
            os.environ.update(_saved)

    def _build_affect_style(self, affect_tag: str, voice_profile: dict) -> dict:
        style = resolve_tts_style(affect_tag, voice_profile)
        return {
            "temperature": style.get("local_temperature", 0.9),
            "speed_factor": style.get("local_speed_factor", 1.0),
            "pitch_semitones": style.get("local_pitch_semitones", 0.0),
        }

    def open_stream(self, *, affect_tag: str, voice_profile: dict) -> IncrementalTtsStreamSession:
        ws = self._connect()
        affect_style = self._build_affect_style(affect_tag, voice_profile)
        profile = voice_profile.get("local_profile", self.default_profile)
        return _QwenLocalTtsSession(ws=ws, profile=profile, affect_style=affect_style)

    def synthesize_stream(self, *, text: str, affect_tag: str, voice_profile: dict) -> TtsStreamSession:
        if not text.strip():
            raise ProviderConfigurationError("tts", "没有可播报的文本。")
        session = self.open_stream(affect_tag=affect_tag, voice_profile=voice_profile)
        chunks = session.append_text_segment(text)
        chunks.extend(session.finish())
        return TtsStreamSession(
            stream_id=session.stream_id,
            mime_type="audio/pcm",
            sample_rate=session.sample_rate,
            channels=session.channels,
            encoding=session.encoding,
            chunks=chunks,
        )
