"""Tests for the layered prompt builder in openai.py."""

from unittest.mock import patch
from datetime import datetime

from agent_runtime.providers.openai import (
    _build_developer_prompt,
    _resolve_time_hint,
    _resolve_app_hint,
)


# --- Fixtures ---

def _make_character():
    """Minimal character dict matching new JSON structure."""
    return {
        "display_name": "安和昴",
        "persona_core": "测试人格核心",
        "personality_facets": {
            "temperament": "测试气质",
            "speech_habits": ["口癖A", "口癖B"],
            "quirks": ["怪癖A"],
            "boundaries": ["边界A"],
        },
        "style_guide": ["风格A", "风格B"],
        "role_guardrails": ["守护A", "守护B"],
        "scene_hints": {
            "time_of_day": {
                "late_night": {"hours": [23, 0, 1, 2, 3, 4], "hint": "深夜提示"},
                "morning": {"hours": [5, 6, 7, 8, 9], "hint": "早晨提示"},
                "work_hours": {"hours": [10, 11, 12, 13, 14, 15, 16, 17], "hint": "工作提示"},
                "evening": {"hours": [18, 19, 20, 21, 22], "hint": "晚间提示"},
            },
            "app_context": {
                "coding": {"keywords": ["vscode", "code"], "hint": "编程提示"},
                "gaming": {"keywords": ["steam", "game"], "hint": "游戏提示"},
            },
        },
    }


def _make_memory():
    return {
        "summary": "上次聊了游戏",
        "user_facts": {"job": "程序员", "drink": "美式咖啡"},
        "referenced_past": [{"summary": "之前聊过熬夜"}],
    }


def _make_emotion():
    return {"mood_tag": "calm", "closeness": 0.5, "energy": 0.6, "focus": 0.6}


# --- _resolve_time_hint ---

def test_resolve_time_hint_late_night():
    scene_hints = _make_character()["scene_hints"]
    assert _resolve_time_hint(scene_hints, hour=2) == "深夜提示"


def test_resolve_time_hint_morning():
    scene_hints = _make_character()["scene_hints"]
    assert _resolve_time_hint(scene_hints, hour=7) == "早晨提示"


def test_resolve_time_hint_work():
    scene_hints = _make_character()["scene_hints"]
    assert _resolve_time_hint(scene_hints, hour=14) == "工作提示"


def test_resolve_time_hint_evening():
    scene_hints = _make_character()["scene_hints"]
    assert _resolve_time_hint(scene_hints, hour=20) == "晚间提示"


# --- _resolve_app_hint ---

def test_resolve_app_hint_coding():
    scene_hints = _make_character()["scene_hints"]
    assert _resolve_app_hint(scene_hints, app_name="Visual Studio Code", window_title="main.py") == "编程提示"


def test_resolve_app_hint_gaming_case_insensitive():
    scene_hints = _make_character()["scene_hints"]
    assert _resolve_app_hint(scene_hints, app_name="Steam", window_title="") == "游戏提示"


def test_resolve_app_hint_no_match():
    scene_hints = _make_character()["scene_hints"]
    assert _resolve_app_hint(scene_hints, app_name="Calculator", window_title="计算器") is None


def test_resolve_app_hint_none_input():
    scene_hints = _make_character()["scene_hints"]
    assert _resolve_app_hint(scene_hints, app_name=None, window_title=None) is None


# --- _build_developer_prompt ---

def test_prompt_contains_guardrails():
    prompt = _build_developer_prompt(
        utterance={"text": "你好"},
        character=_make_character(),
        memory_snapshot=_make_memory(),
        retrieval_context=[],
        emotion_state=_make_emotion(),
        app_context=None,
    )
    assert "守护A" in prompt
    assert "守护B" in prompt


def test_prompt_contains_personality_facets():
    prompt = _build_developer_prompt(
        utterance={"text": "你好"},
        character=_make_character(),
        memory_snapshot=_make_memory(),
        retrieval_context=[],
        emotion_state=_make_emotion(),
        app_context=None,
    )
    assert "测试气质" in prompt
    assert "口癖A" in prompt
    assert "怪癖A" in prompt
    assert "边界A" in prompt


@patch("agent_runtime.providers.openai.datetime")
def test_prompt_contains_time_hint_at_2am(mock_dt):
    mock_dt.now.return_value = datetime(2026, 3, 24, 2, 30)
    prompt = _build_developer_prompt(
        utterance={"text": "你好"},
        character=_make_character(),
        memory_snapshot=_make_memory(),
        retrieval_context=[],
        emotion_state=_make_emotion(),
        app_context=None,
    )
    assert "深夜提示" in prompt


def test_prompt_contains_app_hint_for_steam():
    prompt = _build_developer_prompt(
        utterance={"text": "你好"},
        character=_make_character(),
        memory_snapshot=_make_memory(),
        retrieval_context=[],
        emotion_state=_make_emotion(),
        app_context={"app_name": "Steam", "window_title": ""},
    )
    assert "游戏提示" in prompt


def test_prompt_omits_app_line_when_no_match():
    prompt = _build_developer_prompt(
        utterance={"text": "你好"},
        character=_make_character(),
        memory_snapshot=_make_memory(),
        retrieval_context=[],
        emotion_state=_make_emotion(),
        app_context=None,
    )
    assert "用户正在使用" not in prompt


def test_prompt_naturalizes_user_facts():
    prompt = _build_developer_prompt(
        utterance={"text": "你好"},
        character=_make_character(),
        memory_snapshot=_make_memory(),
        retrieval_context=[],
        emotion_state=_make_emotion(),
        app_context=None,
    )
    # Should contain key-value in natural "key是value" format
    assert "job是程序员" in prompt
    assert "drink是美式咖啡" in prompt


def test_prompt_does_not_contain_old_format():
    """Ensure the old '你正在扮演' format is gone."""
    prompt = _build_developer_prompt(
        utterance={"text": "你好"},
        character=_make_character(),
        memory_snapshot=_make_memory(),
        retrieval_context=[],
        emotion_state=_make_emotion(),
        app_context=None,
    )
    assert "你正在扮演" not in prompt
    assert "行为规则" not in prompt
