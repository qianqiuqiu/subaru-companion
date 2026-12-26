from pathlib import Path
from time import time

from agent_runtime.memory.repository import SqliteMemoryRepository


def test_load_snapshot_returns_layered_structure(tmp_path):
    db_path = tmp_path / "memory.db"
    repo = SqliteMemoryRepository(str(db_path))

    snapshot = repo.load_snapshot("session_123")

    assert repo.data_directory == str(db_path.parent)
    assert "recent_turns" in snapshot
    assert "summary" in snapshot
    assert "user_facts" in snapshot
    assert "emotion_state" in snapshot
    assert "persona_traits" in snapshot
    assert "current_episode_id" in snapshot


def test_persist_turn_creates_episode_turn_and_fact_state(tmp_path):
    db_path = tmp_path / "memory.db"
    repo = SqliteMemoryRepository(str(db_path), data_directory=str(tmp_path))

    repo.persist_turn(
        session_id="session_123",
        turn_id="turn_001",
        utterance={"text": "你好昴"},
        reply={
            "text": "你好呀！",
            "affect_tag": "happy",
            "memory_writes": {
                "user_facts": {"drink": "奶茶"},
                "summary_note": "我们聊了饮料偏好",
            },
        },
        emotion_state={"closeness": 0.5},
    )

    snapshot = repo.load_snapshot("session_123")

    assert len(snapshot["recent_turns"]) == 1
    assert snapshot["recent_turns"][0]["user_text"] == "你好昴"
    assert snapshot["summary"].startswith("我们聊了饮料偏好")
    assert snapshot["user_facts"]["drink"] == "奶茶"
    assert snapshot["current_episode_id"].startswith("episode_session_123_")


def test_constructor_accepts_explicit_data_directory(tmp_path):
    db_path = tmp_path / "nested" / "memory.db"
    data_directory = tmp_path / "state"

    repo = SqliteMemoryRepository(str(db_path), data_directory=str(data_directory))

    assert repo.data_directory == str(data_directory)
    assert Path(repo.data_directory).exists()


def test_prepare_for_turn_closes_farewell_episode_and_starts_new_one(tmp_path):
    db_path = tmp_path / "memory.db"
    repo = SqliteMemoryRepository(str(db_path), data_directory=str(tmp_path))
    repo.persist_turn(
        session_id="session_123",
        turn_id="turn_001",
        utterance={"text": "今天先聊到这"},
        reply={"text": "好，我陪你收个尾。", "affect_tag": "warm", "memory_writes": {}},
        emotion_state={"closeness": 0.5},
    )
    first_episode_id = repo.load_snapshot("session_123")["current_episode_id"]

    repo.prepare_for_turn("session_123", "晚安，我先睡了")
    same_snapshot = repo.load_snapshot("session_123")

    assert same_snapshot["current_episode_id"] == first_episode_id
    episode_row = repo.connection.execute(
        "SELECT closure_hint FROM episodes WHERE id = ?",
        (first_episode_id,),
    ).fetchone()
    assert episode_row["closure_hint"] == "farewell"


def test_prepare_for_turn_splits_after_idle_when_episode_was_naturally_closed(tmp_path):
    db_path = tmp_path / "memory.db"
    repo = SqliteMemoryRepository(str(db_path), data_directory=str(tmp_path))
    repo.persist_turn(
        session_id="session_123",
        turn_id="turn_001",
        utterance={"text": "今天先聊到这"},
        reply={"text": "好，我陪你收个尾。", "affect_tag": "warm", "memory_writes": {}},
        emotion_state={"closeness": 0.5},
    )
    first_episode_id = repo.load_snapshot("session_123")["current_episode_id"]
    repo.prepare_for_turn("session_123", "晚安，我先睡了")
    old_timestamp_ms = int((time() - (5 * 60 * 60)) * 1000)
    repo.connection.execute(
        """
        UPDATE episodes
        SET last_interaction_at = ?, closure_hint = 'farewell'
        WHERE id = ?
        """,
        (old_timestamp_ms, first_episode_id),
    )
    repo.connection.commit()

    repo.prepare_for_turn("session_123", "我回来啦")
    second_snapshot = repo.load_snapshot("session_123")

    assert second_snapshot["current_episode_id"] != first_episode_id
    assert second_snapshot["recent_turns"] == []


def test_prepare_for_turn_does_not_split_after_idle_without_closure_hint(tmp_path):
    db_path = tmp_path / "memory.db"
    repo = SqliteMemoryRepository(str(db_path), data_directory=str(tmp_path))
    repo.persist_turn(
        session_id="session_123",
        turn_id="turn_001",
        utterance={"text": "我们继续"},
        reply={"text": "我在。", "affect_tag": "warm", "memory_writes": {}},
        emotion_state={"closeness": 0.5},
    )
    first_episode_id = repo.load_snapshot("session_123")["current_episode_id"]
    old_timestamp_ms = int((time() - (5 * 60 * 60)) * 1000)
    repo.connection.execute(
        """
        UPDATE episodes
        SET last_interaction_at = ?, closure_hint = NULL
        WHERE id = ?
        """,
        (old_timestamp_ms, first_episode_id),
    )
    repo.connection.commit()

    repo.prepare_for_turn("session_123", "我回来继续说")
    snapshot = repo.load_snapshot("session_123")

    assert snapshot["current_episode_id"] == first_episode_id


def test_constructor_accepts_configurable_idle_split_hours(tmp_path):
    db_path = tmp_path / "memory.db"
    repo = SqliteMemoryRepository(
        str(db_path),
        data_directory=str(tmp_path),
        episode_idle_split_hours=1,
    )
    repo.persist_turn(
        session_id="session_123",
        turn_id="turn_001",
        utterance={"text": "先这样"},
        reply={"text": "好。", "affect_tag": "warm", "memory_writes": {}},
        emotion_state={"closeness": 0.5},
    )
    first_episode_id = repo.load_snapshot("session_123")["current_episode_id"]
    repo.prepare_for_turn("session_123", "晚安")
    old_timestamp_ms = int((time() - (2 * 60 * 60)) * 1000)
    repo.connection.execute(
        "UPDATE episodes SET last_interaction_at = ?, closure_hint = 'farewell' WHERE id = ?",
        (old_timestamp_ms, first_episode_id),
    )
    repo.connection.commit()

    repo.prepare_for_turn("session_123", "回来啦")

    assert repo.load_snapshot("session_123")["current_episode_id"] != first_episode_id


def test_retrieve_referenced_past_returns_yesterday_match(tmp_path):
    db_path = tmp_path / "memory.db"
    repo = SqliteMemoryRepository(str(db_path), data_directory=str(tmp_path))
    now_ms = int(time() * 1000)
    yesterday_ms = now_ms - (24 * 60 * 60 * 1000)
    episode_id = "episode_session_123_yesterday"
    repo.connection.execute(
        """
        INSERT INTO episodes
        (id, session_id, started_at, ended_at, summary, is_active, turn_count, last_interaction_at, last_affect_tag, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            episode_id,
            "session_123",
            yesterday_ms,
            yesterday_ms,
            "昨天聊了项目排期",
            0,
            1,
            yesterday_ms,
            "warm",
            yesterday_ms,
        ),
    )
    repo.connection.execute(
        """
        INSERT INTO episode_turns
        (episode_id, turn_id, turn_idx, user_text, reply_text, affect_tag, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            episode_id,
            "turn_yesterday",
            0,
            "昨天那个项目排期有点紧",
            "我们可以先拆里程碑。",
            "warm",
            yesterday_ms,
        ),
    )
    repo.connection.commit()
    current_episode_id = repo.load_snapshot("session_123")["current_episode_id"]

    snippets = repo.retrieve_referenced_past(
        "session_123",
        "你记得昨天那个项目吗",
        current_episode_id,
    )

    assert snippets[0]["episode_id"] == episode_id
    assert snippets[0]["summary"] == "昨天聊了项目排期"
    assert snippets[0]["matched_turns"][0]["user_text"] == "昨天那个项目排期有点紧"
