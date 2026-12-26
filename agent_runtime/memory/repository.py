from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path

from agent_runtime.memory.episode_repository import EpisodeRepository
from agent_runtime.memory.fact_repository import FactRepository
from agent_runtime.memory.long_term_profile import LongTermProfileRepository
from agent_runtime.memory.migration import MigrationManager
from agent_runtime.memory.models import TraitPromotion
from agent_runtime.memory.visual_observation_repository import VisualObservationRepository


RECENT_TURN_LIMIT = 24
MAX_EPISODE_TURNS = 50
DEFAULT_EPISODE_IDLE_SPLIT_HOURS = 4


def is_farewell_utterance(text: str) -> bool:
    farewell_keywords = [
        "再见",
        "拜拜",
        "我去忙了",
        "先走了",
        "明天见",
        "晚安",
        "睡了",
        "下次聊",
        "回头见",
        "改天聊",
    ]
    return any(keyword in text for keyword in farewell_keywords)


def should_split_episode(active_episode, current_utterance: str, now: datetime, idle_split_hours: float) -> bool:
    if active_episode.turn_count >= MAX_EPISODE_TURNS:
        return True
    if (
        active_episode.last_interaction_at
        and (now - active_episode.last_interaction_at).total_seconds() > idle_split_hours * 3600
        and active_episode.closure_hint == "farewell"
    ):
        return True
    return False


def _create_summary(recent_turns: list[dict], summary_note: str | None = None) -> str:
    highlights = "；".join(
        f"{turn['user_text']} -> {turn['reply_text']}" for turn in recent_turns[-3:]
    )
    pieces = [piece for piece in [summary_note, highlights] if piece]
    return " ".join(pieces)[:280]


_IDENTITY_KEYS = {"preferredName", "job", "age", "location", "school", "major", "gender"}
_PREFERENCE_KEYS = {"hobby", "drink", "food", "music", "game", "color", "sport"}

def _classify_trait_category(fact_key: str) -> str:
    if fact_key in _IDENTITY_KEYS:
        return "identity"
    if fact_key in _PREFERENCE_KEYS or fact_key.startswith("favorite"):
        return "preferences"
    return "observations"


class SqliteMemoryRepository:
    def __init__(
        self,
        database_path: str,
        data_directory: str | None = None,
        episode_idle_split_hours: float = DEFAULT_EPISODE_IDLE_SPLIT_HOURS,
    ) -> None:
        Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(database_path, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self.data_directory = data_directory or str(Path(database_path).parent)
        self.episode_idle_split_hours = episode_idle_split_hours
        Path(self.data_directory).mkdir(parents=True, exist_ok=True)
        self._initialize_legacy_schema()
        self.migration = MigrationManager(self.connection, self.data_directory)
        self.migration.migrate_to_episode_layer()
        self.episode_repo = EpisodeRepository(self.connection)
        self.fact_repo = FactRepository(self.connection)
        self.profile_repo = LongTermProfileRepository(self.data_directory)
        self.visual_obs_repo = VisualObservationRepository(self.connection)
        self._last_decay_run_date: str | None = None
        self._decay_run_session: str | None = None

    def _initialize_legacy_schema(self) -> None:
        cursor = self.connection.cursor()
        cursor.executescript(
            """
            CREATE TABLE IF NOT EXISTS turns (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              session_id TEXT NOT NULL,
              user_text TEXT NOT NULL,
              reply_text TEXT NOT NULL,
              affect_tag TEXT NOT NULL,
              created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS facts (
              session_id TEXT NOT NULL,
              fact_key TEXT NOT NULL,
              fact_value TEXT NOT NULL,
              updated_at INTEGER NOT NULL,
              PRIMARY KEY (session_id, fact_key)
            );

            CREATE TABLE IF NOT EXISTS summaries (
              session_id TEXT PRIMARY KEY,
              summary TEXT NOT NULL,
              updated_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS emotion_snapshots (
              session_id TEXT PRIMARY KEY,
              emotion_json TEXT NOT NULL,
              updated_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS agent_sessions (
              session_id TEXT PRIMARY KEY,
              last_turn_id TEXT,
              updated_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS lore_index_jobs (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              source_path TEXT NOT NULL UNIQUE,
              indexed_at INTEGER NOT NULL
            );
            """
        )
        self.connection.commit()

    def load_snapshot(self, session_id: str) -> dict:
        episode = self.episode_repo.get_or_create_active(session_id)
        now = datetime.now()
        today_str = now.strftime("%Y-%m-%d")
        if self._last_decay_run_date != today_str or self._decay_run_session != session_id:
            self.fact_repo.apply_confidence_decay(session_id, now)
            self._last_decay_run_date = today_str
            self._decay_run_session = session_id
        facts = self.fact_repo.select_relevant(session_id, "", now, top_k=5)
        profile = self.profile_repo.load(session_id)
        return {
            "recent_turns": self._load_episode_turns(episode.id, limit=RECENT_TURN_LIMIT),
            "summary": episode.summary,
            "user_facts": {fact.fact_key: fact.fact_value for fact in facts},
            "emotion_state": self._load_emotion_state(session_id),
            "persona_traits": profile.user_traits,
            "current_episode_id": episode.id,
        }

    def prepare_for_turn(self, session_id: str, utterance_text: str) -> None:
        episode = self.episode_repo.get_or_create_active(session_id)
        if is_farewell_utterance(utterance_text):
            self.episode_repo.set_closure_hint(episode.id, "farewell")
            return
        if should_split_episode(
            episode,
            utterance_text,
            datetime.now(),
            self.episode_idle_split_hours,
        ):
            self.episode_repo.close_episode(episode.id)

    def persist_turn(self, *, session_id: str, turn_id: str, utterance: dict, reply: dict, emotion_state: dict) -> None:
        created_at = int(time.time() * 1000)
        episode = self.episode_repo.get_or_create_active(session_id)
        self.connection.execute(
            """
            INSERT INTO episode_turns (episode_id, turn_id, turn_idx, user_text, reply_text, affect_tag, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                episode.id,
                turn_id,
                episode.turn_count,
                utterance["text"],
                reply["text"],
                reply["affect_tag"],
                created_at,
            ),
        )
        self.episode_repo.update_interaction(episode.id, reply["affect_tag"])
        memory_writes = reply.get("memory_writes", {})
        for fact_key, fact_value in (memory_writes.get("user_facts", {}) or {}).items():
            self.fact_repo.update_or_create(
                session_id=session_id,
                fact_key=fact_key,
                fact_value=fact_value,
                episode_id=episode.id,
            )
            # Promote high-confidence facts to long-term profile traits
            fact = self.fact_repo.get(session_id, fact_key)
            if fact and fact.confidence >= 0.8 and fact.mentioned_count >= 2:
                category = _classify_trait_category(fact_key)
                promotion = TraitPromotion(
                    fact=fact, proposed_trait=category, confidence=fact.confidence,
                )
                self.profile_repo.propose_trait_update(session_id, promotion)

        summary = _create_summary(
            self._load_episode_turns(episode.id, limit=10),
            memory_writes.get("summary_note"),
        )
        self.episode_repo.update_summary(episode.id, summary)
        self.connection.execute(
            """
            INSERT INTO emotion_snapshots (session_id, emotion_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
              emotion_json = excluded.emotion_json,
              updated_at = excluded.updated_at
            """,
            (session_id, json.dumps(emotion_state, ensure_ascii=False), created_at),
        )
        self.connection.execute(
            """
            INSERT INTO agent_sessions (session_id, last_turn_id, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
              last_turn_id = excluded.last_turn_id,
              updated_at = excluded.updated_at
            """,
            (session_id, turn_id, created_at),
        )
        self.connection.commit()

    def persist_visual_observation(self, *, session_id, turn_id, visual_analysis, app_context=None):
        from agent_runtime.memory.models import VisualObservation
        episode = self.episode_repo.get_or_create_active(session_id)
        app_name = (app_context or {}).get("app_name", "")
        window_title = (app_context or {}).get("window_title", "")
        screen_type = visual_analysis.get("screen_type", "")
        detected_focus = visual_analysis.get("detected_focus", "")
        likely_goal = visual_analysis.get("likely_user_goal", "")
        important_texts = visual_analysis.get("important_texts", [])
        summary_parts = [s for s in [screen_type, app_name, detected_focus, likely_goal] if s]
        summary_text = "；".join(summary_parts)[:200]
        obs = VisualObservation(
            session_id=session_id, episode_id=episode.id, turn_id=turn_id,
            observed_at=datetime.now(), screen_type=screen_type, active_app=app_name,
            window_title=window_title, detected_focus=detected_focus,
            likely_user_goal=likely_goal,
            important_texts=important_texts if isinstance(important_texts, list) else [],
            summary_text=summary_text,
        )
        self.visual_obs_repo.save(obs)

    def _load_episode_turns(self, episode_id: str, limit: int = RECENT_TURN_LIMIT) -> list[dict]:
        rows = self.connection.execute(
            """
            SELECT user_text, reply_text, affect_tag, created_at
            FROM episode_turns
            WHERE episode_id = ?
            ORDER BY turn_idx DESC
            LIMIT ?
            """,
            (episode_id, limit),
        ).fetchall()
        return [
            {
                "user_text": row["user_text"],
                "reply_text": row["reply_text"],
                "affect_tag": row["affect_tag"],
                "created_at": row["created_at"],
            }
            for row in reversed(rows)
        ]

    def _load_emotion_state(self, session_id: str) -> dict:
        row = self.connection.execute(
            "SELECT emotion_json FROM emotion_snapshots WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        if row:
            return json.loads(row["emotion_json"])
        return {
            "closeness": 0.45,
            "energy": 0.55,
            "focus": 0.6,
            "mood_tag": "calm",
        }

    def mark_lore_indexed(self, source_path: str) -> None:
        indexed_at = int(time.time() * 1000)
        self.connection.execute(
            """
            INSERT INTO lore_index_jobs (source_path, indexed_at)
            VALUES (?, ?)
            ON CONFLICT(source_path) DO UPDATE SET
              indexed_at = excluded.indexed_at
            """,
            (source_path, indexed_at),
        )
        self.connection.commit()

    def is_lore_indexed(self, source_path: str) -> bool:
        row = self.connection.execute(
            "SELECT indexed_at FROM lore_index_jobs WHERE source_path = ?",
            (source_path,),
        ).fetchone()
        return row is not None

    def clear_lore_indexed(self, source_path: str) -> None:
        self.connection.execute(
            "DELETE FROM lore_index_jobs WHERE source_path = ?",
            (source_path,),
        )
        self.connection.commit()

    def close_episode(self, session_id: str) -> None:
        episode = self.episode_repo.get_or_create_active(session_id)
        self.episode_repo.close_episode(episode.id)

    def retrieve_referenced_past(
        self,
        session_id: str,
        query: str,
        current_episode_id: str,
    ) -> list[dict]:
        if "上次" in query:
            episodes = [
                episode
                for episode in self.episode_repo.get_recent_episodes(session_id, limit=5)
                if episode.id != current_episode_id
            ]
        else:
            time_range = self._parse_temporal_reference(query)
            if time_range is None:
                return []
            episodes = self.episode_repo.find_by_time_range(
                session_id,
                time_range[0],
                time_range[1],
            )
        snippets: list[dict] = []
        keywords = self._extract_keywords(query)
        for episode in episodes:
            if episode.id == current_episode_id:
                continue
            matched_turns = self._match_episode_turns(episode.id, keywords)
            summary_matches = not keywords or any(keyword in episode.summary for keyword in keywords)
            if matched_turns or summary_matches:
                snippets.append(
                    {
                        "episode_id": episode.id,
                        "summary": episode.summary,
                        "matched_turns": matched_turns[:2],
                    }
                )
        return snippets[:2]

    def retrieve_visual_context(self, session_id, query):
        _VISUAL_KEYWORDS = ("看", "屏幕", "网页", "代码", "应用", "窗口", "界面", "打开", "在用")
        if not any(kw in query for kw in _VISUAL_KEYWORDS):
            return []
        observations = self.visual_obs_repo.get_recent(session_id, limit=5)
        if not observations:
            return []
        return [
            {"type": "visual_memory", "summary": obs.summary_text, "app": obs.active_app,
             "observed_at": obs.observed_at.isoformat() if obs.observed_at else ""}
            for obs in observations[:3]
        ]

    def _parse_temporal_reference(self, query: str) -> tuple[datetime, datetime] | None:
        now = datetime.now()
        today_start = datetime(now.year, now.month, now.day)
        if "昨天" in query:
            start = today_start - timedelta(days=1)
            end = today_start - timedelta(milliseconds=1)
            return start, end
        if "前天" in query:
            start = today_start - timedelta(days=2)
            end = today_start - timedelta(days=1, milliseconds=1)
            return start, end
        return None

    def _extract_keywords(self, query: str) -> list[str]:
        keywords: list[str] = []
        cleaned = query
        for token in ("你记得", "昨天", "前天", "上次", "那个", "吗", "么", "我们", "聊的", "说的"):
            cleaned = cleaned.replace(token, "")
        cleaned = cleaned.strip(" ，。！？?!")
        if cleaned:
            keywords.append(cleaned)
        for fallback in ("项目", "排期", "计划", "方案", "报告"):
            if fallback in query and fallback not in keywords:
                keywords.append(fallback)
        return keywords

    def _match_episode_turns(self, episode_id: str, keywords: list[str]) -> list[dict]:
        rows = self.connection.execute(
            """
            SELECT user_text, reply_text, affect_tag, created_at
            FROM episode_turns
            WHERE episode_id = ?
            ORDER BY turn_idx ASC
            """,
            (episode_id,),
        ).fetchall()
        if not keywords:
            return [
                {
                    "user_text": row["user_text"],
                    "reply_text": row["reply_text"],
                    "affect_tag": row["affect_tag"],
                    "created_at": row["created_at"],
                }
                for row in rows[-2:]
            ]
        matched = []
        for row in rows:
            haystack = f"{row['user_text']} {row['reply_text']}"
            if any(keyword in haystack for keyword in keywords):
                matched.append(
                    {
                        "user_text": row["user_text"],
                        "reply_text": row["reply_text"],
                        "affect_tag": row["affect_tag"],
                        "created_at": row["created_at"],
                    }
                )
        return matched
