"""Evaluate whether the Agent should proactively speak."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from agent_runtime.proactive.topic_selector import TopicSelector

if TYPE_CHECKING:
    from agent_runtime.memory.behavior_pattern import BehaviorPattern
    from agent_runtime.memory.models import Fact, VisualObservation


@dataclass
class ProactiveDecision:
    should_speak: bool
    reason: str
    trigger_kind: str = ""
    topic_hint: str = ""


# Thresholds
MIN_IDLE_MS = 5 * 60_000          # 5 minutes
QUIET_HOUR_START = 1
QUIET_HOUR_END = 6
MIN_CLOSENESS = 0.5

_selector = TopicSelector()


def evaluate_proactive_trigger(
    *,
    trigger_kind: str,
    context: dict,
    memory_snapshot: dict,
    facts: list["Fact"],
    emotion_state: dict,
    patterns: list["BehaviorPattern"] | None = None,
    visual_obs: list["VisualObservation"] | None = None,
    session_id: str = "default-session",
    related_facts: dict[str, str] | None = None,
) -> ProactiveDecision:
    """Decide whether to proactively speak and what about."""

    idle_ms = context.get("idleDurationMs", 0)
    current_hour = context.get("currentHour", 12)

    # Quiet hours — never disturb
    if _is_quiet_hour(current_hour):
        return ProactiveDecision(should_speak=False, reason="quiet_hours")

    # Not idle long enough
    if idle_ms < MIN_IDLE_MS:
        return ProactiveDecision(should_speak=False, reason="user_recently_active")

    closeness = emotion_state.get("closeness", 0.5)

    # Greeting — lower bar, bypass topic selection
    if trigger_kind == "greeting":
        return ProactiveDecision(
            should_speak=True,
            reason="greeting",
            trigger_kind="greeting",
            topic_hint=_time_of_day_label(current_hour),
        )

    # Need minimum closeness for non-greeting triggers
    if closeness < MIN_CLOSENESS:
        return ProactiveDecision(should_speak=False, reason="closeness_too_low")

    # Use TopicSelector for smart topic selection
    candidate = _selector.select(
        facts=facts,
        patterns=patterns or [],
        visual_obs=visual_obs or [],
        emotion_state=emotion_state,
        current_hour=current_hour,
        session_id=session_id,
        related_facts=related_facts,
    )

    if candidate:
        return ProactiveDecision(
            should_speak=True,
            reason=candidate.category,
            trigger_kind=candidate.category,
            topic_hint=candidate.content_hint,
        )

    # Default idle companionship
    return ProactiveDecision(
        should_speak=True,
        reason="idle_companionship",
        trigger_kind="idle_companionship",
        topic_hint=_time_of_day_label(current_hour),
    )


def _is_quiet_hour(hour: int) -> bool:
    return QUIET_HOUR_START <= hour < QUIET_HOUR_END


def _time_of_day_label(hour: int) -> str:
    if 5 <= hour < 12:
        return "早上"
    if 12 <= hour < 18:
        return "下午"
    if 18 <= hour < 23:
        return "晚上"
    return "深夜"
