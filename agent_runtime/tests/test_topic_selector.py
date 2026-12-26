"""Tests for agent_runtime.proactive.topic_selector."""
from datetime import datetime, timedelta
from unittest.mock import MagicMock

from agent_runtime.proactive.topic_selector import TopicSelector, record_proactive_topic, _recent_topics


def _make_fact(key, value, confidence=0.7, mentioned_count=2, days_since_mention=5):
    f = MagicMock()
    f.fact_key = key
    f.fact_value = value
    f.confidence = confidence
    f.mentioned_count = mentioned_count
    f.last_mentioned_at = datetime.now() - timedelta(days=days_since_mention)
    return f


def _make_visual_obs(app, screen_type="code_editor"):
    obs = MagicMock()
    obs.active_app = app
    obs.screen_type = screen_type
    obs.observed_at = datetime.now()
    return obs


def _make_pattern(pattern_type, metadata):
    p = MagicMock()
    p.pattern_type = pattern_type
    p.metadata = metadata
    return p


def setup_function():
    _recent_topics.clear()


def test_fact_followup_scored_by_recency():
    selector = TopicSelector()
    old_fact = _make_fact("hobby", "弹吉他", days_since_mention=10)
    recent_fact = _make_fact("drink", "拿铁", days_since_mention=3)

    result = selector.select(
        facts=[old_fact, recent_fact],
        patterns=[], visual_obs=[],
        emotion_state={"energy": 0.6},
        current_hour=14, session_id="test",
    )
    assert result is not None
    assert result.category == "fact_followup"
    # Older fact should score higher (more days since mention = more value)
    assert "弹吉他" in result.content_hint


def test_time_sensitive_fact_gets_bonus():
    selector = TopicSelector()
    normal = _make_fact("hobby", "弹吉他", days_since_mention=5)
    urgent = _make_fact("schedule", "明天有考试", days_since_mention=5)

    result = selector.select(
        facts=[normal, urgent],
        patterns=[], visual_obs=[],
        emotion_state={"energy": 0.6},
        current_hour=14, session_id="test",
    )
    assert result is not None
    assert "考试" in result.content_hint


def test_routine_care_triggered_at_night():
    selector = TopicSelector()
    pattern = _make_pattern("schedule", {"peak_hours": [22, 23], "type": "夜猫子"})

    result = selector.select(
        facts=[], patterns=[pattern], visual_obs=[],
        emotion_state={"energy": 0.6},
        current_hour=23, session_id="test",
    )
    assert result is not None
    assert result.category == "routine_care"


def test_activity_comment_from_visual_obs():
    selector = TopicSelector()
    obs_list = [_make_visual_obs("VS Code")] * 4  # Same app 4 times

    result = selector.select(
        facts=[], patterns=[], visual_obs=obs_list,
        emotion_state={"energy": 0.6},
        current_hour=14, session_id="test",
    )
    assert result is not None
    assert result.category == "activity_comment"
    assert "VS Code" in result.content_hint


def test_diversity_penalty_same_category():
    selector = TopicSelector()
    record_proactive_topic("test", "fact_followup", "hobby")
    fact = _make_fact("drink", "咖啡", days_since_mention=7)

    result = selector.select(
        facts=[fact], patterns=[], visual_obs=[],
        emotion_state={"energy": 0.6},
        current_hour=14, session_id="test",
    )
    # Should still return something but with penalized score
    if result and result.category == "fact_followup":
        assert result.score < 0.5  # Penalized


def test_returns_none_when_all_filtered():
    selector = TopicSelector()
    # Only facts with recent mentions (< 2 days) — all filtered
    recent_fact = _make_fact("hobby", "跑步", days_since_mention=0.5)

    result = selector.select(
        facts=[recent_fact], patterns=[], visual_obs=[],
        emotion_state={"energy": 0.6},
        current_hour=14, session_id="test",
    )
    assert result is None


def test_mood_care_on_low_energy():
    selector = TopicSelector()

    result = selector.select(
        facts=[], patterns=[], visual_obs=[],
        emotion_state={"energy": 0.3},
        current_hour=14, session_id="test",
    )
    assert result is not None
    assert result.category == "mood_care"
