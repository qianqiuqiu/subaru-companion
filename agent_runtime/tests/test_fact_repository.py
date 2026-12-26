import sqlite3
from datetime import datetime, timedelta

import pytest

from agent_runtime.memory.fact_repository import FactRepository
from agent_runtime.memory.models import Fact


@pytest.fixture
def db_connection():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE facts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            fact_key TEXT NOT NULL,
            fact_value TEXT NOT NULL,
            confidence REAL DEFAULT 1.0,
            source_episode_id TEXT,
            mentioned_count INTEGER DEFAULT 1,
            first_seen_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL,
            last_mentioned_at INTEGER,
            is_active BOOLEAN DEFAULT 1,
            UNIQUE(session_id, fact_key)
        );
        CREATE TABLE fact_mentions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fact_id INTEGER NOT NULL,
            episode_id TEXT NOT NULL,
            mentioned_at INTEGER NOT NULL,
            context_text TEXT,
            UNIQUE(fact_id, episode_id)
        );
        """
    )
    yield conn
    conn.close()


def test_create_and_get_fact(db_connection):
    repo = FactRepository(db_connection)

    fact = repo.create(
        session_id="session_123",
        fact_key="drink",
        fact_value="奶茶",
        source_episode_id="episode_123",
    )

    assert fact.fact_key == "drink"
    assert fact.confidence == 0.6

    retrieved = repo.get("session_123", "drink")
    assert retrieved is not None
    assert retrieved.fact_value == "奶茶"


def test_update_or_create_boosts_existing_fact(db_connection):
    repo = FactRepository(db_connection)
    repo.create(
        session_id="session_123",
        fact_key="drink",
        fact_value="奶茶",
        source_episode_id="episode_123",
    )

    updated = repo.update_or_create(
        session_id="session_123",
        fact_key="drink",
        fact_value="乌龙茶",
        episode_id="episode_456",
    )

    assert updated.fact_value == "乌龙茶"
    assert updated.mentioned_count == 2
    assert updated.confidence > 0.6
    assert repo.get_mention_episodes("session_123", "drink") == ["episode_123", "episode_456"]


def test_fact_confidence_decay_deactivates_stale_entries(db_connection):
    repo = FactRepository(db_connection)
    old_time = datetime.now() - timedelta(days=40)
    fact = Fact(
        session_id="session_123",
        fact_key="old_fact",
        fact_value="old_value",
        confidence=0.5,
        source_episode_id="episode_old",
        mentioned_count=1,
        first_seen_at=old_time,
        updated_at=old_time,
        last_mentioned_at=old_time,
        is_active=True,
    )
    repo.save(fact)

    repo.apply_confidence_decay("session_123", datetime.now())

    updated = repo.get("session_123", "old_fact")
    assert updated is not None
    assert updated.confidence < 0.3
    assert updated.is_active is False
