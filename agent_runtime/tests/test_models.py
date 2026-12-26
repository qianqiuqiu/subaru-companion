import pytest
from datetime import datetime
from agent_runtime.memory.models import Episode, Fact, MemoryContext

def test_episode_creation():
    episode = Episode(
        id="episode_test_1234567890_abc123",
        session_id="test_session",
        started_at=datetime.now(),
        summary="测试时段",
        is_active=True,
        turn_count=0,
        last_interaction_at=datetime.now(),
        last_affect_tag="calm"
    )
    assert episode.id == "episode_test_1234567890_abc123"
    assert episode.is_active is True

def test_fact_creation():
    fact = Fact(
        id=1,
        session_id="test_session",
        fact_key="drink",
        fact_value="奶茶",
        confidence=0.8,
        source_episode_id="episode_test_123",
        mentioned_count=2,
        first_seen_at=datetime.now(),
        updated_at=datetime.now(),
        last_mentioned_at=datetime.now(),
        is_active=True
    )
    assert fact.confidence == 0.8
    assert fact.is_active is True
