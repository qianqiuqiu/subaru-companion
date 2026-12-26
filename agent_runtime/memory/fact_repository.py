from __future__ import annotations

from datetime import datetime
from sqlite3 import Connection, Row

from agent_runtime.memory.models import Fact


def _ms(value: datetime | None) -> int | None:
    if value is None:
        return None
    return int(value.timestamp() * 1000)


def _dt(value: int | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromtimestamp(value / 1000)


def _extract_keywords(query: str) -> set[str]:
    """Build a keyword set that works for both Chinese and English text."""
    query_lower = query.lower()
    keywords: set[str] = set()
    # Whitespace-separated tokens (English / mixed content)
    for part in query_lower.split():
        part = part.strip()
        if part:
            keywords.add(part)
    # CJK character bigrams
    cjk = [c for c in query_lower if "\u4e00" <= c <= "\u9fff"]
    for i in range(len(cjk) - 1):
        keywords.add(cjk[i] + cjk[i + 1])
    return keywords


class FactRepository:
    DECAY_THRESHOLD_DAYS = 30
    DECAY_RATE_PER_DAY = 0.1
    MIN_CONFIDENCE = 0.3
    RECENCY_HALF_LIFE_DAYS = 7
    RETRIEVAL_SCORE_THRESHOLD = 0.3

    INITIAL_CONFIDENCE = 0.6
    CONFIDENCE_INCREMENT = 0.1
    MENTION_BONUS_CAP = 0.2
    MENTION_BONUS_PER_COUNT = 0.05
    KEYWORD_MATCH_BONUS_CAP = 0.3
    KEYWORD_MATCH_BONUS_PER_HIT = 0.1

    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def get(self, session_id: str, fact_key: str) -> Fact | None:
        row = self.connection.execute(
            "SELECT * FROM facts WHERE session_id = ? AND fact_key = ?",
            (session_id, fact_key),
        ).fetchone()
        return self._row_to_fact(row) if row else None

    def create(
        self,
        session_id: str,
        fact_key: str,
        fact_value: str,
        source_episode_id: str | None = None,
    ) -> Fact:
        now = datetime.now()
        self.connection.execute(
            """
            INSERT INTO facts
            (session_id, fact_key, fact_value, confidence, source_episode_id,
             mentioned_count, first_seen_at, updated_at, last_mentioned_at, is_active)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                fact_key,
                fact_value,
                self.INITIAL_CONFIDENCE,
                source_episode_id,
                1,
                _ms(now),
                _ms(now),
                _ms(now),
                1,
            ),
        )
        fact_id = self.connection.execute("SELECT last_insert_rowid()").fetchone()[0]
        self._record_mention(fact_id, source_episode_id, now)
        self.connection.commit()
        return self.get(session_id, fact_key) or Fact(id=fact_id, session_id=session_id, fact_key=fact_key, fact_value=fact_value)

    def save(self, fact: Fact) -> Fact:
        self.connection.execute(
            """
            INSERT INTO facts
            (session_id, fact_key, fact_value, confidence, source_episode_id,
             mentioned_count, first_seen_at, updated_at, last_mentioned_at, is_active)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(session_id, fact_key) DO UPDATE SET
              fact_value = excluded.fact_value,
              confidence = excluded.confidence,
              source_episode_id = excluded.source_episode_id,
              mentioned_count = excluded.mentioned_count,
              first_seen_at = excluded.first_seen_at,
              updated_at = excluded.updated_at,
              last_mentioned_at = excluded.last_mentioned_at,
              is_active = excluded.is_active
            """,
            (
                fact.session_id,
                fact.fact_key,
                fact.fact_value,
                fact.confidence,
                fact.source_episode_id,
                fact.mentioned_count,
                _ms(fact.first_seen_at),
                _ms(fact.updated_at),
                _ms(fact.last_mentioned_at),
                1 if fact.is_active else 0,
            ),
        )
        persisted = self.get(fact.session_id, fact.fact_key)
        if persisted is None:
            raise RuntimeError("failed to persist fact")
        fact.id = persisted.id
        self.connection.commit()
        return persisted

    def update_or_create(self, *, session_id: str, fact_key: str, fact_value: str, episode_id: str | None) -> Fact:
        existing = self.get(session_id, fact_key)
        if existing is None:
            return self.create(session_id, fact_key, fact_value, source_episode_id=episode_id)

        now = datetime.now()
        existing.fact_value = fact_value
        existing.confidence = min(1.0, existing.confidence + self.CONFIDENCE_INCREMENT)
        existing.mentioned_count += 1
        existing.updated_at = now
        existing.last_mentioned_at = now
        existing.is_active = True
        persisted = self.save(existing)
        self._record_mention(persisted.id, episode_id, now)
        self.connection.commit()
        return self.get(session_id, fact_key) or persisted

    def get_active_facts(self, session_id: str) -> list[Fact]:
        rows = self.connection.execute(
            """
            SELECT * FROM facts
            WHERE session_id = ? AND is_active = 1
            ORDER BY confidence DESC, updated_at DESC
            """,
            (session_id,),
        ).fetchall()
        return [self._row_to_fact(row) for row in rows]

    def select_relevant(self, session_id: str, query: str, now: datetime, top_k: int = 5) -> list[Fact]:
        keywords = _extract_keywords(query)
        scored: list[tuple[float, Fact]] = []
        for fact in self.get_active_facts(session_id):
            score = fact.confidence
            score += min(self.MENTION_BONUS_CAP, max(0, fact.mentioned_count - 1) * self.MENTION_BONUS_PER_COUNT)
            if fact.last_mentioned_at:
                days_since = (now - fact.last_mentioned_at).days
                score *= 0.5 ** (days_since / self.RECENCY_HALF_LIFE_DAYS)
            if keywords:
                fact_text = (fact.fact_key + fact.fact_value).lower()
                matching = sum(1 for kw in keywords if kw in fact_text)
                if matching > 0:
                    score += min(self.KEYWORD_MATCH_BONUS_CAP, matching * self.KEYWORD_MATCH_BONUS_PER_HIT)
            if score >= self.RETRIEVAL_SCORE_THRESHOLD:
                scored.append((score, fact))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [fact for _, fact in scored[:top_k]]

    def apply_confidence_decay(self, session_id: str, now: datetime) -> None:
        for fact in self.get_active_facts(session_id):
            if not fact.last_mentioned_at:
                continue
            idle_days = (now - fact.last_mentioned_at).days
            if idle_days < self.DECAY_THRESHOLD_DAYS:
                continue
            days_over = idle_days - self.DECAY_THRESHOLD_DAYS + 1
            fact.confidence = max(0.0, fact.confidence - (days_over * self.DECAY_RATE_PER_DAY))
            fact.updated_at = now
            if fact.confidence < self.MIN_CONFIDENCE:
                fact.is_active = False
            self.save(fact)
        self.connection.commit()

    def get_mention_episodes(self, session_id: str, fact_key: str) -> list[str]:
        fact = self.get(session_id, fact_key)
        if fact is None or fact.id is None:
            return []
        rows = self.connection.execute(
            """
            SELECT episode_id
            FROM fact_mentions
            WHERE fact_id = ?
            ORDER BY mentioned_at ASC
            """,
            (fact.id,),
        ).fetchall()
        return [row["episode_id"] for row in rows]

    def _record_mention(self, fact_id: int | None, episode_id: str | None, mentioned_at: datetime) -> None:
        if fact_id is None or not episode_id:
            return
        self.connection.execute(
            """
            INSERT INTO fact_mentions (fact_id, episode_id, mentioned_at, context_text)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(fact_id, episode_id) DO UPDATE SET
              mentioned_at = excluded.mentioned_at
            """,
            (fact_id, episode_id, _ms(mentioned_at), None),
        )

    def _row_to_fact(self, row: Row) -> Fact:
        return Fact(
            id=row["id"],
            session_id=row["session_id"],
            fact_key=row["fact_key"],
            fact_value=row["fact_value"],
            confidence=row["confidence"],
            source_episode_id=row["source_episode_id"],
            mentioned_count=row["mentioned_count"],
            first_seen_at=_dt(row["first_seen_at"]),
            updated_at=_dt(row["updated_at"]),
            last_mentioned_at=_dt(row["last_mentioned_at"]),
            is_active=bool(row["is_active"]),
        )
