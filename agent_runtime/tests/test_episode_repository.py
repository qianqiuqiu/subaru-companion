import sqlite3

import pytest

from agent_runtime.memory.episode_repository import EpisodeRepository


@pytest.fixture
def db_connection():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE episodes (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            started_at INTEGER NOT NULL,
            ended_at INTEGER,
            summary TEXT,
            is_active BOOLEAN DEFAULT 1,
            turn_count INTEGER DEFAULT 0,
            last_interaction_at INTEGER,
            last_affect_tag TEXT,
            closure_hint TEXT,
            created_at INTEGER NOT NULL
        );
        CREATE TABLE episode_turns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            episode_id TEXT NOT NULL,
            turn_id TEXT,
            turn_idx INTEGER NOT NULL,
            user_text TEXT NOT NULL,
            reply_text TEXT NOT NULL,
            affect_tag TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            FOREIGN KEY (episode_id) REFERENCES episodes(id),
            UNIQUE(episode_id, turn_idx)
        );
        """
    )
    yield conn
    conn.close()


def test_get_or_create_active_creates_new_episode(db_connection):
    repo = EpisodeRepository(db_connection)

    episode = repo.get_or_create_active("session_123")

    assert episode.session_id == "session_123"
    assert episode.is_active is True
    assert episode.turn_count == 0
    assert episode.id.startswith("episode_session_123_")


def test_close_episode_marks_episode_inactive(db_connection):
    repo = EpisodeRepository(db_connection)
    episode = repo.get_or_create_active("session_123")

    repo.close_episode(episode.id)

    closed = repo.get_by_id(episode.id)
    assert closed is not None
    assert closed.is_active is False
    assert closed.ended_at is not None


def test_update_interaction_increments_turn_count(db_connection):
    repo = EpisodeRepository(db_connection)
    episode = repo.get_or_create_active("session_123")

    repo.update_interaction(episode.id, "warm")

    updated = repo.get_by_id(episode.id)
    assert updated is not None
    assert updated.turn_count == 1
    assert updated.last_affect_tag == "warm"
