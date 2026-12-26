# DEPRECATED: This module is superseded by TurnOrganizer (context/turn_organizer.py).
# Kept for backward compatibility as a fallback path. Will be removed in a future cleanup.
from __future__ import annotations


SCREEN_REFERENCE_PATTERNS = (
    "屏幕",
    "这个页面",
    "这个界面",
    "看看我",
    "帮我看看",
)


def decide_screen_intent(envelope: dict) -> dict:
    if envelope.get("has_visual_context"):
        return {
            "needs_implicit_capture": False,
            "reason": "visual_context_already_present",
            "can_continue_without_capture": True,
        }

    utterance = envelope.get("primary_utterance") or {}
    utterance_text = utterance.get("text", "")
    if any(pattern in utterance_text for pattern in SCREEN_REFERENCE_PATTERNS):
        return {
            "needs_implicit_capture": True,
            "reason": "screen_reference",
            "can_continue_without_capture": True,
        }

    return {
        "needs_implicit_capture": False,
        "reason": "no_visual_request",
        "can_continue_without_capture": True,
    }
