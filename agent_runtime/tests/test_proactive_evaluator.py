"""Tests for agent_runtime.proactive.evaluator."""
from agent_runtime.proactive.evaluator import (
    ProactiveDecision,
    evaluate_proactive_trigger,
)


def _make_emotion(closeness: float = 0.6) -> dict:
    return {"closeness": closeness, "energy": 0.5, "mood_tag": "warm"}


def test_suppress_when_idle_too_short():
    decision = evaluate_proactive_trigger(
        trigger_kind="idle_companionship",
        context={"idleDurationMs": 60_000, "currentHour": 14},  # 1 min
        memory_snapshot={},
        facts=[],
        emotion_state=_make_emotion(),
    )
    assert not decision.should_speak
    assert decision.reason == "user_recently_active"


def test_suppress_during_quiet_hours():
    decision = evaluate_proactive_trigger(
        trigger_kind="idle_companionship",
        context={"idleDurationMs": 600_000, "currentHour": 3},  # 3 AM
        memory_snapshot={},
        facts=[],
        emotion_state=_make_emotion(),
    )
    assert not decision.should_speak
    assert decision.reason == "quiet_hours"


def test_suppress_low_closeness():
    decision = evaluate_proactive_trigger(
        trigger_kind="idle_companionship",
        context={"idleDurationMs": 600_000, "currentHour": 14},
        memory_snapshot={},
        facts=[],
        emotion_state=_make_emotion(closeness=0.3),
    )
    assert not decision.should_speak
    assert decision.reason == "closeness_too_low"


def test_allow_idle_companionship():
    decision = evaluate_proactive_trigger(
        trigger_kind="idle_companionship",
        context={"idleDurationMs": 600_000, "currentHour": 14},
        memory_snapshot={},
        facts=[],
        emotion_state=_make_emotion(closeness=0.7),
    )
    assert decision.should_speak
    assert decision.trigger_kind == "idle_companionship"


def test_allow_greeting():
    decision = evaluate_proactive_trigger(
        trigger_kind="greeting",
        context={"idleDurationMs": 600_000, "currentHour": 8},
        memory_snapshot={},
        facts=[],
        emotion_state=_make_emotion(closeness=0.3),  # low closeness still allows greeting
    )
    assert decision.should_speak
    assert decision.trigger_kind == "greeting"
    assert "早上" in decision.topic_hint
