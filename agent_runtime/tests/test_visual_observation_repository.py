"""Tests for visual observation repository and visual memory archival."""
import json
import sqlite3
from datetime import datetime

import pytest

from agent_runtime.memory.models import VisualObservation
from agent_runtime.memory.visual_observation_repository import VisualObservationRepository


@pytest.fixture
def db_connection():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE visual_observations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            episode_id TEXT NOT NULL,
            turn_id TEXT,
            observed_at INTEGER NOT NULL,
            screen_type TEXT,
            active_app TEXT,
            window_title TEXT,
            detected_focus TEXT,
            likely_user_goal TEXT,
            important_texts TEXT,
            summary_text TEXT NOT NULL
        );
    """)
    yield conn
    conn.close()


def test_save_and_get_recent(db_connection):
    repo = VisualObservationRepository(db_connection)
    obs = VisualObservation(
        session_id="s1",
        episode_id="e1",
        turn_id="t1",
        observed_at=datetime(2026, 4, 9, 14, 30),
        screen_type="code_editor",
        active_app="VS Code",
        window_title="main.py - project",
        detected_focus="Python source code",
        likely_user_goal="编写代码",
        important_texts=["def main():", "import os"],
        summary_text="code_editor；VS Code；Python source code；编写代码",
    )
    saved = repo.save(obs)
    assert saved.id is not None

    recent = repo.get_recent("s1", limit=10)
    assert len(recent) == 1
    assert recent[0].screen_type == "code_editor"
    assert recent[0].active_app == "VS Code"
    assert recent[0].important_texts == ["def main():", "import os"]


def test_get_by_app(db_connection):
    repo = VisualObservationRepository(db_connection)
    for i, app in enumerate(["VS Code", "Chrome", "VS Code"]):
        repo.save(VisualObservation(
            session_id="s1", episode_id="e1", turn_id=f"t{i}",
            observed_at=datetime(2026, 4, 9, 14, i),
            active_app=app, summary_text=f"using {app}",
        ))
    results = repo.get_by_app("s1", "VS Code")
    assert len(results) == 2
    assert all(r.active_app == "VS Code" for r in results)


def test_get_app_usage_stats(db_connection):
    repo = VisualObservationRepository(db_connection)
    for i in range(5):
        repo.save(VisualObservation(
            session_id="s1", episode_id="e1", turn_id=f"t{i}",
            observed_at=datetime.now(),
            active_app="VS Code" if i < 3 else "Chrome",
            summary_text="test",
        ))
    stats = repo.get_app_usage_stats("s1", days=1)
    assert stats[0]["app"] == "VS Code"
    assert stats[0]["count"] == 3
    assert stats[1]["app"] == "Chrome"
    assert stats[1]["count"] == 2


def test_search_by_text(db_connection):
    repo = VisualObservationRepository(db_connection)
    repo.save(VisualObservation(
        session_id="s1", episode_id="e1", turn_id="t1",
        observed_at=datetime.now(),
        summary_text="用户在浏览GitHub上的项目",
        detected_focus="GitHub repository page",
    ))
    repo.save(VisualObservation(
        session_id="s1", episode_id="e1", turn_id="t2",
        observed_at=datetime.now(),
        summary_text="用户在写Python代码",
        detected_focus="VS Code editor",
    ))
    results = repo.search_by_text("s1", "GitHub")
    assert len(results) == 1
    assert "GitHub" in results[0].summary_text


def test_empty_session_returns_empty(db_connection):
    repo = VisualObservationRepository(db_connection)
    assert repo.get_recent("nonexistent") == []
    assert repo.get_app_usage_stats("nonexistent") == []
    assert repo.search_by_text("nonexistent", "anything") == []
