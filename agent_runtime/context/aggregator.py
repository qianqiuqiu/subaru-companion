# NOTE: ContextEnvelope coexists with InputEnvelope (context/envelope.py) during migration.
# New code should use InputEnvelope. This module will be consolidated in a future pass.
from __future__ import annotations

from typing import TypedDict


class Utterance(TypedDict):
    source: str
    text: str
    timestamp: int


class ContextEnvelope(TypedDict, total=False):
    raw_events: list[dict]
    sorted_events: list[dict]
    trimmed_events: list[dict]
    primary_utterance: Utterance
    secondary_utterance: Utterance | None
    latest_active_app: dict | None
    latest_screen_snapshot: dict | None
    has_visual_context: bool
    debug: dict


EVENT_PRIORITY = {
    "user_text": 0,
    "user_speech_transcript": 1,
    "active_app_context": 2,
    "screen_snapshot": 3,
}


def _event_sort_key(event: dict) -> tuple[int, int]:
    return int(event.get("timestamp", 0)), EVENT_PRIORITY.get(event.get("type"), 99)


def _to_utterance(event: dict) -> Utterance:
    event_type = event.get("type")
    source = "text" if event_type == "user_text" else "voice"
    return {
        "source": source,
        "text": event.get("text", "").strip(),
        "timestamp": int(event.get("timestamp", 0)),
    }


def _build_screen_utterance(events: list[dict]) -> Utterance:
    latest_timestamp = max((int(event.get("timestamp", 0)) for event in events), default=0)
    return {
        "source": "screen",
        "text": "请结合我当前屏幕上的内容继续自然陪聊。",
        "timestamp": latest_timestamp,
    }


def build_context_envelope(events: list[dict]) -> ContextEnvelope:
    sorted_events = sorted(events, key=_event_sort_key)

    latest_by_type: dict[str, dict] = {}
    for event in sorted_events:
        event_type = event.get("type")
        if event_type in EVENT_PRIORITY:
            latest_by_type[event_type] = event

    trimmed_events = sorted(latest_by_type.values(), key=_event_sort_key)
    latest_text = latest_by_type.get("user_text")
    latest_speech = latest_by_type.get("user_speech_transcript")
    latest_active_app = latest_by_type.get("active_app_context")
    latest_screen_snapshot = latest_by_type.get("screen_snapshot")

    primary_utterance: Utterance | None = None
    secondary_utterance: Utterance | None = None

    if latest_text and latest_speech:
        text_utterance = _to_utterance(latest_text)
        speech_utterance = _to_utterance(latest_speech)
        if speech_utterance["timestamp"] >= text_utterance["timestamp"]:
            primary_utterance = speech_utterance
            secondary_utterance = text_utterance
        else:
            primary_utterance = text_utterance
            secondary_utterance = speech_utterance
    elif latest_text:
        primary_utterance = _to_utterance(latest_text)
    elif latest_speech:
        primary_utterance = _to_utterance(latest_speech)
    elif latest_active_app or latest_screen_snapshot:
        primary_utterance = _build_screen_utterance(trimmed_events)

    return {
        "raw_events": list(events),
        "sorted_events": sorted_events,
        "trimmed_events": trimmed_events,
        "primary_utterance": primary_utterance,
        "secondary_utterance": secondary_utterance,
        "latest_active_app": latest_active_app,
        "latest_screen_snapshot": latest_screen_snapshot,
        "has_visual_context": bool(latest_active_app or latest_screen_snapshot),
        "debug": {
            "raw_event_count": len(events),
            "trimmed_event_count": len(trimmed_events),
        },
    }
