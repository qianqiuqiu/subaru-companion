import sqlite3

from agent_runtime.memory.migration import MigrationManager


def _create_legacy_schema(connection):
    connection.executescript(
        """
        CREATE TABLE turns (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          session_id TEXT NOT NULL,
          user_text TEXT NOT NULL,
          reply_text TEXT NOT NULL,
          affect_tag TEXT NOT NULL,
          created_at INTEGER NOT NULL
        );

        CREATE TABLE facts (
          session_id TEXT NOT NULL,
          fact_key TEXT NOT NULL,
          fact_value TEXT NOT NULL,
          updated_at INTEGER NOT NULL,
          PRIMARY KEY (session_id, fact_key)
        );

        CREATE TABLE summaries (
          session_id TEXT PRIMARY KEY,
          summary TEXT NOT NULL,
          updated_at INTEGER NOT NULL
        );

        INSERT INTO turns (session_id, user_text, reply_text, affect_tag, created_at)
        VALUES ('session_123', '你好', '你好呀', 'warm', 1000);

        INSERT INTO facts (session_id, fact_key, fact_value, updated_at)
        VALUES ('session_123', 'drink', '奶茶', 1000);

        INSERT INTO summaries (session_id, summary, updated_at)
        VALUES ('session_123', '旧摘要', 1000);
        """
    )


def test_migration_creates_episode_schema_and_migrates_turns(tmp_path):
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    _create_legacy_schema(connection)
    manager = MigrationManager(connection, str(tmp_path))

    manager.migrate_to_episode_layer()

    episode_count = connection.execute("SELECT COUNT(*) FROM episodes").fetchone()[0]
    turn_count = connection.execute("SELECT COUNT(*) FROM episode_turns").fetchone()[0]
    schema_version = connection.execute(
        "SELECT MAX(version) FROM schema_version"
    ).fetchone()[0]

    assert episode_count == 1
    assert turn_count == 1
    assert schema_version == 3


def test_migration_preserves_summary_and_fact_defaults(tmp_path):
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    _create_legacy_schema(connection)
    manager = MigrationManager(connection, str(tmp_path))

    manager.migrate_to_episode_layer()

    episode = connection.execute("SELECT summary FROM episodes").fetchone()
    fact = connection.execute(
        """
        SELECT confidence, mentioned_count, first_seen_at, last_mentioned_at, is_active
        FROM facts
        """
    ).fetchone()

    assert episode["summary"] == "旧摘要"
    assert fact["confidence"] == 1.0
    assert fact["mentioned_count"] == 1
    assert fact["first_seen_at"] == 1000
    assert fact["last_mentioned_at"] == 1000
    assert fact["is_active"] == 1
