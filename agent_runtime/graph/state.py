from __future__ import annotations

from typing import Literal

from typing_extensions import TypedDict


class AgentGraphState(TypedDict, total=False):
    session_id: str
    turn_id: str
    context_events: list[dict]
    context_envelope: dict
    audio_input: dict | None
    utterance: dict
    memory_snapshot: dict
    retrieval_context: list[dict]
    emotion_state: dict
    character_config: dict
    reply: dict
    reply_text: str
    affect_tag: str
    audio_result: dict
    ui_state: Literal["idle", "listening", "thinking", "speaking", "cooldown", "error"]
    error: str | None
    error_provider: Literal["asr", "persona", "tts"] | None
    recoverable: bool
    emitted_events: list[dict]
    turn_plan: dict | None
    visual_focus: dict | None
    conversation_bridge: str
    visual_bridge: str
    visual_analysis: dict | None
    input_arbitration: dict | None
