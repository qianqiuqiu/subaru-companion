"""Tests for agent_runtime.proactive.prompt_builder."""
from agent_runtime.proactive.prompt_builder import build_proactive_system_addendum


def test_idle_companionship_addendum():
    text = build_proactive_system_addendum("idle_companionship")
    assert "安静" in text
    assert len(text) > 20


def test_greeting_addendum():
    text = build_proactive_system_addendum("greeting", "早上")
    assert "早上" in text
    assert "打个招呼" in text or "问候" in text


def test_memory_recall_addendum():
    text = build_proactive_system_addendum("memory_recall", "hobby: 弹吉他")
    assert "弹吉他" in text
    assert "记得" in text or "想起" in text


def test_unknown_kind_defaults_to_idle():
    text = build_proactive_system_addendum("some_future_kind")
    assert "安静" in text
