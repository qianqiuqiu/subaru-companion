from __future__ import annotations

from agent_runtime.providers.openai import OpenAiChatProvider


class _FakeNotFoundError(Exception):
    def __init__(self, message: str = "Error code: 404") -> None:
        super().__init__(message)
        self.status_code = 404


class _FakeResponsesApi:
    def create(self, **kwargs):
        raise _FakeNotFoundError()


class _FakeChatCompletionsApi:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return type(
            "FakeChatCompletion",
            (),
            {
                "choices": [
                    type(
                        "FakeChoice",
                        (),
                        {
                            "message": type(
                                "FakeMessage",
                                (),
                                {"content": "  你好呀，我在。  "},
                            )()
                        },
                    )()
                ]
            },
        )()


class _FakeOpenAIClient:
    def __init__(self) -> None:
        self.responses = _FakeResponsesApi()
        self.chat = type("FakeChatApi", (), {"completions": _FakeChatCompletionsApi()})()


def test_openai_provider_uses_chat_completions_for_third_party_base_url(monkeypatch):
    """Third-party OpenAI-compatible providers (DouBao, GLM, etc.) should go
    directly to Chat Completions API, never attempting the Responses API."""
    fake_client = _FakeOpenAIClient()

    monkeypatch.setattr(
        "agent_runtime.providers.openai.OpenAI",
        lambda *args, **kwargs: fake_client,
    )

    provider = OpenAiChatProvider(
        api_key="sk-test",
        base_url="https://ark.cn-beijing.volces.com/api/coding/v3",
        model="doubao-seed-2-0-lite-260215",
    )

    # Responses API should NOT be used — verify the flag
    assert not provider._use_responses_api

    result = provider.generate_reply(
        utterance={"text": "你好啊"},
        context_events=[],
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

    assert fake_client.chat.completions.calls
    assert fake_client.chat.completions.calls[0]["model"] == "doubao-seed-2-0-lite-260215"
    assert fake_client.chat.completions.calls[0]["messages"][0]["role"] == "system"
    assert fake_client.chat.completions.calls[0]["messages"][1]["role"] == "user"
    assert result["text"] == "你好呀，我在。"
    assert result["debug_meta"]["engine"] == "openai-chat-completions"


def test_openai_provider_uses_responses_api_for_native_openai(monkeypatch):
    """When base_url is None (default OpenAI), the Responses API path is used."""
    monkeypatch.setattr(
        "agent_runtime.providers.openai.OpenAI",
        lambda *args, **kwargs: _FakeOpenAIClient(),
    )

    provider = OpenAiChatProvider(api_key="sk-test", model="gpt-4.1-mini")
    assert provider._use_responses_api

    provider_explicit = OpenAiChatProvider(
        api_key="sk-test",
        base_url="https://api.openai.com/v1",
        model="gpt-4.1-mini",
    )
    assert provider_explicit._use_responses_api


def test_openai_provider_falls_back_to_chat_completions_on_responses_404(monkeypatch):
    """When using native OpenAI, a 404 from the Responses API still triggers
    the Chat Completions fallback."""
    fake_client = _FakeOpenAIClient()

    monkeypatch.setattr(
        "agent_runtime.providers.openai.OpenAI",
        lambda *args, **kwargs: fake_client,
    )

    # Use api.openai.com so _use_responses_api=True, then the 404 triggers fallback
    provider = OpenAiChatProvider(
        api_key="sk-test",
        base_url="https://api.openai.com/v1",
        model="gpt-4.1-mini",
    )

    result = provider.generate_reply(
        utterance={"text": "你好啊"},
        context_events=[],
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

    assert fake_client.chat.completions.calls
    assert result["text"] == "你好呀，我在。"
    assert result["debug_meta"]["engine"] == "openai-chat-completions-fallback"
