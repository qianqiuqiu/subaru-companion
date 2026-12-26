from __future__ import annotations

from dataclasses import dataclass, field

EVENT_PRIORITY = {
    "user_text": 0,
    "user_speech_transcript": 1,
    "active_app_context": 2,
    "screen_snapshot": 3,
}


def _event_sort_key(event: dict) -> tuple[int, int]:
    return int(event.get("timestamp", 0)), EVENT_PRIORITY.get(event.get("type"), 99)


@dataclass(frozen=True)
class InputEnvelope:
    raw_events: list[dict]
    sorted_events: list[dict]
    trimmed_events: list[dict]
    latest_text: str | None
    latest_speech: str | None
    latest_active_app: dict | None
    latest_screen_snapshot: dict | None
    has_visual_context: bool
    existing_visual_summary: str | None = None
    debug: dict = field(default_factory=dict)

    @classmethod
    def from_events(
        cls,
        events: list[dict],
        existing_visual_summary: str | None = None,
    ) -> InputEnvelope:
        sorted_events = sorted(events, key=_event_sort_key)

        latest_by_type: dict[str, dict] = {}
        for event in sorted_events:
            event_type = event.get("type")
            if event_type in EVENT_PRIORITY:
                latest_by_type[event_type] = event

        trimmed_events = sorted(latest_by_type.values(), key=_event_sort_key)
        latest_text_event = latest_by_type.get("user_text")
        latest_speech_event = latest_by_type.get("user_speech_transcript")
        latest_active_app = latest_by_type.get("active_app_context")
        latest_screen_snapshot = latest_by_type.get("screen_snapshot")

        return cls(
            raw_events=list(events),
            sorted_events=sorted_events,
            trimmed_events=trimmed_events,
            latest_text=latest_text_event["text"].strip() if latest_text_event else None,
            latest_speech=latest_speech_event["text"].strip() if latest_speech_event else None,
            latest_active_app=latest_active_app,
            latest_screen_snapshot=latest_screen_snapshot,
            has_visual_context=bool(latest_active_app or latest_screen_snapshot),
            existing_visual_summary=existing_visual_summary,
            debug={
                "raw_event_count": len(events),
                "trimmed_event_count": len(trimmed_events),
            },
        )
