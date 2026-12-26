from __future__ import annotations

import time
import uuid
from datetime import datetime
from sqlite3 import Connection, Row

from agent_runtime.memory.models import Episode


def _from_ms(value: int | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromtimestamp(value / 1000)


class EpisodeRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def get_or_create_active(self, session_id: str) -> Episode:
        row = self.connection.execute(
            """
            SELECT * FROM episodes
            WHERE session_id = ? AND is_active = 1
            ORDER BY started_at DESC
            LIMIT 1
            """,
            (session_id,),
        ).fetchone()
        if row:
            return self._row_to_episode(row)
        return self._create_new_episode(session_id)

    def _create_new_episode(self, session_id: str) -> Episode:
        now = datetime.now()
        now_ms = int(now.timestamp() * 1000)
        episode = Episode(
            id=f"episode_{session_id}_{now_ms}_{uuid.uuid4().hex[:8]}",
            session_id=session_id,
            started_at=now,
            last_interaction_at=now,
            last_affect_tag="calm",
        )
        self.connection.execute(
            """
            INSERT INTO episodes
            (id, session_id, started_at, ended_at, summary, is_active, turn_count, last_interaction_at, last_affect_tag, closure_hint, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                episode.id,
                episode.session_id,
                now_ms,
                None,
                episode.summary,
                1,
                episode.turn_count,
                now_ms,
                episode.last_affect_tag,
                episode.closure_hint,
                now_ms,
            ),
        )
        self.connection.commit()
        return episode

    def get_by_id(self, episode_id: str) -> Episode | None:
        row = self.connection.execute(
            "SELECT * FROM episodes WHERE id = ?",
            (episode_id,),
        ).fetchone()
        return self._row_to_episode(row) if row else None

    def close_episode(self, episode_id: str) -> None:
        now_ms = int(time.time() * 1000)
        self.connection.execute(
            """
            UPDATE episodes
            SET is_active = 0, ended_at = ?
            WHERE id = ?
            """,
            (now_ms, episode_id),
        )
        self.connection.commit()

    def update_interaction(self, episode_id: str, affect_tag: str) -> None:
        now_ms = int(time.time() * 1000)
        self.connection.execute(
            """
            UPDATE episodes
            SET last_interaction_at = ?, last_affect_tag = ?, turn_count = turn_count + 1, closure_hint = NULL
            WHERE id = ?
            """,
            (now_ms, affect_tag, episode_id),
        )
        self.connection.commit()

    def set_closure_hint(self, episode_id: str, closure_hint: str | None) -> None:
        self.connection.execute(
            "UPDATE episodes SET closure_hint = ? WHERE id = ?",
            (closure_hint, episode_id),
        )
        self.connection.commit()

    def find_by_time_range(self, session_id: str, start: datetime, end: datetime) -> list[Episode]:
        rows = self.connection.execute(
            """
            SELECT * FROM episodes
            WHERE session_id = ? AND started_at >= ? AND started_at <= ?
            ORDER BY started_at DESC
            """,
            (
                session_id,
                int(start.timestamp() * 1000),
                int(end.timestamp() * 1000),
            ),
        ).fetchall()
        return [self._row_to_episode(row) for row in rows]

    def get_recent_episodes(self, session_id: str, limit: int = 10) -> list[Episode]:
        rows = self.connection.execute(
            """
            SELECT * FROM episodes
            WHERE session_id = ?
            ORDER BY started_at DESC
            LIMIT ?
            """,
            (session_id, limit),
        ).fetchall()
        return [self._row_to_episode(row) for row in rows]

    def update_summary(self, episode_id: str, summary: str) -> None:
        self.connection.execute(
            "UPDATE episodes SET summary = ? WHERE id = ?",
            (summary, episode_id),
        )
        self.connection.commit()

    def _row_to_episode(self, row: Row) -> Episode:
        return Episode(
            id=row["id"],
            session_id=row["session_id"],
            started_at=_from_ms(row["started_at"]) or datetime.now(),
            summary=row["summary"] or "",
            is_active=bool(row["is_active"]),
            turn_count=row["turn_count"] or 0,
            last_interaction_at=_from_ms(row["last_interaction_at"]),
            last_affect_tag=row["last_affect_tag"] or "calm",
            closure_hint=row["closure_hint"] if "closure_hint" in row.keys() else None,
            ended_at=_from_ms(row["ended_at"]),
        )
