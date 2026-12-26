"""Repository for persistent visual observation records."""
from __future__ import annotations

import json
from datetime import datetime
from sqlite3 import Connection

from agent_runtime.memory.models import VisualObservation


def _ms(value: datetime | None) -> int | None:
    if value is None:
        return None
    return int(value.timestamp() * 1000)


def _dt(value: int | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromtimestamp(value / 1000)


class VisualObservationRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def save(self, obs: VisualObservation) -> VisualObservation:
        """Insert a visual observation and return it with an assigned id."""
        cursor = self.connection.execute(
            """
            INSERT INTO visual_observations
                (session_id, episode_id, turn_id, observed_at,
                 screen_type, active_app, window_title,
                 detected_focus, likely_user_goal, important_texts, summary_text)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                obs.session_id,
                obs.episode_id,
                obs.turn_id,
                _ms(obs.observed_at),
                obs.screen_type,
                obs.active_app,
                obs.window_title,
                obs.detected_focus,
                obs.likely_user_goal,
                json.dumps(obs.important_texts, ensure_ascii=False),
                obs.summary_text,
            ),
        )
        self.connection.commit()
        obs.id = cursor.lastrowid
        return obs

    def get_recent(self, session_id: str, limit: int = 20) -> list[VisualObservation]:
        rows = self.connection.execute(
            """
            SELECT * FROM visual_observations
            WHERE session_id = ?
            ORDER BY observed_at DESC
            LIMIT ?
            """,
            (session_id, limit),
        ).fetchall()
        return [self._row_to_obs(row) for row in rows]

    def get_by_app(self, session_id: str, app_name: str, limit: int = 10) -> list[VisualObservation]:
        rows = self.connection.execute(
            """
            SELECT * FROM visual_observations
            WHERE session_id = ? AND active_app = ?
            ORDER BY observed_at DESC
            LIMIT ?
            """,
            (session_id, app_name, limit),
        ).fetchall()
        return [self._row_to_obs(row) for row in rows]

    def get_app_usage_stats(self, session_id: str, days: int = 7) -> list[dict]:
        """Return app usage counts for the past N days."""
        cutoff_ms = _ms(datetime.now()) - days * 86_400_000
        rows = self.connection.execute(
            """
            SELECT active_app, COUNT(*) as count, MAX(observed_at) as last_seen
            FROM visual_observations
            WHERE session_id = ? AND observed_at > ? AND active_app != ''
            GROUP BY active_app
            ORDER BY count DESC
            """,
            (session_id, cutoff_ms),
        ).fetchall()
        return [
            {"app": row["active_app"], "count": row["count"], "last_seen": _dt(row["last_seen"])}
            for row in rows
        ]

    def search_by_text(self, session_id: str, query: str, limit: int = 5) -> list[VisualObservation]:
        """Simple text search across summary_text and detected_focus."""
        rows = self.connection.execute(
            """
            SELECT * FROM visual_observations
            WHERE session_id = ?
              AND (summary_text LIKE ? OR detected_focus LIKE ? OR likely_user_goal LIKE ?)
            ORDER BY observed_at DESC
            LIMIT ?
            """,
            (session_id, f"%{query}%", f"%{query}%", f"%{query}%", limit),
        ).fetchall()
        return [self._row_to_obs(row) for row in rows]

    def _row_to_obs(self, row) -> VisualObservation:
        texts_raw = row["important_texts"]
        try:
            important_texts = json.loads(texts_raw) if texts_raw else []
        except (json.JSONDecodeError, TypeError):
            important_texts = []

        return VisualObservation(
            id=row["id"],
            session_id=row["session_id"],
            episode_id=row["episode_id"],
            turn_id=row["turn_id"],
            observed_at=_dt(row["observed_at"]),
            screen_type=row["screen_type"] or "",
            active_app=row["active_app"] or "",
            window_title=row["window_title"] or "",
            detected_focus=row["detected_focus"] or "",
            likely_user_goal=row["likely_user_goal"] or "",
            important_texts=important_texts,
            summary_text=row["summary_text"] or "",
        )
