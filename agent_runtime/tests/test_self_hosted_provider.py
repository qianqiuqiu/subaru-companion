from __future__ import annotations

import json

from agent_runtime.providers.self_hosted import SelfHostedChatProvider


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_self_hosted_provider_sends_openai_chat_format_with_image_and_auth(monkeypatch):
    captured: dict = {}

    def fake_urlopen(request, timeout=None):
        captured["url"] = request.full_url
        captured["headers"] = {key.lower(): value for key, value in request.header_items()}
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return _FakeResponse({"choices": [{"message": {"content": "  好的，我看到了。  "}}]})

    monkeypatch.setattr("agent_runtime.providers.self_hosted.urllib_request.build_opener",
                        lambda *a, **kw: type("Opener", (), {"open": lambda self, req, **kw2: fake_urlopen(req, timeout=kw2.get("timeout"))})())

    provider = SelfHostedChatProvider(
        base_url="http://127.0.0.1:8001/v1",
        model="qwen3-vl-8b-instruct",
        api_key="self-hosted-key",
    )

    result = provider.generate_reply(
        utterance={"text": "你看看这个界面"},
        context_events=[
            {
                "type": "screen_snapshot",
                "image_base64": "abc123",
                "mime_type": "image/png",
                "timestamp": 1,
            }
        ],
        character={
            "display_name": "安和昴",
            "persona_core": "测试人格核心",
            "personality_facets": {},
            "style_guide": [],
            "role_guardrails": [],
            "scene_hints": {},
        },
        memory_snapshot={"summary": "", "user_facts": {}},
        retrieval_context=[],
        emotion_state={"mood_tag": "calm"},
    )

    assert captured["url"] == "http://127.0.0.1:8001/v1/chat/completions"
    assert captured["headers"]["authorization"] == "Bearer self-hosted-key"
    assert captured["body"]["model"] == "qwen3-vl-8b-instruct"
    user_message = captured["body"]["messages"][1]
    assert user_message["role"] == "user"
    assert user_message["content"][0]["type"] == "text"
    assert user_message["content"][1]["type"] == "image_url"
    assert user_message["content"][1]["image_url"]["url"] == "data:image/png;base64,abc123"
    assert result["text"] == "好的，我看到了。"
    assert result["debug_meta"]["engine"] == "self-hosted-chat-completions"


def test_self_hosted_provider_classify_turn_skips_auth_without_key(monkeypatch):
    captured: dict = {}

    def fake_urlopen(request, timeout=None):
        captured["headers"] = {key.lower(): value for key, value in request.header_items()}
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return _FakeResponse({"choices": [{"message": {"content": "{\"turn_mode\":\"chat_turn\"}"}}]})

    monkeypatch.setattr("agent_runtime.providers.self_hosted.urllib_request.build_opener",
                        lambda *a, **kw: type("Opener", (), {"open": lambda self, req, **kw2: fake_urlopen(req, timeout=kw2.get("timeout"))})())

    provider = SelfHostedChatProvider(
        base_url="http://127.0.0.1:8001/v1",
        model="qwen3-vl-8b-instruct",
    )

    result = provider.classify_turn(prompt="请判断这轮对话的模式")

    assert "authorization" not in captured["headers"]
    assert captured["body"]["messages"][0]["content"] == "请判断这轮对话的模式"
    assert result == '{"turn_mode":"chat_turn"}'
