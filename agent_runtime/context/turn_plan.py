from __future__ import annotations
import json
from dataclasses import dataclass
from enum import Enum


class TurnMode(str, Enum):
    CHAT = "chat_turn"
    SCREEN_GROUNDED = "screen_grounded_turn"
    SCREEN_FOLLOWUP = "screen_followup_turn"


@dataclass(frozen=True)
class TurnPlan:
    turn_mode: TurnMode
    primary_user_intent: str
    secondary_intent: str | None
    continue_visual_focus: bool
    needs_fresh_capture: bool
    can_answer_with_existing_visual: bool
    reply_context_summary: str
    memory_write_summary: str
    reasoning_confidence: float
    organizer_reason: str

    @classmethod
    def from_organizer_output(cls, raw: dict) -> TurnPlan:
        try:
            turn_mode = TurnMode(raw["turn_mode"])
        except (KeyError, ValueError):
            return cls._fallback()
        return cls(
            turn_mode=turn_mode,
            primary_user_intent=raw.get("primary_user_intent", ""),
            secondary_intent=raw.get("secondary_intent"),
            continue_visual_focus=bool(raw.get("continue_visual_focus", False)),
            needs_fresh_capture=bool(raw.get("needs_fresh_capture", False)),
            can_answer_with_existing_visual=bool(raw.get("can_answer_with_existing_visual", False)),
            reply_context_summary=raw.get("reply_context_summary", ""),
            memory_write_summary=raw.get("memory_write_summary", ""),
            reasoning_confidence=float(raw.get("reasoning_confidence", 0.0)),
            organizer_reason=raw.get("organizer_reason", ""),
        )

    @classmethod
    def from_json_string(cls, text: str) -> TurnPlan:
        try:
            return cls.from_organizer_output(json.loads(text))
        except (json.JSONDecodeError, TypeError):
            return cls._fallback()

    def to_dict(self) -> dict:
        return {
            "turn_mode": self.turn_mode.value,
            "primary_user_intent": self.primary_user_intent,
            "secondary_intent": self.secondary_intent,
            "continue_visual_focus": self.continue_visual_focus,
            "needs_fresh_capture": self.needs_fresh_capture,
            "can_answer_with_existing_visual": self.can_answer_with_existing_visual,
            "reply_context_summary": self.reply_context_summary,
            "memory_write_summary": self.memory_write_summary,
            "reasoning_confidence": self.reasoning_confidence,
            "organizer_reason": self.organizer_reason,
        }

    @classmethod
    def _fallback(cls) -> TurnPlan:
        return cls(
            turn_mode=TurnMode.CHAT,
            primary_user_intent="",
            secondary_intent=None,
            continue_visual_focus=False,
            needs_fresh_capture=False,
            can_answer_with_existing_visual=False,
            reply_context_summary="",
            memory_write_summary="",
            reasoning_confidence=0.0,
            organizer_reason="Fallback: organizer output was missing or invalid.",
        )
