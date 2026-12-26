from datetime import datetime

from agent_runtime.memory.models import Episode, Fact, LongTermProfile, MemoryContext


def test_episode_creation():
    now = datetime.now()
    episode = Episode(
        id="episode_test_1234567890_abc123",
        session_id="test_session",
        started_at=now,
        summary="测试时段",
        is_active=True,
        turn_count=0,
        last_interaction_at=now,
        last_affect_tag="calm",
    )

    assert episode.id == "episode_test_1234567890_abc123"
    assert episode.is_active is True


def test_fact_creation():
    now = datetime.now()
    fact = Fact(
        id=1,
        session_id="test_session",
        fact_key="drink",
        fact_value="奶茶",
        confidence=0.8,
        source_episode_id="episode_test_123",
        mentioned_count=2,
        first_seen_at=now,
        updated_at=now,
        last_mentioned_at=now,
        is_active=True,
    )

    assert fact.confidence == 0.8
    assert fact.is_active is True


def test_memory_context_defaults_to_empty_collections():
    context = MemoryContext()

    assert context.persona_traits == {}
    assert context.current_episode == []
    assert context.relevant_facts == []
    assert context.referenced_past is None


def test_long_term_profile_defaults_are_mutable_safe():
    first = LongTermProfile()
    second = LongTermProfile()

    first.user_traits["preferences"] = {"drink": "奶茶"}

    assert second.user_traits == {}
