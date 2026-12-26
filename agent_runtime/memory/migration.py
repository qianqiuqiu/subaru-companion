from __future__ import annotations

import logging
import uuid
from sqlite3 import Connection

logger = logging.getLogger(__name__)


class MigrationManager:
    def __init__(self, connection: Connection, data_directory: str) -> None:
        self.connection = connection
        self.data_directory = data_directory

    def migrate_to_episode_layer(self) -> None:
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_version (
              version INTEGER PRIMARY KEY,
              applied_at INTEGER NOT NULL,
              description TEXT
            )
            """
        )
        current_version = self.connection.execute(
            "SELECT MAX(version) FROM schema_version"
        ).fetchone()[0]
        if current_version and current_version >= 2:
            self._ensure_episode_columns()
            self._ensure_runtime_indexes()
            self._ensure_visual_observations_table()
            self.connection.commit()
            return

        self._create_episode_tables()
        self._ensure_episode_columns()
        self._migrate_facts_table()
        self._ensure_fact_indexes()
        self._migrate_turns_to_episodes()
        self._ensure_visual_observations_table()
        self._record_version()
        self.connection.commit()

    def _create_episode_tables(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS episodes (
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

            CREATE TABLE IF NOT EXISTS episode_turns (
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

            CREATE TABLE IF NOT EXISTS fact_mentions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fact_id INTEGER NOT NULL,
                episode_id TEXT NOT NULL,
                mentioned_at INTEGER NOT NULL,
                context_text TEXT,
                FOREIGN KEY (fact_id) REFERENCES facts(id) ON DELETE CASCADE,
                FOREIGN KEY (episode_id) REFERENCES episodes(id),
                UNIQUE(fact_id, episode_id)
            );
            """
        )
        self._ensure_runtime_indexes()

    def _ensure_episode_columns(self) -> None:
        for statement in (
            "ALTER TABLE episodes ADD COLUMN last_affect_tag TEXT",
            "ALTER TABLE episodes ADD COLUMN closure_hint TEXT",
        ):
            try:
                self.connection.execute(statement)
            except Exception:
                logger.debug("Column already exists or ALTER failed: %s", statement)

    def _ensure_runtime_indexes(self) -> None:
        self.connection.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_episodes_session_active ON episodes(session_id, is_active);
            CREATE INDEX IF NOT EXISTS idx_episodes_time ON episodes(session_id, started_at DESC);
            CREATE INDEX IF NOT EXISTS idx_turns_episode ON episode_turns(episode_id, turn_idx DESC);
            CREATE INDEX IF NOT EXISTS idx_fact_mentions_fact ON fact_mentions(fact_id);
            CREATE INDEX IF NOT EXISTS idx_fact_mentions_episode ON fact_mentions(episode_id, mentioned_at);
            """
        )

    def _ensure_fact_indexes(self) -> None:
        self.connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_facts_session ON facts(session_id, is_active, confidence DESC)"
        )

    def _migrate_facts_table(self) -> None:
        columns = [row[1] for row in self.connection.execute("PRAGMA table_info(facts)").fetchall()]
        if "id" in columns:
            for statement in (
                "ALTER TABLE facts ADD COLUMN confidence REAL DEFAULT 1.0",
                "ALTER TABLE facts ADD COLUMN source_episode_id TEXT",
                "ALTER TABLE facts ADD COLUMN mentioned_count INTEGER DEFAULT 1",
                "ALTER TABLE facts ADD COLUMN first_seen_at INTEGER",
                "ALTER TABLE facts ADD COLUMN last_mentioned_at INTEGER",
                "ALTER TABLE facts ADD COLUMN is_active BOOLEAN DEFAULT 1",
            ):
                try:
                    self.connection.execute(statement)
                except Exception:
                    logger.debug("Column already exists or ALTER failed: %s", statement)
            self.connection.execute(
                """
                UPDATE facts
                SET first_seen_at = COALESCE(first_seen_at, updated_at),
                    last_mentioned_at = COALESCE(last_mentioned_at, updated_at),
                    confidence = COALESCE(confidence, 1.0),
                    mentioned_count = COALESCE(mentioned_count, 1),
                    is_active = COALESCE(is_active, 1)
                """
            )
            return

        self.connection.execute("ALTER TABLE facts RENAME TO facts_legacy")
        self.connection.execute(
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
            )
            """
        )
        self.connection.execute(
            """
            INSERT INTO facts
            (session_id, fact_key, fact_value, confidence, source_episode_id,
             mentioned_count, first_seen_at, updated_at, last_mentioned_at, is_active)
            SELECT
              session_id,
              fact_key,
              fact_value,
              1.0,
              NULL,
              1,
              updated_at,
              updated_at,
              updated_at,
              1
            FROM facts_legacy
            """
        )

    def _migrate_turns_to_episodes(self) -> None:
        sessions = self.connection.execute("SELECT DISTINCT session_id FROM turns").fetchall()
        summary_rows = {
            row["session_id"]: row["summary"]
            for row in self.connection.execute("SELECT session_id, summary FROM summaries").fetchall()
        }

        for row in sessions:
            session_id = row["session_id"] if hasattr(row, "keys") else row[0]
            existing = self.connection.execute(
                "SELECT 1 FROM episodes WHERE session_id = ? LIMIT 1",
                (session_id,),
            ).fetchone()
            if existing:
                continue
            turns = self.connection.execute(
                """
                SELECT * FROM turns
                WHERE session_id = ?
                ORDER BY created_at ASC, id ASC
                """,
                (session_id,),
            ).fetchall()
            if not turns:
                continue

            first_turn = turns[0]
            last_turn = turns[-1]
            episode_id = f"episode_{session_id}_{first_turn['created_at']}_{uuid.uuid4().hex[:8]}"
            summary = summary_rows.get(session_id) or self._generate_summary(turns)
            self.connection.execute(
                """
                INSERT INTO episodes
                (id, session_id, started_at, ended_at, summary, is_active, turn_count, last_interaction_at, last_affect_tag, closure_hint, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    episode_id,
                    session_id,
                    first_turn["created_at"],
                    last_turn["created_at"],
                    summary,
                    0,
                    len(turns),
                    last_turn["created_at"],
                    last_turn["affect_tag"],
                    None,
                    first_turn["created_at"],
                ),
            )
            for index, turn in enumerate(turns):
                self.connection.execute(
                    """
                    INSERT INTO episode_turns
                    (episode_id, turn_id, turn_idx, user_text, reply_text, affect_tag, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        episode_id,
                        None,
                        index,
                        turn["user_text"],
                        turn["reply_text"],
                        turn["affect_tag"],
                        turn["created_at"],
                    ),
                )
            self.connection.execute(
                "UPDATE facts SET source_episode_id = ? WHERE session_id = ?",
                (episode_id, session_id),
            )
            fact_rows = self.connection.execute(
                "SELECT id FROM facts WHERE session_id = ?",
                (session_id,),
            ).fetchall()
            for fact_row in fact_rows:
                self.connection.execute(
                    """
                    INSERT OR IGNORE INTO fact_mentions (fact_id, episode_id, mentioned_at, context_text)
                    VALUES (?, ?, ?, ?)
                    """,
                    (fact_row["id"], episode_id, last_turn["created_at"], None),
                )

    def _generate_summary(self, turns) -> str:
        highlights = "；".join(
            f"{turn['user_text']} -> {turn['reply_text']}" for turn in turns[-3:]
        )
        return highlights[:280]

    def _record_version(self) -> None:
        self.connection.execute(
            """
            INSERT OR REPLACE INTO schema_version (version, applied_at, description)
            VALUES (3, CAST(strftime('%s', 'now') AS INTEGER) * 1000, ?)
            """,
            ("Add episode layer, fact enhancements, and visual observations",),
        )

    def _ensure_visual_observations_table(self) -> None:
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS visual_observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                episode_id TEXT NOT NULL,
                turn_id TEXT,
                observed_at INTEGER,
                screen_type TEXT,
                active_app TEXT,
                window_title TEXT,
                detected_focus TEXT,
                likely_user_goal TEXT,
                important_texts TEXT,
                summary_text TEXT,
                FOREIGN KEY (episode_id) REFERENCES episodes(id)
            )
            """
        )
        self.connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_visual_obs_session ON visual_observations(session_id, observed_at DESC)"
        )
        # Record version 3 if upgrading from version 2
        current_version = self.connection.execute(
            "SELECT MAX(version) FROM schema_version"
        ).fetchone()[0]
        if current_version and current_version < 3:
            self.connection.execute(
                """
                INSERT OR REPLACE INTO schema_version (version, applied_at, description)
                VALUES (3, CAST(strftime('%s', 'now') AS INTEGER) * 1000, ?)
                """,
                ("Add visual observations table",),
            )
