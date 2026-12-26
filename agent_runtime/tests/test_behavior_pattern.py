"""Tests for agent_runtime.memory.behavior_pattern."""
from datetime import datetime, timedelta
from unittest.mock import MagicMock

from agent_runtime.memory.behavior_pattern import BehaviorPatternExtractor


def _make_episode(started_at, turn_count=10, last_affect_tag="warm", last_interaction_at=None):
    ep = MagicMock()
    ep.started_at = started_at
    ep.last_interaction_at = last_interaction_at or started_at
    ep.turn_count = turn_count
    ep.last_affect_tag = last_affect_tag
    return ep


def test_extract_schedule_from_episodes():
    now = datetime.now()
    episodes = [
        _make_episode(now.replace(hour=22, minute=0) - timedelta(days=i))
        for i in range(5)
    ]
    episode_repo = MagicMock()
    episode_repo.get_recent_episodes.return_value = episodes
    visual_repo = MagicMock()
    visual_repo.get_app_usage_stats.return_value = []

    extractor = BehaviorPatternExtractor(episode_repo, visual_repo)
    patterns = extractor.extract_all("s1")

    schedule = next((p for p in patterns if p.pattern_type == "schedule"), None)
    assert schedule is not None
    assert 22 in schedule.metadata["peak_hours"]
    assert schedule.metadata["type"] == "夜猫子"


def test_extract_frequent_apps():
    episode_repo = MagicMock()
    episode_repo.get_recent_episodes.return_value = []
    visual_repo = MagicMock()
    visual_repo.get_app_usage_stats.return_value = [
        {"app": "VS Code", "count": 15, "last_seen": datetime.now()},
        {"app": "Chrome", "count": 8, "last_seen": datetime.now()},
    ]

    extractor = BehaviorPatternExtractor(episode_repo, visual_repo)
    patterns = extractor.extract_all("s1")

    apps = next((p for p in patterns if p.pattern_type == "frequent_apps"), None)
    assert apps is not None
    assert apps.metadata["top_apps"][0]["app"] == "VS Code"


def test_extract_engagement_trend():
    now = datetime.now()
    episodes = [
        _make_episode(now - timedelta(days=i), turn_count=30 if i < 3 else 10)
        for i in range(6)
    ]
    episode_repo = MagicMock()
    episode_repo.get_recent_episodes.return_value = episodes
    visual_repo = MagicMock()
    visual_repo.get_app_usage_stats.return_value = []

    extractor = BehaviorPatternExtractor(episode_repo, visual_repo)
    patterns = extractor.extract_all("s1")

    trend = next((p for p in patterns if p.pattern_type == "engagement_trend"), None)
    assert trend is not None
    assert trend.metadata["trend"] == "increasing"


def test_no_patterns_with_insufficient_data():
    episode_repo = MagicMock()
    episode_repo.get_recent_episodes.return_value = [_make_episode(datetime.now())]
    visual_repo = MagicMock()
    visual_repo.get_app_usage_stats.return_value = []

    extractor = BehaviorPatternExtractor(episode_repo, visual_repo)
    patterns = extractor.extract_all("s1")

    # Only 1 episode — not enough for schedule or engagement trend
    assert not any(p.pattern_type == "schedule" for p in patterns)
    assert not any(p.pattern_type == "engagement_trend" for p in patterns)


def test_mood_trend_detects_negative():
    now = datetime.now()
    episodes = [
        _make_episode(now - timedelta(days=i), last_affect_tag="apologetic" if i < 2 else "warm")
        for i in range(5)
    ]
    episode_repo = MagicMock()
    episode_repo.get_recent_episodes.return_value = episodes
    visual_repo = MagicMock()
    visual_repo.get_app_usage_stats.return_value = []

    extractor = BehaviorPatternExtractor(episode_repo, visual_repo)
    patterns = extractor.extract_all("s1")

    mood = next((p for p in patterns if p.pattern_type == "mood_trend"), None)
    assert mood is not None
    assert mood.metadata["has_negative_trend"] is True
